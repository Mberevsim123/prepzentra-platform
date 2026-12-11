"use client";

import { ArrowLeft, FileText, ImagePlus, Save, Send, Sparkles, Trash2, X } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import { cn } from "@/lib/utils";
import * as api from "../api";
import { AiFillBar } from "../components/ai-fill";
import { type FormValues, imageProblem, pdfProblem, useAction } from "../components/kit";
import { isSuperAdmin, productInput, useTaxonomy } from "./catalogue";

/*
 * Full-page "Add new material" editor, laid out like a CMS post editor: the content (title, summary, description)
 * on the left, and the settings that describe it (publishing, pricing, classification, cover, file) in a sidebar of
 * compact panels on the right. On a desktop screen everything fits without scrolling the page; only the
 * description box scrolls inside itself once the text is long.
 */

const control =
  "h-9 w-full rounded-md border border-input bg-white px-2.5 text-sm text-navy-950 placeholder:text-slate-400 " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";

function Panel({ title, children, className }: { title: string; children: React.ReactNode; className?: string }) {
  return (
    <section className={cn("rounded-lg border border-border bg-white", className)} aria-label={title}>
      <h2 className="border-b border-border px-3 py-1.5 text-xs font-semibold uppercase tracking-wide text-slate-600">{title}</h2>
      <div className="space-y-2 p-3">{children}</div>
    </section>
  );
}

function Label({ htmlFor, children, optional }: { htmlFor: string; children: React.ReactNode; optional?: boolean }) {
  return (
    <label htmlFor={htmlFor} className="mb-0.5 block text-xs font-medium text-slate-700">
      {children}
      {optional ? <span className="font-normal text-slate-400"> (optional)</span> : null}
    </label>
  );
}

function ErrorText({ id, children }: { id: string; children?: string }) {
  return children ? <p id={id} className="mt-1 text-xs text-red-700">{children}</p> : null;
}

/** One-line file picker (cover image or PDF) that fits a sidebar panel. */
function CompactFile({ kind, value, onChange }: { kind: "image" | "pdf"; value: File | null; onChange: (f: File | null) => void }) {
  const input = React.useRef<HTMLInputElement>(null);
  const [preview, setPreview] = React.useState<string | null>(null);
  React.useEffect(() => {
    if (kind !== "image" || !value) return setPreview(null);
    const url = URL.createObjectURL(value);
    setPreview(url);
    return () => URL.revokeObjectURL(url);
  }, [kind, value]);
  const Icon = kind === "image" ? ImagePlus : FileText;
  return (
    <div className="flex items-center gap-3">
      <button
        type="button"
        onClick={() => input.current?.click()}
        className={cn(
          "flex size-12 shrink-0 items-center justify-center overflow-hidden rounded-md border-2 border-dashed",
          value ? "border-emerald-300 bg-emerald-50 text-emerald-700" : "border-border bg-slate-50 text-slate-400 hover:border-slate-400",
        )}
        aria-label={kind === "image" ? "Choose cover image" : "Choose PDF file"}
      >
        {preview ? <img src={preview} alt="" className="size-full object-cover" /> : <Icon className="size-6" aria-hidden />}
      </button>
      <div className="min-w-0 flex-1">
        <p className="text-sm font-medium text-navy-950">
          {kind === "image" ? "Cover image" : "PDF file"}
          {kind === "image" ? <span className="font-normal text-slate-400"> (optional)</span> : null}
        </p>
        <p className="truncate text-xs text-slate-500">
          {value
            ? `${value.name} · ${(value.size / 1024 / 1024).toFixed(value.size < 1024 * 1024 ? 2 : 1)} MB`
            : kind === "image" ? "JPG, PNG or WebP · max 2 MB" : "Buyers download this · max 50 MB"}
        </p>
        <div className="mt-1 flex gap-3 text-xs font-medium">
          <button type="button" className="text-primary hover:underline" onClick={() => input.current?.click()}>{value ? "Change" : "Select file"}</button>
          {value ? <button type="button" className="inline-flex items-center gap-1 text-red-700 hover:underline" onClick={() => onChange(null)}><Trash2 className="size-3" aria-hidden />Remove</button> : null}
        </div>
      </div>
      <input
        ref={input}
        type="file"
        className="sr-only"
        tabIndex={-1}
        accept={kind === "image" ? "image/jpeg,image/png,image/webp" : "application/pdf,.pdf"}
        onChange={(e) => {
          const file = e.target.files?.[0] ?? null;
          e.target.value = "";
          if (!file) return;
          const problem = kind === "image" ? imageProblem(file) : pdfProblem(file);
          if (problem) return void toast.error(problem);
          onChange(file);
        }}
      />
    </div>
  );
}

export function MaterialEditor() {
  const { can, user } = useSession();
  const owner = isSuperAdmin(user);
  const taxonomy = useTaxonomy();
  const { exec } = useAction();
  const formRef = React.useRef<HTMLFormElement>(null);
  const [cover, setCover] = React.useState<File | null>(null);
  const [pdf, setPdf] = React.useState<File | null>(null);
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [busy, setBusy] = React.useState<"draft" | "publish" | null>(null);
  const [showAi, setShowAi] = React.useState(false);
  const [summaryLen, setSummaryLen] = React.useState(0);

  const t = taxonomy.data;

  function validate(v: FormValues, publish: boolean): Record<string, string> {
    const e: Record<string, string> = {};
    const title = String(v.title ?? "").trim();
    if (title.length < 3) e.title = "Add a title of at least 3 characters.";
    const price = String(v.price ?? "").trim();
    if (!price) e.price = "Enter a price.";
    else if (!/^\d+(\.\d{1,2})?$/.test(price)) e.price = "Use naira, e.g. 3500 or 3500.50.";
    else if (publish && Number(price) < 50) e.price = "Price must be at least ₦50 to publish.";
    if (publish && !pdf) e.pdf = "Attach the PDF buyers will download.";
    return e;
  }

  async function save(publish: boolean) {
    const form = formRef.current;
    if (!form) return;
    const v: FormValues = {};
    new FormData(form).forEach((val, k) => { if (typeof val === "string") v[k] = val; });
    const found = validate(v, publish);
    setErrors(found);
    if (Object.keys(found).length) {
      const first = Object.keys(found)[0] ?? "";
      (form.elements.namedItem(first) as HTMLElement | null)?.focus?.();
      return;
    }
    setBusy(publish ? "publish" : "draft");
    try {
      const r = await exec("create", () => api.createProduct(productInput(v)));
      if (!r) return;
      if (cover) {
        try {
          await api.uploadProductImage(r.id, cover);
        } catch (e) {
          toast.error(e instanceof ApiError ? `Saved, but the cover image failed: ${e.message}` : "Saved, but the cover image failed to upload.");
        }
      }
      let uploaded = false;
      if (pdf) {
        try {
          await api.uploadProductFile(r.id, pdf);
          uploaded = true;
        } catch (e) {
          toast.error(e instanceof ApiError ? `Saved, but the PDF failed: ${e.message}` : "Saved, but the PDF failed to upload.");
        }
      }
      toast.success(publish && uploaded ? "Material created. Publishing as soon as the scan passes…" : "Draft saved.");
      window.location.assign(`/admin/products/${r.id}${publish && uploaded ? "?autopublish=1" : ""}`);
    } finally {
      setBusy(null);
    }
  }

  if (!can("products.create")) {
    return <p className="text-sm text-slate-600">You do not have permission to create materials.</p>;
  }

  const err = (k: string) => (errors[k] ? { "aria-invalid": true as const, "aria-describedby": `${k}-error` } : {});

  return (
    <form
      ref={formRef}
      noValidate
      onSubmit={(e) => { e.preventDefault(); void save(owner && !!pdf); }}
      className="flex flex-col gap-3 lg:h-[calc(100dvh-8rem)]"
    >
      {/* Editor bar */}
      <div className="flex flex-wrap items-center gap-3">
        <Button asChild variant="ghost" size="sm"><Link href="/admin/products"><ArrowLeft /> Materials</Link></Button>
        <div>
          <h1 className="text-lg font-semibold leading-tight text-navy-950">Add new material</h1>
          <p className="text-xs text-slate-500">{owner ? "Publish makes it live as soon as the PDF passes the security scan." : "Saved as a draft for a publisher to review."}</p>
        </div>
        <div className="flex w-full flex-wrap items-center gap-2 sm:ml-auto sm:w-auto">
          <Button type="button" variant="outline" size="sm" onClick={() => setShowAi((s) => !s)} aria-expanded={showAi}>
            <Sparkles /> Fill with AI
          </Button>
          <Button type="button" variant="outline" onClick={() => void save(false)} loading={busy === "draft"} disabled={!!busy}>
            <Save /> Save draft
          </Button>
          {owner ? (
            <Button type="button" onClick={() => void save(true)} loading={busy === "publish"} disabled={!!busy}>
              <Send /> Publish
            </Button>
          ) : null}
        </div>
      </div>

      <div className="grid min-h-0 flex-1 gap-4 lg:grid-cols-[minmax(0,1fr)_20rem]">
        {/* Content column */}
        <div className="flex min-h-0 flex-col gap-3 rounded-lg border border-border bg-white p-4 lg:p-5">
          {showAi ? (
            <div className="relative">
              <AiFillBar />
              <button type="button" onClick={() => setShowAi(false)} className="absolute right-2 top-2 rounded p-1 text-slate-500 hover:bg-sun-100" aria-label="Close AI assistant">
                <X className="size-4" />
              </button>
            </div>
          ) : null}
          <div>
            <label htmlFor="title" className="sr-only">Title</label>
            <input
              id="title"
              name="title"
              maxLength={200}
              autoFocus
              placeholder="Add title"
              className="w-full border-0 border-b border-transparent bg-transparent px-0 pb-1 text-2xl font-semibold text-navy-950 placeholder:text-slate-300 focus:border-border focus:outline-none sm:text-3xl"
              {...err("title")}
            />
            <ErrorText id="title-error">{errors.title}</ErrorText>
          </div>
          <div>
            <div className="flex items-baseline justify-between">
              <Label htmlFor="summary" optional>Summary</Label>
              <span className="text-[11px] tabular-nums text-slate-400">{summaryLen}/500</span>
            </div>
            <textarea
              id="summary"
              name="summary"
              rows={2}
              maxLength={500}
              onInput={(e) => setSummaryLen(e.currentTarget.value.length)}
              placeholder="One or two sentences shown on the material card and in search results."
              className={cn(control, "h-auto resize-none py-2")}
            />
          </div>
          <div className="flex min-h-0 flex-1 flex-col">
            <Label htmlFor="description" optional>Description</Label>
            <textarea
              id="description"
              name="description"
              maxLength={50000}
              placeholder={"Describe what is inside, who it is for and how it helps.\n\nSeparate paragraphs with a blank line. Start list lines with “• ”."}
              className={cn(control, "h-auto min-h-48 flex-1 resize-none py-2 leading-relaxed lg:min-h-0")}
            />
            <p className="mt-1 text-[11px] text-slate-500">Plain text. Paragraphs and “• ” lists are formatted automatically on the product page.</p>
          </div>
        </div>

        {/* Settings sidebar */}
        <aside className="flex min-h-0 flex-col gap-3 lg:overflow-y-auto" aria-label="Material settings">
          <Panel title="Publish">
            <div className="grid grid-cols-2 gap-2">
              <div>
                <Label htmlFor="price">Price (₦)</Label>
                <input id="price" name="price" inputMode="decimal" placeholder="3500" className={control} {...err("price")} />
              </div>
              <div>
                <Label htmlFor="download_limit">Downloads</Label>
                <input id="download_limit" name="download_limit" type="number" min={1} max={100} defaultValue={5} className={control} />
              </div>
            </div>
            <ErrorText id="price-error">{errors.price}</ErrorText>
          </Panel>

          <Panel title="Classification">
            <div>
              <Label htmlFor="category_id" optional>Category</Label>
              <select id="category_id" name="category_id" defaultValue="" className={control}>
                <option value="">None</option>
                {t?.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
              </select>
            </div>
            <div className="grid grid-cols-2 gap-2">
              <div>
                <Label htmlFor="institution_id" optional>School</Label>
                <select id="institution_id" name="institution_id" defaultValue="" className={control}>
                  <option value="">None</option>
                  {t?.institutions.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
              <div>
                <Label htmlFor="employer_id" optional>Employer</Label>
                <select id="employer_id" name="employer_id" defaultValue="" className={control}>
                  <option value="">None</option>
                  {t?.employers.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                </select>
              </div>
              <div>
                <Label htmlFor="exam_type" optional>Exam type</Label>
                <input id="exam_type" name="exam_type" maxLength={40} placeholder="e.g. Entrance" className={control} />
              </div>
              <div>
                <Label htmlFor="exam_year" optional>Year</Label>
                <input id="exam_year" name="exam_year" type="number" min={1990} max={2100} placeholder="2027" className={control} />
              </div>
            </div>
          </Panel>

          <Panel title="Media">
            <CompactFile kind="image" value={cover} onChange={setCover} />
            <div className="border-t border-border" />
            <CompactFile kind="pdf" value={pdf} onChange={(f) => { setPdf(f); setErrors(({ pdf: _drop, ...rest }) => rest); }} />
            <ErrorText id="pdf-error">{errors.pdf}</ErrorText>
          </Panel>
        </aside>
      </div>
    </form>
  );
}
