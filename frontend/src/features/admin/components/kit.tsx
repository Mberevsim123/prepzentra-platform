"use client";

/**
 * Admin console building blocks. One table, one drawer, one confirm-with-reason dialog and one action runner, so
 * every section looks and behaves the same: consistent loading/empty/error states, toasts, step-up MFA handling.
 */

import { ChevronLeft, ChevronRight, FileUp, ImagePlus, Inbox, Search, ShieldCheck, Trash2 } from "lucide-react";
import * as React from "react";
import { toast } from "sonner";
import { ErrorState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Modal, Sheet, SheetContent } from "@/components/ui/overlays";
import { Badge, Field, Input, Select, Skeleton, Textarea } from "@/components/ui/primitives";
import { stepUp } from "@/features/auth/api";
import { MfaCodeForm } from "@/features/auth/components/auth-forms";
import { ApiError } from "@/lib/api/client";
import type { Page } from "@/lib/api/types";
import { cn, humanize } from "@/lib/utils";

// ================================================================================================ step-up MFA
type StepUpCtx = { run: <T>(fn: () => Promise<T>) => Promise<T> };
const StepUpContext = React.createContext<StepUpCtx | null>(null);

/**
 * High-risk actions (refund decisions, reconciliation) need a fresh MFA proof. When the backend answers
 * STEP_UP_REQUIRED we ask for a code, call /auth/mfa/step-up, then retry the SAME request (same idempotency key).
 */
export function StepUpProvider({ children }: { children: React.ReactNode }) {
  const [pending, setPending] = React.useState<{ resolve: () => void; reject: (e: unknown) => void } | null>(null);

  const run = React.useCallback(async <T,>(fn: () => Promise<T>): Promise<T> => {
    try {
      return await fn();
    } catch (error) {
      if (!(error instanceof ApiError && error.code === "STEP_UP_REQUIRED")) throw error;
      await new Promise<void>((resolve, reject) => setPending({ resolve, reject }));
      return fn();
    }
  }, []);

  return (
    <StepUpContext.Provider value={{ run }}>
      {children}
      <Modal
        open={!!pending}
        onOpenChange={(open) => {
          if (!open && pending) {
            pending.reject(new ApiError(403, "STEP_UP_CANCELLED", "Verification cancelled."));
            setPending(null);
          }
        }}
        title="Confirm it's you"
        description="This action needs a fresh code from your authenticator app. You won't be asked again for 10 minutes."
      >
        <MfaCodeForm
          submitLabel="Verify and continue"
          onSubmit={async (code) => {
            await stepUp(code);
            pending?.resolve();
            setPending(null);
          }}
        />
      </Modal>
    </StepUpContext.Provider>
  );
}

export function useStepUp(): StepUpCtx {
  const ctx = React.useContext(StepUpContext);
  if (!ctx) throw new Error("useStepUp must be used inside <StepUpProvider>");
  return ctx;
}

/** Runs an admin mutation with step-up handling, a busy flag and success/error toasts. */
export function useAction() {
  const { run } = useStepUp();
  const [busy, setBusy] = React.useState<string | null>(null);
  const exec = React.useCallback(
    async <T,>(key: string, fn: () => Promise<T>, success?: string): Promise<T | undefined> => {
      setBusy(key);
      try {
        const result = await run(fn);
        if (success) toast.success(success);
        return result;
      } catch (e) {
        if (e instanceof ApiError && e.code === "STEP_UP_CANCELLED") return undefined;
        if (e instanceof ApiError) {
          // Show the server's reasons (e.g. what still blocks publication), not just the headline.
          const reasons = Array.isArray(e.details) ? e.details.filter((d): d is string => typeof d === "string") : [];
          toast.error(`${e.message}${e.correlationId ? ` (ref ${e.correlationId})` : ""}`, reasons.length ? { description: reasons.join(" ") } : undefined);
        } else toast.error("Something went wrong. Please try again.");
        return undefined;
      } finally {
        setBusy(null);
      }
    },
    [run],
  );
  return { exec, busy };
}

// ================================================================================================ data loading
export function useLoad<T>(load: () => Promise<T>, deps: React.DependencyList) {
  const [state, setState] = React.useState<{ data: T | null; error: unknown; loading: boolean }>({ data: null, error: null, loading: true });
  const [nonce, setNonce] = React.useState(0);
  React.useEffect(() => {
    let live = true;
    setState((s) => ({ ...s, loading: true, error: null }));
    load().then(
      (data) => live && setState({ data, error: null, loading: false }),
      (error) => live && setState({ data: null, error, loading: false }),
    );
    return () => {
      live = false;
    };
    // `load` is intentionally excluded: callers list what it depends on in `deps`.
  }, [...deps, nonce]);
  return { ...state, reload: React.useCallback(() => setNonce((n) => n + 1), []) };
}

/** Paged list with filters; resets to page 1 whenever a filter changes. */
export function useList<T, F extends Record<string, string>>(fetcher: (q: F & { page: number; page_size: number }) => Promise<Page<T>>, initial: F, pageSize = 20) {
  const [filters, setFilters] = React.useState<F>(initial);
  const [page, setPage] = React.useState(1);
  const result = useLoad(() => fetcher({ ...clean(filters), page, page_size: pageSize } as F & { page: number; page_size: number }), [JSON.stringify(filters), page]);
  const setFilter = React.useCallback((key: keyof F, value: string) => {
    setFilters((f) => ({ ...f, [key]: value }));
    setPage(1);
  }, []);
  return { ...result, filters, setFilter, page, setPage, pageSize };
}

const clean = <F extends Record<string, string>>(f: F) => Object.fromEntries(Object.entries(f).filter(([, v]) => v !== "")) as F;

/** Debounced text input for list search. */
export function SearchBox({ value, onChange, placeholder, label }: { value: string; onChange: (v: string) => void; placeholder: string; label: string }) {
  const [text, setText] = React.useState(value);
  React.useEffect(() => {
    const t = setTimeout(() => text !== value && onChange(text.trim()), 350);
    return () => clearTimeout(t);
  }, [text, value, onChange]);
  return (
    <div className="relative min-w-0 flex-1 sm:max-w-xs">
      <Search className="pointer-events-none absolute left-3 top-1/2 size-4 -translate-y-1/2 text-slate-500" aria-hidden />
      <Input aria-label={label} placeholder={placeholder} value={text} onChange={(e) => setText(e.target.value)} className="h-10 pl-9" type="search" />
    </div>
  );
}

export function FilterSelect({ label, value, onChange, options }: { label: string; value: string; onChange: (v: string) => void; options: (string | { value: string; label: string })[] }) {
  return (
    <Select aria-label={label} value={value} onChange={(e) => onChange(e.target.value)} className="h-10 sm:w-48">
      <option value="">{label}: all</option>
      {options.map((o) => {
        const opt = typeof o === "string" ? { value: o, label: humanize(o) } : o;
        return <option key={opt.value} value={opt.value}>{opt.label}</option>;
      })}
    </Select>
  );
}

export function Toolbar({ children }: { children: React.ReactNode }) {
  return <div className="mb-4 flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">{children}</div>;
}

// ================================================================================================ layout pieces
export function AdminHeader({ title, description, actions }: { title: string; description?: string; actions?: React.ReactNode }) {
  return (
    <div className="mb-6 flex flex-col gap-3 sm:flex-row sm:items-end sm:justify-between">
      <div>
        <h1 className="text-xl font-bold text-navy-950 sm:text-2xl">{title}</h1>
        {description ? <p className="mt-1 max-w-3xl text-sm text-slate-600">{description}</p> : null}
      </div>
      {actions ? <div className="flex flex-wrap gap-2">{actions}</div> : null}
    </div>
  );
}

const TONES: Record<string, "success" | "warning" | "danger" | "neutral" | "navy"> = {
  ACTIVE: "success", PUBLISHED: "success", SUCCEEDED: "success", PAID: "success", DONE: "success", PROCESSED: "success", GENERATED: "success", READY: "success", APPROVED: "success", COMPLETED: "success", DELIVERED: "success", RESOLVED: "success", CLEAN: "success", success: "success",
  PENDING: "warning", PENDING_PAYMENT: "warning", PENDING_APPROVAL: "warning", OPEN: "warning", DRAFT: "warning", UNKNOWN: "warning", RECEIVED: "warning", PROCESSING: "warning", SCHEDULED: "navy", IN_PROGRESS: "navy", SENT: "navy", INITIATED: "neutral",
  FAILED: "danger", REJECTED: "danger", REVOKED: "danger", SUSPENDED: "danger", LOCKED: "danger", BOUNCED: "danger", COMPLAINED: "danger", denied: "danger", DENIED: "danger",
  QUEUED: "navy", RUNNING: "navy", PLANNING: "navy", VALIDATING: "navy", CREATED: "neutral", AWAITING_APPROVAL: "warning", APPROVAL_REQUIRED: "warning", ALLOWED: "success", INACTIVE: "neutral",
  ARCHIVED: "neutral", CANCELLED: "neutral", EXPIRED: "neutral", ABANDONED: "neutral", CLOSED: "neutral", IGNORED: "neutral", DISABLED: "neutral", SUPERSEDED: "neutral", REFUNDED: "neutral", PARTIALLY_REFUNDED: "neutral", ERASED: "neutral", WITHDRAWN: "neutral",
};

export function StatusPill({ status }: { status: string | null | undefined }) {
  if (!status) return <span className="text-slate-500">—</span>;
  return <Badge tone={TONES[status] ?? "neutral"}>{humanize(status)}</Badge>;
}

export function Mono({ children, className }: { children: React.ReactNode; className?: string }) {
  return <span className={cn("font-mono text-xs text-navy-950", className)}>{children}</span>;
}

export function KeyValues({ items }: { items: [string, React.ReactNode][] }) {
  return (
    <dl className="grid gap-x-6 gap-y-3 text-sm sm:grid-cols-2">
      {items.map(([k, v]) => (
        <div key={k} className="min-w-0">
          <dt className="text-xs font-medium uppercase tracking-wide text-slate-500">{k}</dt>
          <dd className="mt-0.5 break-words text-navy-950">{v ?? "—"}</dd>
        </div>
      ))}
    </dl>
  );
}

export function JsonBlock({ value }: { value: unknown }) {
  return <pre className="max-h-80 overflow-auto rounded-md border border-border bg-slate-50 p-3 font-mono text-xs leading-relaxed text-navy-950">{JSON.stringify(value, null, 2)}</pre>;
}

export function DrawerSection({ title, children, actions }: { title: string; children: React.ReactNode; actions?: React.ReactNode }) {
  return (
    <section className="border-b border-border px-5 py-5 last:border-0">
      <div className="mb-3 flex items-center justify-between gap-3">
        <h3 className="text-sm font-semibold text-navy-950">{title}</h3>
        {actions}
      </div>
      {children}
    </section>
  );
}

/** Right-hand detail drawer, wider than the mobile nav sheet. */
export function Drawer({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  return (
    <Sheet open={open} onOpenChange={(o) => !o && onClose()}>
      <SheetContent title={title} description={title} className="max-w-2xl sm:w-[42rem]">
        {children}
      </SheetContent>
    </Sheet>
  );
}

// ================================================================================================ table
export interface Column<T> {
  header: string;
  /** keep the header for screen readers only (e.g. a row-actions column) */
  srHeader?: boolean;
  cell: (row: T) => React.ReactNode;
  className?: string;
  align?: "right";
}

export function DataTable<T extends { id: string }>({
  caption,
  columns,
  rows,
  loading,
  error,
  onRetry,
  onRowClick,
  empty = "Nothing to show.",
}: {
  caption: string;
  columns: Column<T>[];
  rows: T[] | null | undefined;
  loading?: boolean;
  error?: unknown;
  onRetry?: () => void;
  onRowClick?: (row: T) => void;
  empty?: string;
}) {
  if (error) {
    const msg = error instanceof ApiError ? error.message : "The request failed.";
    return <ErrorState title="Couldn't load this list" description={msg} action={onRetry ? <Button variant="outline" onClick={onRetry}>Try again</Button> : undefined} />;
  }
  return (
    <div className="overflow-x-auto rounded-lg border border-border bg-white">
      <table className="w-full min-w-[44rem] text-left text-sm">
        <caption className="sr-only">{caption}</caption>
        <thead className="border-b border-border bg-slate-50">
          <tr>
            {columns.map((c) => (
              <th key={c.header} scope="col" className={cn("px-4 py-2.5 text-xs font-semibold uppercase tracking-wide text-slate-600", c.align === "right" && "text-right", c.className)}>
                {c.srHeader ? <span className="sr-only">{c.header}</span> : c.header}
              </th>
            ))}
          </tr>
        </thead>
        <tbody className="divide-y divide-border">
          {loading && !rows?.length
            ? Array.from({ length: 5 }, (_, i) => (
                <tr key={i}>
                  {columns.map((c) => (
                    <td key={c.header} className="px-4 py-3.5"><Skeleton className="h-4 w-full max-w-40" /></td>
                  ))}
                </tr>
              ))
            : rows?.map((row) => (
                <tr
                  key={row.id}
                  className={cn("transition-colors", onRowClick && "cursor-pointer hover:bg-navy-50/60 focus-within:bg-navy-50/60", loading && "opacity-60")}
                  onClick={onRowClick ? () => onRowClick(row) : undefined}
                >
                  {columns.map((c, idx) => (
                    <td key={c.header} className={cn("px-4 py-3 align-middle", c.align === "right" && "text-right", c.className)}>
                      {idx === 0 && onRowClick ? (
                        <button type="button" className="text-left font-medium text-navy-950 underline-offset-4 hover:underline" onClick={(e) => { e.stopPropagation(); onRowClick(row); }}>
                          {c.cell(row)}
                        </button>
                      ) : (
                        c.cell(row)
                      )}
                    </td>
                  ))}
                </tr>
              ))}
          {!loading && !rows?.length ? (
            <tr>
              <td colSpan={columns.length} className="px-4 py-14 text-center">
                <Inbox className="mx-auto size-8 text-slate-400" aria-hidden />
                <p className="mt-2 text-sm text-slate-600">{empty}</p>
              </td>
            </tr>
          ) : null}
        </tbody>
      </table>
    </div>
  );
}

export function Pager({ page, pageSize, total, onPage }: { page: number; pageSize: number; total: number; onPage: (p: number) => void }) {
  const pages = Math.max(1, Math.ceil(total / pageSize));
  const from = total ? (page - 1) * pageSize + 1 : 0;
  return (
    <div className="mt-3 flex items-center justify-between text-sm text-slate-600">
      <span aria-live="polite">{from}–{Math.min(total, page * pageSize)} of {total}</span>
      <div className="flex gap-1">
        <Button variant="outline" size="sm" disabled={page <= 1} onClick={() => onPage(page - 1)} aria-label="Previous page"><ChevronLeft /></Button>
        <Button variant="outline" size="sm" disabled={page >= pages} onClick={() => onPage(page + 1)} aria-label="Next page"><ChevronRight /></Button>
      </div>
    </div>
  );
}

// ================================================================================================ dialogs
export interface FieldSpec {
  name: string;
  label: string;
  type?: "text" | "textarea" | "number" | "select" | "date" | "datetime-local" | "checkbox" | "money" | "image" | "pdf";
  options?: { value: string; label: string }[];
  required?: boolean;
  minLength?: number;
  maxLength?: number;
  hint?: string;
  defaultValue?: string | number | boolean | null;
  /** `image` fields: largest accepted file in bytes (the backend enforces the same limit). */
  maxBytes?: number;
}

export type FormValues = Record<string, string | boolean | File | null>;

const IMAGE_TYPES = ["image/jpeg", "image/png", "image/webp"];
export const MAX_IMAGE_BYTES = 2 * 1024 * 1024; // backend MAX_IMAGE_BYTES

/** Validates a chosen image; returns an error message or null. */
export function imageProblem(file: File, maxBytes = MAX_IMAGE_BYTES): string | null {
  if (!IMAGE_TYPES.includes(file.type)) return "Use a JPG, PNG or WebP image.";
  if (file.size > maxBytes) return `Images must be ${Math.round(maxBytes / 1024 / 1024)} MB or smaller.`;
  return null;
}

export const MAX_PDF_BYTES = 50 * 1024 * 1024; // backend MAX_UPLOAD_BYTES

/** Validates a chosen PDF; returns an error message or null. */
export function pdfProblem(file: File, maxBytes = MAX_PDF_BYTES): string | null {
  if (!/\.pdf$/i.test(file.name) || (file.type && file.type !== "application/pdf")) return "Choose a PDF file.";
  if (file.size > maxBytes) return `PDFs must be ${Math.round(maxBytes / 1024 / 1024)} MB or smaller.`;
  return null;
}

const sizeLabel = (n: number) => (n >= 1_048_576 ? `${(n / 1_048_576).toFixed(1)} MB` : `${Math.max(1, Math.round(n / 1024))} KB`);

/** PDF picker (the document buyers download). Uploaded by the caller after the record exists. */
function PdfField({ id, value, onChange, maxBytes }: { id: string; value: File | null; onChange: (f: File | null, error: string | null) => void; maxBytes?: number }) {
  const input = React.useRef<HTMLInputElement>(null);
  return (
    <div className="flex items-center gap-4 rounded-lg border-2 border-dashed border-border bg-slate-50/60 p-3">
      <div className={`flex size-20 shrink-0 items-center justify-center rounded-md border ${value ? "border-emerald-200 bg-emerald-50 text-emerald-700" : "border-border bg-white text-slate-400"}`}>
        <FileUp className="size-7" aria-hidden />
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="truncate text-sm text-slate-700">{value ? `${value.name} · ${sizeLabel(value.size)}` : "PDF up to 50 MB. Virus-scanned automatically."}</p>
        <div className="flex gap-2">
          <input
            ref={input}
            id={id}
            type="file"
            accept="application/pdf,.pdf"
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0] ?? null;
              e.target.value = "";
              if (!file) return;
              const problem = pdfProblem(file, maxBytes);
              onChange(problem ? null : file, problem);
            }}
          />
          <Button type="button" size="sm" variant="outline" onClick={() => input.current?.click()}>
            <FileUp /> {value ? "Change PDF" : "Choose PDF"}
          </Button>
          {value ? <Button type="button" size="sm" variant="ghost" onClick={() => onChange(null, null)}><Trash2 /> Remove</Button> : null}
        </div>
      </div>
    </div>
  );
}

/** Cover-image picker with live preview. The file is uploaded by the caller after the record exists. */
function ImageField({ id, value, onChange, maxBytes }: { id: string; value: File | null; onChange: (f: File | null, error: string | null) => void; maxBytes?: number }) {
  const input = React.useRef<HTMLInputElement>(null);
  const [preview, setPreview] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (!value) return setPreview(null);
    const url = URL.createObjectURL(value);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [value]);
  return (
    <div className="flex items-center gap-4 rounded-lg border-2 border-dashed border-border bg-slate-50/60 p-3">
      <div className="flex size-20 shrink-0 items-center justify-center overflow-hidden rounded-md border border-border bg-white text-slate-400">
        {preview ? <img src={preview} alt="Selected cover preview" className="size-full object-cover" /> : <ImagePlus className="size-7" aria-hidden />}
      </div>
      <div className="min-w-0 flex-1 space-y-2">
        <p className="truncate text-sm text-slate-700">{value ? value.name : "Flat front cover, portrait 5:7 at 1000×1400 px (min 750×1050). JPG, PNG or WebP, up to 2 MB."}</p>
        <div className="flex gap-2">
          <input
            ref={input}
            id={id}
            type="file"
            accept={IMAGE_TYPES.join(",")}
            className="sr-only"
            onChange={(e) => {
              const file = e.target.files?.[0] ?? null;
              e.target.value = "";
              if (!file) return;
              const problem = imageProblem(file, maxBytes);
              onChange(problem ? null : file, problem);
            }}
          />
          <Button type="button" size="sm" variant="outline" onClick={() => input.current?.click()}>
            <ImagePlus /> {value ? "Change image" : "Upload image"}
          </Button>
          {value ? <Button type="button" size="sm" variant="ghost" onClick={() => onChange(null, null)}><Trash2 /> Remove</Button> : null}
        </div>
      </div>
    </div>
  );
}

/**
 * Generic form dialog used for every create/edit/confirm action. `money` fields are typed in naira and converted
 * to integer kobo by the caller via `nairaToKobo`; nothing financial is computed here.
 */
export function FormDialog({
  open,
  onOpenChange,
  title,
  description,
  fields,
  submitLabel,
  tone = "primary",
  onSubmit,
  warning,
}: {
  open: boolean;
  onOpenChange: (o: boolean) => void;
  title: string;
  description?: string;
  fields: FieldSpec[];
  submitLabel: string;
  tone?: "primary" | "destructive" | "navy";
  onSubmit: (values: FormValues) => Promise<boolean | void>;
  warning?: React.ReactNode;
}) {
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState(false);
  const [files, setFiles] = React.useState<Record<string, File | null>>({});
  React.useEffect(() => {
    if (!open) setFiles({});
  }, [open]);

  async function submit(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    const d = new FormData(event.currentTarget);
    const values: FormValues = {};
    const found: Record<string, string> = {};
    for (const f of fields) {
      if (f.type === "checkbox") {
        values[f.name] = d.get(f.name) === "on";
        continue;
      }
      if (f.type === "image" || f.type === "pdf") {
        values[f.name] = files[f.name] ?? null;
        if (f.required && !files[f.name]) found[f.name] = f.type === "pdf" ? "Choose a PDF." : "Choose an image.";
        continue;
      }
      const v = String(d.get(f.name) ?? "").trim();
      values[f.name] = v;
      if (f.required && !v) found[f.name] = "Required.";
      else if (v && f.minLength && v.length < f.minLength) found[f.name] = `At least ${f.minLength} characters.`;
      else if (v && f.type === "money" && !/^\d+(\.\d{1,2})?$/.test(v)) found[f.name] = "Enter an amount in naira, e.g. 3500 or 3500.50.";
    }
    setErrors(found);
    if (Object.keys(found).length) return;
    setBusy(true);
    try {
      const ok = await onSubmit(values);
      if (ok !== false) onOpenChange(false);
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal open={open} onOpenChange={onOpenChange} title={title} description={description}>
      <form onSubmit={submit} noValidate className="space-y-4">
        {warning}
        {fields.map((f) => {
          const id = `fd-${f.name}`;
          const dv = f.defaultValue ?? undefined;
          if (f.type === "checkbox")
            return (
              <label key={f.name} className="flex items-start gap-2.5 text-sm text-slate-700">
                <input type="checkbox" name={f.name} defaultChecked={!!dv} className="mt-0.5 size-4 accent-emerald-700" />
                <span>{f.label}{f.hint ? <span className="block text-slate-500">{f.hint}</span> : null}</span>
              </label>
            );
          if (f.type === "image" || f.type === "pdf") {
            const Picker = f.type === "pdf" ? PdfField : ImageField;
            return (
              <Field key={f.name} id={id} label={f.label + (f.required ? "" : " (optional)")} hint={f.hint} error={errors[f.name]}>
                <Picker
                  id={id}
                  value={files[f.name] ?? null}
                  maxBytes={f.maxBytes}
                  onChange={(file, problem) => {
                    setFiles((cur) => ({ ...cur, [f.name]: file }));
                    setErrors((cur) => {
                      const { [f.name]: _drop, ...rest } = cur;
                      return problem ? { ...rest, [f.name]: problem } : rest;
                    });
                  }}
                />
              </Field>
            );
          }
          return (
            <Field key={f.name} id={id} label={f.label + (f.required ? "" : " (optional)")} hint={f.hint} error={errors[f.name]}>
              {f.type === "textarea" ? (
                <Textarea id={id} name={f.name} rows={4} maxLength={f.maxLength} defaultValue={dv as string | undefined} />
              ) : f.type === "select" ? (
                <Select id={id} name={f.name} defaultValue={(dv as string | undefined) ?? ""}>
                  {!f.required ? <option value="">None</option> : null}
                  {f.options?.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
                </Select>
              ) : (
                <Input
                  id={id}
                  name={f.name}
                  type={f.type === "money" ? "text" : f.type ?? "text"}
                  inputMode={f.type === "money" || f.type === "number" ? "decimal" : undefined}
                  maxLength={f.maxLength}
                  defaultValue={dv as string | number | undefined}
                />
              )}
            </Field>
          );
        })}
        <div className="flex justify-end gap-2 pt-2">
          <Button type="button" variant="ghost" onClick={() => onOpenChange(false)}>Cancel</Button>
          <Button type="submit" variant={tone} loading={busy}>{submitLabel}</Button>
        </div>
      </form>
    </Modal>
  );
}

/** Naira text → integer kobo without floating-point error ("3500.5" → 350050). */
export function nairaToKobo(value: string): number {
  const [whole = "0", frac = ""] = value.split(".");
  return Number(whole) * 100 + Number((frac + "00").slice(0, 2));
}

/** Small hook pairing a dialog's open state with the record it acts on. */
export function useDialog<T = true>() {
  const [target, setTarget] = React.useState<T | null>(null);
  return { target, open: (t: T) => setTarget(t), close: () => setTarget(null), props: { open: target !== null, onOpenChange: (o: boolean) => !o && setTarget(null) } };
}

export function SecurityNote({ children }: { children: React.ReactNode }) {
  return (
    <p className="flex items-start gap-2 rounded-md border border-navy-100 bg-navy-50 px-3 py-2 text-xs leading-relaxed text-navy-900">
      <ShieldCheck className="mt-0.5 size-4 shrink-0" aria-hidden />
      <span>{children}</span>
    </p>
  );
}

export const shortId = (id: string | null | undefined) => (id ? id.slice(0, 8).toUpperCase() : "—");

/**
 * The one delete control: asks for confirmation, then deletes. If the server refuses because the record is still in
 * use (409), its message says what uses it and what to do instead (archive, deactivate, reassign), shown as a toast.
 */
export function DeleteButton({
  what,
  name,
  onDelete,
  onDone,
  note,
  label,
  size = "sm",
  variant = "ghost",
}: {
  /** e.g. "material", "category" */
  what: string;
  /** the record's display name, quoted in the dialog */
  name: string;
  onDelete: () => Promise<unknown>;
  onDone?: () => void;
  /** extra consequence shown in the dialog */
  note?: React.ReactNode;
  /** visible text; icon only (with an accessible name) when omitted */
  label?: string;
  size?: "sm" | "md";
  variant?: "ghost" | "outline" | "destructive";
}) {
  const [open, setOpen] = React.useState(false);
  const { exec, busy } = useAction();
  // Rows open their record on click; keep this control's clicks (and its dialog's, which bubble through the portal) local.
  const stop = (e: React.SyntheticEvent) => e.stopPropagation();
  return (
    <span className="contents" onClick={stop} onKeyDown={stop}>
      <Button
        type="button"
        size={size}
        variant={variant}
        aria-label={label ? undefined : `Delete ${what} ${name}`}
        className={variant === "ghost" ? "text-red-700 hover:bg-red-50 hover:text-red-800" : undefined}
        onClick={() => setOpen(true)}
      >
        <Trash2 /> {label ?? null}
      </Button>
      <Modal open={open} onOpenChange={setOpen} title={`Delete this ${what}?`} description={`“${name}” will be permanently deleted. This can't be undone.`}>
        {note ? <div className="mb-4 rounded-md border border-amber-200 bg-amber-50 px-3 py-2 text-sm text-amber-900">{note}</div> : null}
        <p className="text-sm text-slate-600">The deletion is recorded in the audit log under your name.</p>
        <div className="mt-6 flex justify-end gap-2">
          <Button type="button" variant="outline" onClick={() => setOpen(false)}>Cancel</Button>
          <Button
            type="button"
            variant="destructive"
            loading={busy === "delete"}
            onClick={async () => {
              const ok = await exec("delete", async () => { await onDelete(); return true; }, `Deleted ${what}.`);
              if (ok) {
                setOpen(false);
                onDone?.();
              }
            }}
          >
            <Trash2 /> Delete {what}
          </Button>
        </div>
      </Modal>
    </span>
  );
}
