"use client";

import { Bot, Loader2, Sparkles } from "lucide-react";
import * as React from "react";
import { AgentText } from "@/components/shared/agent-text";
import { useAgentStream } from "@/lib/use-agent-stream";
import { ChatInput } from "@/components/shared/chat-input";
import { Alert, Card } from "@/components/ui/primitives";
import { apiRequest, ApiError } from "@/lib/api/client";
import type { AssistantAnswer } from "@/lib/api/types";

const ask = (question: string, session_id: string | null) =>
  apiRequest<AssistantAnswer>("/assistant/ask", { method: "POST", body: { question, session_id } });
const answer = (id: string) => apiRequest<AssistantAnswer>(`/assistant/answers/${id}`);
const DONE = new Set(["COMPLETED", "FAILED", "CANCELLED", "EXPIRED"]);

interface Turn { id: string; question: string; answer: AssistantAnswer | null }

/**
 * Customer assistant: answers questions about the customer's own orders, payments, downloads and our materials.
 * It can only see this account's data (enforced by the server, not by this component), and it opens a support
 * ticket for anything about money or account security.
 */
export function AssistantPanel({ compact = false }: { compact?: boolean }) {
  const [turns, setTurns] = React.useState<Turn[]>([]);
  const [session, setSession] = React.useState<string | null>(null);
  const [text, setText] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [error, setError] = React.useState<string | null>(null);
  const pending = turns.find((t) => !t.answer || !DONE.has(t.answer.status));
  const scroller = React.useRef<HTMLDivElement>(null);
  // Keep the newest text in view while it is written, unless the reader has scrolled up to read earlier turns.
  const follow = React.useCallback(() => {
    const el = scroller.current;
    if (el && el.scrollHeight - el.scrollTop - el.clientHeight < 120) el.scrollTop = el.scrollHeight;
  }, []);
  React.useEffect(follow, [turns, follow]);

  const refresh = React.useCallback(async (id: string) => {
    try {
      const a = await answer(id);
      setTurns((ts) => ts.map((t) => (t.id === id ? { ...t, answer: a } : t)));
    } catch {
      /* keep polling quietly; a final error shows below */
    }
  }, []);

  // Polling is the safety net; the live stream normally delivers the answer first and triggers an immediate refresh.
  React.useEffect(() => {
    if (!pending) return;
    const timer = window.setInterval(() => void refresh(pending.id), 2500);
    return () => window.clearInterval(timer);
  }, [pending, refresh]);

  async function submit(e?: React.FormEvent) {
    e?.preventDefault();
    const q = text.trim();
    if (q.length < 3 || busy || pending) return;
    setBusy(true);
    setError(null);
    try {
      const a = await ask(q, session);
      setSession(a.session_id);
      setTurns((ts) => [...ts, { id: a.id, question: q, answer: a }]);
      setText("");
    } catch (err) {
      setError(err instanceof ApiError ? err.message : "The assistant is not available right now.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <Card className={compact ? "flex h-full flex-col overflow-hidden rounded-none border-0 shadow-none" : "mb-8 overflow-hidden"}>
      <div className={`flex items-center gap-3 border-b border-border bg-gradient-to-r from-navy-900 to-navy-800 px-5 py-4 text-white ${compact ? "shrink-0 pr-12" : ""}`}>
        <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-sun-400 text-navy-950"><Bot className="size-5" aria-hidden /></span>
        <div>
          <h2 className="font-semibold">Ask the PrepZentra assistant</h2>
          <p className="text-xs text-navy-200">Orders, payments, downloads and choosing materials. It only sees your own account.</p>
        </div>
      </div>
      <div ref={scroller} className={compact ? "min-h-0 flex-1 space-y-4 overflow-y-auto p-5" : "max-h-[28rem] space-y-4 overflow-y-auto p-5"} aria-live="polite" aria-busy={!!pending}>
        {!turns.length ? (
          <p className="flex items-center gap-2 text-sm text-slate-600"><Sparkles className="size-4 text-sun-700" aria-hidden /> Try: “Has my last payment gone through?” or “Which pack helps with the LUTH nursing exam?”</p>
        ) : null}
        {turns.map((t) => (
          <div key={t.id} className="space-y-2">
            <p className="ml-auto w-fit max-w-[85%] rounded-2xl rounded-br-sm bg-navy-900 px-4 py-2 text-sm text-white">{t.question}</p>
            <div className="w-fit max-w-[85%] rounded-2xl rounded-bl-sm border border-border bg-slate-50 px-4 py-2 text-sm text-navy-950">
              {!t.answer || !DONE.has(t.answer.status) ? (
                <LiveAnswer id={t.id} onDone={() => void refresh(t.id)} onGrow={follow} />
              ) : t.answer.status === "COMPLETED" ? (
                <AgentText text={t.answer.result} size="sm" />
              ) : (
                <span className="text-slate-700">Sorry, I couldn't answer that. Please open a support request below and our team will help.</span>
              )}
            </div>
          </div>
        ))}
      </div>
      {error ? <Alert tone="warning" className="mx-5 mb-3">{error}</Alert> : null}
      <form onSubmit={submit} className="shrink-0 border-t border-border p-4">
        <ChatInput id="assistant-q" value={text} onChange={setText} onSend={() => void submit()} busy={busy}
          disabled={!!pending} placeholder="Message the assistant…" label="Your question" />
        <p className="mt-1.5 px-1 text-xs text-slate-500">Enter to send · Shift+Enter for a new line</p>
      </form>
    </Card>
  );
}

/** The answer being written right now: streamed text with a cursor, or what the assistant is doing. */
function LiveAnswer({ id, onDone, onGrow }: { id: string; onDone: () => void; onGrow: () => void }) {
  const live = useAgentStream(`/assistant/answers/${id}/stream`);
  React.useEffect(onGrow, [live.text, onGrow]);
  const done = React.useRef(onDone);
  done.current = onDone;
  React.useEffect(() => {
    if (live.done) done.current();
  }, [live.done]);
  if (live.text) return <AgentText text={live.text} size="sm" streaming={!live.done} />;
  return (
    <span className="flex items-center gap-2 text-slate-600">
      <Loader2 className="size-4 animate-spin" aria-hidden /> {live.status ?? "Thinking…"}
    </span>
  );
}
