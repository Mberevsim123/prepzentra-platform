import type * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Renders an agent's plain-text answer professionally: paragraphs, bulleted and numbered lists, short headings and
 * "Label: detail" lead-ins in bold. Everything is rendered as text (never HTML), and any leftover Markdown symbols
 * from older answers are removed, so what customers and staff see is always clean.
 */
type Block = { kind: "p"; lines: string[] } | { kind: "h"; lines: string[] } | { kind: "ul"; items: string[] } | { kind: "ol"; items: string[] };

const BULLET = /^\s*(?:[•▪●*+-])\s+/;
const NUMBERED = /^\s*\d+[.)]\s+/;

function tidy(s: string): string {
  return s
    .replace(/\*\*(.+?)\*\*/g, "$1")
    .replace(/__(.+?)__/g, "$1")
    .replace(/(^|\s)\*(\S[^*]*?\S|\S)\*(?=\s|[.,;:!?]|$)/g, "$1$2")
    .replace(/`([^`]+)`/g, "$1")
    .replace(/^#{1,6}\s+/, "")
    .trim();
}

function parse(text: string): Block[] {
  const blocks: Block[] = [];
  for (const raw of text.replace(/\r\n/g, "\n").split("\n")) {
    const line = raw.trimEnd();
    const last = blocks[blocks.length - 1];
    if (!line.trim()) {
      blocks.push({ kind: "p", lines: [] }); // paragraph break marker (dropped if empty)
      continue;
    }
    if (BULLET.test(line) && !NUMBERED.test(line)) {
      const item = tidy(line.replace(BULLET, ""));
      if (last?.kind === "ul") last.items.push(item);
      else blocks.push({ kind: "ul", items: [item] });
    } else if (NUMBERED.test(line)) {
      const item = tidy(line.replace(NUMBERED, ""));
      if (last?.kind === "ol") last.items.push(item);
      else blocks.push({ kind: "ol", items: [item] });
    } else if (/^#{1,6}\s/.test(line.trim()) || (/:$/.test(line.trim()) && line.trim().length <= 60 && !/[.!?]\s/.test(line))) {
      blocks.push({ kind: "h", lines: [tidy(line).replace(/:$/, "")] });
    } else if (last?.kind === "p" && last.lines.length) {
      last.lines.push(tidy(line));
    } else {
      blocks.push({ kind: "p", lines: [tidy(line)] });
    }
  }
  return blocks.filter((b) => ("lines" in b ? b.lines.length > 0 : b.items.length > 0));
}

/** "Explore study materials: use the search…" → bold lead-in when the label is short. */
function Item({ text }: { text: string }) {
  const m = text.match(/^([^:.!?]{2,60}):\s+(.+)$/);
  return m ? <><strong className="font-semibold text-navy-950">{m[1]}:</strong> {m[2]}</> : <>{text}</>;
}

/** The blinking cursor shown at the end of an answer while it is still being written. */
export function StreamCaret() {
  return <span aria-hidden className="ml-0.5 inline-block h-[1.05em] w-[2px] translate-y-[0.18em] animate-caret rounded-full bg-current opacity-70" />;
}

export function AgentText({ text, className, size = "base", streaming = false }: {
  text: string | null | undefined; className?: string; size?: "sm" | "base"; streaming?: boolean;
}) {
  if (!text) return streaming ? <StreamCaret /> : null;
  const body = size === "sm" ? "text-sm" : "text-[15px]";
  const blocks = parse(text);
  const lastBlock = blocks.length - 1;
  const caret = (i: number, last: boolean) => (streaming && i === lastBlock && last ? <StreamCaret /> : null);
  return (
    <div className={cn("space-y-3 leading-relaxed text-navy-950", body, className)}>
      {blocks.map((b, i): React.ReactNode => {
        if (b.kind === "h") return <h3 key={i} className="pt-1 font-semibold text-navy-950">{b.lines[0]}{caret(i, true)}</h3>;
        if (b.kind === "p") return <p key={i}>{b.lines.map((l, j) => <span key={j}>{j ? <br /> : null}<Item text={l} />{caret(i, j === b.lines.length - 1)}</span>)}</p>;
        const List = b.kind === "ol" ? "ol" : "ul";
        return (
          <List key={i} className={cn("space-y-1.5 pl-5", b.kind === "ol" ? "list-decimal" : "list-disc", "marker:text-slate-500")}>
            {b.items.map((it, j) => <li key={j} className="pl-1"><Item text={it} />{caret(i, j === b.items.length - 1)}</li>)}
          </List>
        );
      })}
    </div>
  );
}
