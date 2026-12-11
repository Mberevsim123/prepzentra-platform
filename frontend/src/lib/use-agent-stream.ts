"use client";

import * as React from "react";
import { config } from "@/lib/config";

/**
 * Follows an agent task's live answer (Server-Sent Events) and reveals it smoothly.
 *
 * The server sends cleaned snapshots of the answer so far, a short status ("Checking your orders…") while the agent
 * uses a tool, `reset` when text written so far is discarded, and `done` when the task has finished. The visible
 * text eases towards the latest snapshot one animation frame at a time — faster when far behind — so it reads as
 * steady typing rather than bursts. Users who prefer reduced motion see each snapshot immediately.
 *
 * `path` is relative to the API (e.g. `/assistant/answers/<id>/stream`); pass null to stay idle. When the stream is
 * unavailable the hook reports `failed`, and callers keep their normal polling as the fallback.
 */
export interface AgentStream {
  text: string;
  status: string | null;
  done: boolean;
  failed: boolean;
}

const IDLE: AgentStream = { text: "", status: null, done: false, failed: false };

function commonPrefix(a: string, b: string): number {
  const n = Math.min(a.length, b.length);
  let i = 0;
  while (i < n && a.charCodeAt(i) === b.charCodeAt(i)) i++;
  return i;
}

export function useAgentStream(path: string | null): AgentStream {
  const [state, setState] = React.useState<AgentStream>(IDLE);
  const target = React.useRef("");
  const shown = React.useRef("");
  const frame = React.useRef<number | null>(null);

  React.useEffect(() => {
    target.current = "";
    shown.current = "";
    setState(IDLE);
    if (!path || typeof window === "undefined" || typeof EventSource === "undefined") return;

    const reduced = window.matchMedia?.("(prefers-reduced-motion: reduce)").matches ?? false;
    let closed = false;

    const tick = () => {
      frame.current = null;
      const goal = target.current;
      let cur = shown.current;
      if (!goal.startsWith(cur)) cur = cur.slice(0, commonPrefix(cur, goal)); // clean-up rewrote earlier text
      if (cur.length < goal.length) {
        const backlog = goal.length - cur.length;
        const step = reduced ? backlog : Math.max(1, Math.ceil(backlog / 14)); // ease out: big gaps close fast
        cur = goal.slice(0, cur.length + step);
      }
      shown.current = cur;
      setState((s) => (s.text === cur ? s : { ...s, text: cur }));
      if (cur.length < target.current.length && !closed) frame.current = window.requestAnimationFrame(tick);
    };
    const schedule = () => {
      if (frame.current === null) frame.current = window.requestAnimationFrame(tick);
    };

    const source = new EventSource(config.apiBaseUrl + path, { withCredentials: true });
    const data = (e: Event) => {
      try {
        return JSON.parse((e as MessageEvent).data ?? "{}") as Record<string, unknown>;
      } catch {
        return {};
      }
    };
    source.addEventListener("status", (e) => {
      const text = typeof data(e).text === "string" ? (data(e).text as string) : null;
      setState((s) => ({ ...s, status: text }));
    });
    source.addEventListener("text", (e) => {
      const text = data(e).text;
      if (typeof text !== "string") return;
      target.current = text;
      setState((s) => (s.status ? { ...s, status: null } : s));
      schedule();
    });
    source.addEventListener("reset", () => {
      target.current = "";
      shown.current = "";
      setState((s) => ({ ...s, text: "" }));
    });
    const stop = (failed: boolean) => {
      closed = true;
      source.close();
      if (!failed) {
        shown.current = target.current; // finish the reveal at once; the caller now shows the saved answer
      }
      setState((s) => ({ ...s, text: failed ? s.text : target.current, status: null, done: !failed, failed }));
    };
    source.addEventListener("done", () => stop(false));
    source.addEventListener("unavailable", () => stop(true));
    source.onerror = () => {
      // The browser reconnects by itself (resuming from the last event). Give up only if it has closed for good.
      if (source.readyState === EventSource.CLOSED && !closed) stop(true);
    };

    return () => {
      closed = true;
      source.close();
      if (frame.current !== null) window.cancelAnimationFrame(frame.current);
      frame.current = null;
    };
  }, [path]);

  return state;
}
