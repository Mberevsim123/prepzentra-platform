"use client";

import { Sparkles, Wand2 } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { ApiError } from "@/lib/api/client";
import * as api from "../api";

/**
 * "Fill with AI" for the material forms. The Content agent drafts the fields from a short brief (and, when editing,
 * from the material's uploaded PDF); the values are written into the open form for the admin to review and edit.
 * Nothing is saved until the admin submits the form, and the price is only filled when the brief states it.
 */
export function AiFillBar({ productId, getCurrent, onFill }: {
  productId?: string;
  /** Controlled forms: read the current values instead of the surrounding <form>. */
  getCurrent?: () => Record<string, string>;
  /** Controlled forms: apply the drafted values and return the names of the fields that changed. */
  onFill?: (fields: Record<string, string | number>) => string[];
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const [brief, setBrief] = React.useState("");
  const [busy, setBusy] = React.useState(false);
  const [notes, setNotes] = React.useState<string[] | null>(null);
  const [filled, setFilled] = React.useState<string[]>([]);

  async function fill() {
    const form = ref.current?.closest("form");
    if (!form && !getCurrent) return;
    const current: Record<string, string> = getCurrent ? getCurrent() : {};
    if (!getCurrent && form) new FormData(form).forEach((v, k) => { if (typeof v === "string" && v.trim()) current[k] = v; });
    setBusy(true);
    try {
      const d = await api.assistMaterial({ brief, current, product_id: productId ?? null });
      const changed: string[] = onFill ? onFill(d.fields as Record<string, string | number>) : [];
      for (const [name, value] of onFill || !form ? [] : Object.entries(d.fields)) {
        const el = form?.elements.namedItem(name);
        if (el instanceof HTMLInputElement || el instanceof HTMLTextAreaElement || el instanceof HTMLSelectElement) {
          if (el instanceof HTMLSelectElement && ![...el.options].some((o) => o.value === String(value))) continue;
          el.value = String(value);
          el.dispatchEvent(new Event("input", { bubbles: true }));
          el.classList.add("ring-2", "ring-sun-400");
          window.setTimeout(() => el.classList.remove("ring-2", "ring-sun-400"), 2500);
          changed.push(name);
        }
      }
      setFilled(changed);
      setNotes(d.notes);
      toast.success(changed.length ? `Filled ${changed.length} field${changed.length === 1 ? "" : "s"} — review before saving.` : "No fields could be drafted.");
    } catch (e) {
      toast.error(e instanceof ApiError ? e.message : "AI assistance is unavailable right now.");
    } finally {
      setBusy(false);
    }
  }

  return (
    <div ref={ref} className="rounded-lg border border-sun-300 bg-sun-50/70 p-3">
      <label htmlFor="ai-brief" className="flex items-center gap-1.5 text-sm font-semibold text-navy-950">
        <Sparkles className="size-4 text-sun-700" aria-hidden /> Fill with AI
      </label>
      <p className="mt-0.5 text-xs text-slate-600">
        {productId ? "Optionally add notes; the agent also reads this material's uploaded PDF." : "Describe the material: exam, subject, year, what's inside and the price if decided."}
      </p>
      <div className="mt-2 flex flex-col gap-2 sm:flex-row">
        <textarea id="ai-brief" value={brief} onChange={(e) => setBrief(e.target.value)} rows={2} maxLength={3000}
          placeholder="e.g. LUTH School of Nursing 2027 entrance past questions, English & Biology, 300 solved questions, ₦3,500"
          className="min-h-11 flex-1 rounded-md border border-input bg-white px-3 py-2 text-sm text-navy-950 placeholder:text-slate-500" />
        <Button type="button" onClick={fill} loading={busy} disabled={busy || (!productId && brief.trim().length < 5)} className="sm:self-start">
          <Wand2 /> {busy ? "Drafting…" : "Fill the form"}
        </Button>
      </div>
      {notes ? (
        <div className="mt-2 text-xs text-slate-700">
          {filled.length ? <p className="font-medium text-navy-950">Drafted: {filled.map((f) => f.replace("_id", "").replace("_", " ")).join(", ")}. Check every field before saving.</p> : null}
          {notes.length ? <ul className="mt-1 list-disc space-y-0.5 pl-4">{notes.map((n) => <li key={n}>{n}</li>)}</ul> : null}
        </div>
      ) : null}
    </div>
  );
}
