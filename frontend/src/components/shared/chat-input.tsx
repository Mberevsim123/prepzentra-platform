"use client";

import { ArrowUp, Loader2 } from "lucide-react";
import * as React from "react";
import { cn } from "@/lib/utils";

/**
 * Chat-style message box: an auto-growing text area with the send button inside it. Enter sends, Shift+Enter adds a
 * new line. The button is an icon with an accessible label, disabled until there is enough text.
 */
export function ChatInput({
  id, value, onChange, onSend, busy = false, disabled = false, minLength = 3, maxLength = 2000,
  placeholder = "Type your message…", label = "Your message", className,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  onSend: () => void;
  busy?: boolean;
  disabled?: boolean;
  minLength?: number;
  maxLength?: number;
  placeholder?: string;
  label?: string;
  className?: string;
}) {
  const ref = React.useRef<HTMLTextAreaElement>(null);
  const canSend = !busy && !disabled && value.trim().length >= minLength;

  // Grow with the content up to ~5 lines, then scroll.
  React.useLayoutEffect(() => {
    const el = ref.current;
    if (!el) return;
    el.style.height = "auto";
    el.style.height = `${Math.min(el.scrollHeight, 140)}px`;
  }, [value]);

  return (
    <div
      className={cn(
        "flex items-end gap-2 rounded-2xl border border-input bg-white py-1.5 pl-4 pr-1.5 shadow-sm transition",
        "focus-within:border-cta focus-within:ring-2 focus-within:ring-cta/25",
        className,
      )}
    >
      <label htmlFor={id} className="sr-only">{label}</label>
      <textarea
        ref={ref}
        id={id}
        rows={1}
        value={value}
        maxLength={maxLength}
        placeholder={placeholder}
        onChange={(e) => onChange(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && !e.shiftKey && !e.nativeEvent.isComposing) {
            e.preventDefault();
            if (canSend) onSend();
          }
        }}
        className="max-h-[140px] min-h-9 flex-1 resize-none bg-transparent py-2 text-[15px] leading-6 text-navy-950 outline-none placeholder:text-slate-500 focus-visible:outline-none"
      />
      <button
        type="submit"
        aria-label={busy ? "Sending" : "Send"}
        disabled={!canSend}
        className={cn(
          "mb-0.5 flex size-9 shrink-0 items-center justify-center rounded-full transition-colors",
          canSend ? "bg-cta text-cta-fg hover:bg-cta-hover" : "bg-slate-200 text-slate-500",
        )}
      >
        {busy ? <Loader2 className="size-4 animate-spin" aria-hidden /> : <ArrowUp className="size-5" strokeWidth={2.25} aria-hidden />}
      </button>
    </div>
  );
}
