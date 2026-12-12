"use client";

import {
  Archive, ArrowDown, ArrowLeft, ArrowUp, Bold, CheckCircle2, Circle, ExternalLink, FileText, Heading2, Heading3,
  ImagePlus, Italic, Link2, List, ListOrdered, Loader2, Plus, Quote, Redo2, RemoveFormatting, RotateCcw, Save, Send,
  Sparkles, Trash2, Underline, Undo2, Wand2, X,
  BadgeCheck, Banknote, Building2, CircleHelp, FileStack, FolderTree, Gauge, Image as ImageIcon, LayoutDashboard,
  ListChecks, Search, Settings2, ShieldAlert, SlidersHorizontal, Type, type LucideIcon,
} from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import { ApiError } from "@/lib/api/client";
import type { AdminProduct, FaqItem, KeyStat, ProductInput, ProductType } from "@/lib/api/types";
import { cn, formatNaira } from "@/lib/utils";
import * as api from "../api";
import { AiFillBar } from "../components/ai-fill";
import { DeleteButton, StatusPill, imageProblem, nairaToKobo, pdfProblem, useAction, useLoad } from "../components/kit";
import {
  AiSuggestions, CoverImage, FilesPanel, PreviewsPanel, PublishChecklist, QuickPublish, RightsPanel, isSuperAdmin,
  useTaxonomy,
} from "./catalogue";

/*
 * "Edit Study Pack": one editor for creating and editing a material, organised in tabs the way a modern CMS
 * product editor is: Overview (readiness and publishing), Details (all the copy, structured content, organisation
 * and SEO), Cover, Materials (the PDF and free previews), Pricing and Settings. Every field is validated again on
 * the server; descriptions are sanitised there before they reach the public page.
 */

export const PRODUCT_TYPES: { value: ProductType; label: string }[] = [
  { value: "study_pack", label: "Study pack" },
  { value: "past_questions", label: "Past questions & answers" },
  { value: "practice_test", label: "Practice test" },
  { value: "study_guide", label: "Study guide" },
  { value: "bundle", label: "Bundle" },
];

const JOB_LEVELS = ["Entry level", "Graduate trainee", "Experienced hire", "Management", "School leaver", "Undergraduate"];

interface Draft {
  title: string;
  slug: string;
  summary: string;
  description: string; // HTML
  product_type: ProductType;
  highlights: string[];
  intro: string;
  stats: KeyStat[];
  question_types: string[];
  faqs: FaqItem[];
  organisation: string; // "" | "employer:<id>" | "institution:<id>"
  category_id: string;
  also_category_ids: string[];
  exam_type: string;
  exam_year: string;
  job_level: string;
  requirements: string;
  tags: string[];
  seo_title: string;
  meta_description: string;
  focus_keyword: string;
  canonical_url: string;
  noindex: boolean;
  price: string;
  download_limit: string;
}

const EMPTY: Draft = {
  title: "", slug: "", summary: "", description: "", product_type: "study_pack", highlights: [], intro: "", stats: [],
  question_types: [], faqs: [], organisation: "", category_id: "", also_category_ids: [], exam_type: "", exam_year: "",
  job_level: "", requirements: "", tags: [], seo_title: "", meta_description: "", focus_keyword: "", canonical_url: "",
  noindex: false, price: "", download_limit: "5",
};

function fromProduct(p: AdminProduct): Draft {
  return {
    title: p.title, slug: p.slug, summary: p.summary ?? "", description: p.description ?? "",
    product_type: p.product_type ?? "study_pack", highlights: p.highlights ?? [], intro: p.exam_overview?.intro ?? "",
    stats: p.exam_overview?.stats ?? [], question_types: p.exam_overview?.question_types ?? [], faqs: p.faqs ?? [],
    organisation: p.employer ? `employer:${p.employer.id}` : p.institution ? `institution:${p.institution.id}` : "",
    category_id: p.category?.id ?? "", also_category_ids: (p.also_categories ?? []).map((c) => c.id),
    exam_type: p.exam_type ?? "", exam_year: p.exam_year ? String(p.exam_year) : "", job_level: p.job_level ?? "",
    requirements: p.requirements ?? "", tags: p.tags ?? [], seo_title: p.seo_title ?? "",
    meta_description: p.meta_description ?? "", focus_keyword: p.focus_keyword ?? "", canonical_url: p.canonical_url ?? "",
    noindex: !!p.noindex, price: (p.price_kobo / 100).toFixed(2).replace(/\.00$/, ""),
    download_limit: p.download_limit ? String(p.download_limit) : "",
  };
}

const textOf = (html: string) => html.replace(/<[^>]+>/g, " ").replace(/&nbsp;/g, " ").replace(/\s+/g, " ").trim();
const clean = (xs: string[]) => xs.map((x) => x.trim()).filter(Boolean);

function toInput(d: Draft): ProductInput {
  const [kind, id] = d.organisation.split(":");
  const description = textOf(d.description) ? d.description : null;
  return {
    title: d.title.trim(), slug: d.slug.trim() || null, summary: d.summary.trim() || null, description,
    product_type: d.product_type, highlights: clean(d.highlights),
    exam_overview: {
      intro: d.intro.trim() || null,
      stats: d.stats.filter((s) => s.label.trim() && s.value.trim()),
      question_types: clean(d.question_types),
    },
    faqs: d.faqs.filter((f) => f.question.trim() && f.answer.trim()),
    employer_id: kind === "employer" ? id ?? null : null, institution_id: kind === "institution" ? id ?? null : null,
    category_id: d.category_id || null, also_category_ids: d.also_category_ids.filter((c) => c !== d.category_id),
    exam_type: d.exam_type.trim() || null, exam_year: d.exam_year ? Number(d.exam_year) : null,
    job_level: d.job_level.trim() || null, requirements: d.requirements.trim() || null, tags: clean(d.tags),
    seo_title: d.seo_title.trim() || null, meta_description: d.meta_description.trim() || null,
    focus_keyword: d.focus_keyword.trim() || null, canonical_url: d.canonical_url.trim() || null, noindex: d.noindex,
    price_kobo: nairaToKobo(d.price), download_limit: d.download_limit ? Number(d.download_limit) : null,
  };
}

export const slugify = (s: string) =>
  s.toLowerCase().normalize("NFKD").replace(/[̀-ͯ]/g, "").replace(/&/g, " and ")
    .replace(/[^a-z0-9]+/g, "-").replace(/^-+|-+$/g, "").slice(0, 120);

/** Plain text from the AI (paragraphs, "•" lines) → simple HTML for the rich editor. */
function textToHtml(text: string): string {
  const esc = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;");
  return text.split(/\n\s*\n/).map((block) => {
    const lines = block.split("\n").map((l) => l.trim()).filter(Boolean);
    if (lines.length && lines.every((l) => /^[•\-*]\s+/.test(l))) {
      return `<ul>${lines.map((l) => `<li>${esc(l.replace(/^[•\-*]\s+/, ""))}</li>`).join("")}</ul>`;
    }
    return lines.length ? `<p>${lines.map(esc).join("<br>")}</p>` : "";
  }).join("");
}

function cut(s: string, n: number) {
  if (s.length <= n) return s;
  const t = s.slice(0, n - 1);
  return `${t.slice(0, Math.max(t.lastIndexOf(" "), n - 20)).replace(/[\s,.;:-]+$/, "")}…`;
}

/** Deterministic SEO draft: no AI call, no cost, and the admin can edit every field afterwards. */
function autoSeo(d: Draft, orgName: string | undefined): Partial<Draft> {
  const brand = " | PrepZentra";
  const base = d.title.trim();
  const seo_title = base.length + brand.length <= 60 ? base + brand : cut(base, 60);
  const source = d.summary.trim() || textOf(d.description) ||
    `Prepare for ${base} with real-format questions, worked answers and a free preview before you pay.`;
  const keyword = (d.exam_type.trim() && orgName ? `${orgName} ${d.exam_type}` : d.tags[0] || orgName || base)
    .toLowerCase().replace(/\s+/g, " ").trim();
  return { seo_title, meta_description: cut(source, 155), focus_keyword: cut(keyword, 80) };
}

// ------------------------------------------------------------------------------------------------ small controls
const control =
  "h-9 w-full rounded-md border border-input bg-white px-2.5 text-sm text-navy-950 placeholder:text-slate-400 " +
  "focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";

function Section({ title, description, children, actions, className, icon: Icon }: {
  title: string; description?: string; children: React.ReactNode; actions?: React.ReactNode; className?: string;
  icon?: LucideIcon;
}) {
  return (
    <section className={cn("overflow-hidden rounded-xl border border-border bg-white shadow-sm", className)} aria-label={title}>
      <header className="flex flex-wrap items-center gap-3 border-b border-border bg-slate-50/70 px-5 py-3">
        {Icon ? (
          <span className="flex size-8 shrink-0 items-center justify-center rounded-lg bg-white text-primary ring-1 ring-border" aria-hidden>
            <Icon className="size-4" />
          </span>
        ) : null}
        <div className="min-w-0 flex-1">
          <h2 className="text-sm font-semibold text-navy-950">{title}</h2>
          {description ? <p className="text-xs text-slate-500">{description}</p> : null}
        </div>
        {actions ? <div className="flex shrink-0 basis-full justify-end sm:basis-auto [&:has(.w-full)]:basis-full">{actions}</div> : null}
      </header>
      <div className="space-y-4 p-5">{children}</div>
    </section>
  );
}

function Field({ id, label, hint, optional, error, count, children }: {
  id: string; label: string; hint?: string; optional?: boolean; error?: string; count?: [number, number];
  children: React.ReactNode;
}) {
  return (
    <div>
      <div className="mb-1 flex items-baseline justify-between gap-2">
        <label htmlFor={id} className="text-xs font-medium text-slate-700">
          {label}{optional ? <span className="font-normal text-slate-400"> (optional)</span> : null}
        </label>
        {count ? (
          <span className={cn("text-[11px] tabular-nums", count[0] > count[1] ? "text-red-700" : "text-slate-400")}>
            {count[0]}/{count[1]}
          </span>
        ) : null}
      </div>
      {children}
      {error ? <p id={`${id}-error`} className="mt-1 text-xs text-red-700">{error}</p>
        : hint ? <p className="mt-1 text-[11px] text-slate-500">{hint}</p> : null}
    </div>
  );
}

/** A list of short lines (highlights, question types) with add, remove and reorder. */
function LineList({ id, values, onChange, placeholder, max, addLabel }: {
  id: string; values: string[]; onChange: (v: string[]) => void; placeholder: string; max: number; addLabel: string;
}) {
  const set = (i: number, v: string) => onChange(values.map((x, j) => (j === i ? v : x)));
  const move = (i: number, by: number) => {
    const next = [...values];
    const [item] = next.splice(i, 1);
    next.splice(i + by, 0, item ?? "");
    onChange(next);
  };
  return (
    <div className="space-y-2">
      {values.map((v, i) => (
        <div key={i} className="flex items-center gap-1.5">
          <span className="w-5 shrink-0 text-right text-xs tabular-nums text-slate-400">{i + 1}.</span>
          <input id={i === 0 ? id : undefined} aria-label={`${placeholder} ${i + 1}`} value={v} maxLength={120}
            onChange={(e) => set(i, e.target.value)} placeholder={placeholder} className={control} />
          <IconBtn label="Move up" disabled={i === 0} onClick={() => move(i, -1)}><ArrowUp /></IconBtn>
          <IconBtn label="Move down" disabled={i === values.length - 1} onClick={() => move(i, 1)}><ArrowDown /></IconBtn>
          <IconBtn label="Remove" onClick={() => onChange(values.filter((_, j) => j !== i))}><Trash2 /></IconBtn>
        </div>
      ))}
      <Button type="button" variant="outline" size="sm" disabled={values.length >= max}
        onClick={() => onChange([...values, ""])}><Plus /> {addLabel}</Button>
      {values.length >= max ? <p className="text-[11px] text-slate-500">Up to {max}.</p> : null}
    </div>
  );
}

function IconBtn({ label, onClick, disabled, children }: { label: string; onClick: () => void; disabled?: boolean; children: React.ReactNode }) {
  return (
    <button type="button" aria-label={label} title={label} disabled={disabled} onClick={onClick}
      className="inline-flex size-8 shrink-0 items-center justify-center rounded-md text-slate-500 hover:bg-slate-100 hover:text-navy-950 disabled:opacity-30 [&_svg]:size-4">
      {children}
    </button>
  );
}

/** Chip input: type and press Enter or comma to add. */
function ChipInput({ id, values, onChange, placeholder, max }: {
  id: string; values: string[]; onChange: (v: string[]) => void; placeholder: string; max: number;
}) {
  const [text, setText] = React.useState("");
  const add = (raw: string) => {
    const v = raw.trim().replace(/,$/, "");
    if (!v || values.length >= max || values.some((x) => x.toLowerCase() === v.toLowerCase())) return setText("");
    onChange([...values, v.slice(0, 40)]);
    setText("");
  };
  return (
    <div className="flex min-h-9 flex-wrap items-center gap-1.5 rounded-md border border-input bg-white px-2 py-1 focus-within:ring-2 focus-within:ring-ring">
      {values.map((v) => (
        <span key={v} className="inline-flex items-center gap-1 rounded-full bg-slate-100 py-0.5 pl-2.5 pr-1 text-xs font-medium text-navy-950">
          {v}
          <button type="button" aria-label={`Remove ${v}`} onClick={() => onChange(values.filter((x) => x !== v))}
            className="rounded-full p-0.5 text-slate-500 hover:bg-slate-200"><X className="size-3" /></button>
        </span>
      ))}
      <input id={id} value={text} placeholder={values.length ? "" : placeholder} disabled={values.length >= max}
        onChange={(e) => (e.target.value.endsWith(",") ? add(e.target.value) : setText(e.target.value))}
        onKeyDown={(e) => {
          if (e.key === "Enter") { e.preventDefault(); add(text); }
          if (e.key === "Backspace" && !text && values.length) onChange(values.slice(0, -1));
        }}
        onBlur={() => add(text)}
        className="min-w-24 flex-1 border-0 bg-transparent py-1 text-sm outline-none placeholder:text-slate-400" />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ rich text
const TOOLS: { cmd: string; arg?: string; label: string; icon: React.ComponentType<{ className?: string }> }[] = [
  { cmd: "formatBlock", arg: "h2", label: "Heading", icon: Heading2 },
  { cmd: "formatBlock", arg: "h3", label: "Subheading", icon: Heading3 },
  { cmd: "bold", label: "Bold", icon: Bold },
  { cmd: "italic", label: "Italic", icon: Italic },
  { cmd: "underline", label: "Underline", icon: Underline },
  { cmd: "insertUnorderedList", label: "Bulleted list", icon: List },
  { cmd: "insertOrderedList", label: "Numbered list", icon: ListOrdered },
  { cmd: "formatBlock", arg: "blockquote", label: "Quote", icon: Quote },
];

function RichText({ id, value, onChange, onCopywriter, copywriterOpen }: {
  id: string; value: string; onChange: (html: string) => void; onCopywriter: () => void; copywriterOpen: boolean;
}) {
  const ref = React.useRef<HTMLDivElement>(null);
  const last = React.useRef<string | null>(null);
  // Write the HTML only when it changed from outside (loading, AI); typing never resets the caret.
  React.useEffect(() => {
    if (ref.current && value !== last.current) {
      ref.current.innerHTML = value;
      last.current = value;
    }
  }, [value]);
  const emit = () => {
    const html = ref.current?.innerHTML ?? "";
    last.current = html;
    onChange(html);
  };
  const run = (cmd: string, arg?: string) => {
    ref.current?.focus();
    document.execCommand(cmd, false, arg);
    emit();
  };
  const link = () => {
    const url = window.prompt("Link address (https://…)");
    if (!url) return;
    if (!/^https:\/\/\S+$/.test(url)) return void toast.error("Use a full https:// address.");
    run("createLink", url);
  };
  const words = textOf(value).split(" ").filter(Boolean).length;
  return (
    <div className="overflow-hidden rounded-md border border-input focus-within:ring-2 focus-within:ring-ring">
      <div role="toolbar" aria-label="Formatting" className="flex flex-wrap items-center gap-0.5 border-b border-border bg-slate-50 px-1.5 py-1">
        {TOOLS.map((t) => (
          <button key={t.label} type="button" title={t.label} aria-label={t.label}
            onMouseDown={(e) => e.preventDefault()} onClick={() => run(t.cmd, t.arg)}
            className="inline-flex size-8 items-center justify-center rounded text-slate-600 hover:bg-white hover:text-navy-950">
            <t.icon className="size-4" />
          </button>
        ))}
        <button type="button" title="Link" aria-label="Link" onMouseDown={(e) => e.preventDefault()} onClick={link}
          className="inline-flex size-8 items-center justify-center rounded text-slate-600 hover:bg-white hover:text-navy-950"><Link2 className="size-4" /></button>
        <button type="button" title="Clear formatting" aria-label="Clear formatting" onMouseDown={(e) => e.preventDefault()}
          onClick={() => { run("removeFormat"); run("formatBlock", "p"); }}
          className="inline-flex size-8 items-center justify-center rounded text-slate-600 hover:bg-white hover:text-navy-950"><RemoveFormatting className="size-4" /></button>
        <span className="mx-1 h-5 w-px bg-border" aria-hidden />
        <button type="button" title="Undo" aria-label="Undo" onMouseDown={(e) => e.preventDefault()} onClick={() => run("undo")}
          className="inline-flex size-8 items-center justify-center rounded text-slate-600 hover:bg-white hover:text-navy-950"><Undo2 className="size-4" /></button>
        <button type="button" title="Redo" aria-label="Redo" onMouseDown={(e) => e.preventDefault()} onClick={() => run("redo")}
          className="inline-flex size-8 items-center justify-center rounded text-slate-600 hover:bg-white hover:text-navy-950"><Redo2 className="size-4" /></button>
        <Button type="button" size="sm" variant={copywriterOpen ? "primary" : "outline"} className="ml-auto h-8"
          onClick={onCopywriter} aria-expanded={copywriterOpen}><Sparkles /> AI Copywriter</Button>
      </div>
      <div
        id={id}
        ref={ref}
        role="textbox"
        aria-multiline="true"
        aria-label="Description"
        contentEditable
        suppressContentEditableWarning
        onInput={emit}
        onBlur={emit}
        onPaste={(e) => {
          // Paste as plain text so foreign styles and scripts never enter the editor.
          e.preventDefault();
          document.execCommand("insertText", false, e.clipboardData.getData("text/plain"));
        }}
        data-placeholder="Describe what is inside, who it is for and how it helps candidates pass."
        className="rich-editor prose-sm max-h-[28rem] min-h-56 overflow-y-auto bg-white px-3 py-2 text-sm leading-relaxed text-navy-950 outline-none [&_blockquote]:border-l-4 [&_blockquote]:border-slate-200 [&_blockquote]:pl-3 [&_blockquote]:text-slate-600 [&_h2]:mt-3 [&_h2]:text-lg [&_h2]:font-semibold [&_h3]:mt-2 [&_h3]:font-semibold [&_li]:my-0.5 [&_ol]:list-decimal [&_ol]:pl-5 [&_p]:my-2 [&_ul]:list-disc [&_ul]:pl-5 [&_a]:text-primary [&_a]:underline empty:before:text-slate-400 empty:before:content-[attr(data-placeholder)]"
      />
      <p className="border-t border-border bg-slate-50 px-3 py-1 text-right text-[11px] tabular-nums text-slate-500">{words} words</p>
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ readiness
interface Check { done: boolean; label: string; tab: string; required?: boolean }

function readiness(d: Draft, opts: { hasCover: boolean; hasFile: boolean }): Check[] {
  return [
    { done: d.title.trim().length >= 3, label: "Title", tab: "details", required: true },
    { done: !!d.summary.trim(), label: "Short description", tab: "details" },
    { done: textOf(d.description).split(" ").length >= 60, label: "Description of at least 60 words", tab: "details" },
    { done: clean(d.highlights).length >= 3, label: "Three or more highlights", tab: "details" },
    { done: !!d.intro.trim(), label: "Exam overview", tab: "details" },
    { done: d.faqs.filter((f) => f.question.trim() && f.answer.trim()).length >= 2, label: "Two or more FAQs", tab: "details" },
    { done: !!d.category_id, label: "Category", tab: "details" },
    { done: !!d.seo_title.trim() && !!d.meta_description.trim(), label: "SEO title and meta description", tab: "details" },
    { done: opts.hasCover, label: "Cover image", tab: "cover" },
    { done: opts.hasFile, label: "PDF uploaded (needed before buyers can purchase)", tab: "materials" },
    { done: /^\d+(\.\d{1,2})?$/.test(d.price.trim()) && Number(d.price) >= 50, label: "Price of at least ₦50", tab: "pricing", required: true },
  ];
}

function Readiness({ checks, onGo }: { checks: Check[]; onGo: (tab: string) => void }) {
  const done = checks.filter((c) => c.done).length;
  const pct = Math.round((done / checks.length) * 100);
  return (
    <Section icon={Gauge} title="Content readiness" description="A complete page sells better and ranks higher in search."
      actions={<span className={cn("rounded-full px-2.5 py-0.5 text-xs font-semibold", pct === 100 ? "bg-emerald-100 text-emerald-800" : pct >= 60 ? "bg-blue-100 text-blue-800" : "bg-amber-100 text-amber-900")}>{pct}% complete</span>}>
      <div className="h-2 overflow-hidden rounded-full bg-slate-100" role="progressbar" aria-valuenow={pct} aria-valuemin={0} aria-valuemax={100} aria-label="Content readiness">
        <div className={cn("h-full rounded-full transition-all", pct === 100 ? "bg-emerald-500" : "bg-primary")} style={{ width: `${pct}%` }} />
      </div>
      <ul className="grid gap-1 sm:grid-cols-2">
        {checks.map((c) => (
          <li key={c.label}>
            <button type="button" onClick={() => onGo(c.tab)} className="flex w-full items-center gap-2 rounded-md px-1.5 py-1 text-left text-sm hover:bg-slate-50">
              {c.done ? <CheckCircle2 className="size-4 shrink-0 text-emerald-600" aria-hidden /> : <Circle className="size-4 shrink-0 text-slate-300" aria-hidden />}
              <span className={c.done ? "text-slate-600" : "font-medium text-navy-950"}>{c.label}</span>
              {!c.done && c.required ? <span className="ml-auto text-[11px] font-medium text-amber-800">Needed to publish</span> : null}
              <span className="sr-only">{c.done ? "done" : "to do"}</span>
            </button>
          </li>
        ))}
      </ul>
    </Section>
  );
}

// ------------------------------------------------------------------------------------------------ pending files (new)
function PendingFile({ kind, value, onChange }: { kind: "image" | "pdf"; value: File | null; onChange: (f: File | null) => void }) {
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
    <div className={cn("flex flex-col items-center gap-3 rounded-lg border-2 border-dashed p-6 text-center", value ? "border-emerald-300 bg-emerald-50/50" : "border-border bg-slate-50")}>
      {kind === "image" ? (
        <div className="relative flex aspect-[5/7] w-40 items-center justify-center overflow-hidden rounded-l-[3px] rounded-r-md border border-border bg-white shadow-md">
          {preview ? <>
            <img src={preview} alt="" className="absolute inset-0 size-full scale-110 object-cover opacity-80 blur-xl" />
            <img src={preview} alt="Cover preview" className="relative size-full object-contain" />
          </> : <Icon className="size-10 text-slate-300" aria-hidden />}
        </div>
      ) : <Icon className={cn("size-10", value ? "text-emerald-600" : "text-slate-300")} aria-hidden />}
      <div>
        <p className="text-sm font-medium text-navy-950">{value ? value.name : kind === "image" ? "No cover image yet" : "No PDF yet"}</p>
        <p className="text-xs text-slate-500">
          {value ? `${(value.size / 1024 / 1024).toFixed(2)} MB · uploaded when you save`
            : kind === "image" ? "Flat front cover only · portrait 5:7, 1000×1400 px (min 750×1050) · keep text 60 px from the edges · JPG, PNG or WebP · max 2 MB"
              : "The file buyers download · PDF · max 50 MB · virus-scanned on upload"}
        </p>
      </div>
      <div className="flex gap-2">
        <Button type="button" size="sm" variant="outline" onClick={() => input.current?.click()}>{value ? "Change" : kind === "image" ? "Choose image" : "Choose PDF"}</Button>
        {value ? <Button type="button" size="sm" variant="ghost" onClick={() => onChange(null)}><Trash2 /> Remove</Button> : null}
      </div>
      <input ref={input} type="file" className="sr-only" tabIndex={-1}
        accept={kind === "image" ? "image/jpeg,image/png,image/webp" : "application/pdf,.pdf"}
        onChange={(e) => {
          const file = e.target.files?.[0] ?? null;
          e.target.value = "";
          if (!file) return;
          const problem = kind === "image" ? imageProblem(file) : pdfProblem(file);
          if (problem) return void toast.error(problem);
          onChange(file);
        }} />
    </div>
  );
}

// ------------------------------------------------------------------------------------------------ editor
export function StudyPackEditor({ id }: { id?: string }) {
  const isNew = !id;
  const { can, user } = useSession();
  const owner = isSuperAdmin(user);
  const router = useRouter();
  const params = useSearchParams();
  const product = useLoad(() => (id ? api.getAdminProduct(id) : Promise.resolve(null)), [id]);
  const taxonomy = useTaxonomy();
  const { exec, busy } = useAction();
  const p = product.data;

  const [d, setD] = React.useState<Draft>(EMPTY);
  const [dirty, setDirty] = React.useState(false);
  const [loadedAt, setLoadedAt] = React.useState<string | null>(null);
  const [tab, setTab] = React.useState(params.get("tab") ?? (isNew ? "details" : "overview"));
  const [errors, setErrors] = React.useState<Record<string, string>>({});
  const [copywriter, setCopywriter] = React.useState(false);
  const [slugTouched, setSlugTouched] = React.useState(!isNew);
  const [cover, setCover] = React.useState<File | null>(null);
  const [pdf, setPdf] = React.useState<File | null>(null);
  const [ai, setAi] = React.useState<Record<string, unknown> | null>(null);
  const [saving, setSaving] = React.useState<"save" | "publish" | null>(null);

  // Load the product into the form once per server version (a reload after save refreshes it).
  React.useEffect(() => {
    if (p && p.updated_at !== loadedAt) {
      setD(fromProduct(p));
      setLoadedAt(p.updated_at);
      setDirty(false);
    }
  }, [p, loadedAt]);

  // Warn before leaving with unsaved edits.
  React.useEffect(() => {
    if (!dirty) return;
    const h = (e: BeforeUnloadEvent) => e.preventDefault();
    window.addEventListener("beforeunload", h);
    return () => window.removeEventListener("beforeunload", h);
  }, [dirty]);

  const set = React.useCallback(<K extends keyof Draft>(k: K, v: Draft[K]) => {
    setD((cur) => {
      const next = { ...cur, [k]: v };
      if (k === "title" && !slugTouched) next.slug = slugify(String(v));
      return next;
    });
    setDirty(true);
    setErrors(({ [k as string]: _drop, ...rest }) => rest);
  }, [slugTouched]);

  const t = taxonomy.data;
  const orgName = React.useMemo(() => {
    const [kind, oid] = d.organisation.split(":");
    const list = kind === "employer" ? t?.employers : kind === "institution" ? t?.institutions : undefined;
    return list?.find((o) => o.id === oid)?.name;
  }, [d.organisation, t]);

  const canEdit = isNew ? can("products.create") : can("products.update") && (p?.status !== "PUBLISHED" || can("products.publish"));
  const checks = readiness(d, { hasCover: isNew ? !!cover : !!p?.image_url, hasFile: isNew ? !!pdf : !!p?.current_file_id });

  function validate(publish: boolean): Record<string, string> {
    const e: Record<string, string> = {};
    if (d.title.trim().length < 3) e.title = "Add a title of at least 3 characters.";
    if (d.slug && !/^[a-z0-9]+(?:-[a-z0-9]+)*$/.test(d.slug)) e.slug = "Use lowercase letters, numbers and single hyphens.";
    else if (d.slug && d.slug.length < 3) e.slug = "Use at least 3 characters.";
    if (!d.price.trim()) e.price = "Enter a price.";
    else if (!/^\d+(\.\d{1,2})?$/.test(d.price.trim())) e.price = "Use naira, e.g. 3500 or 3500.50.";
    else if (publish && Number(d.price) < 50) e.price = "Price must be at least ₦50 to publish.";
    if (d.canonical_url && !/^https:\/\/\S+$/.test(d.canonical_url)) e.canonical_url = "Use a full https:// address, or leave it empty.";
    if (d.summary.length > 500) e.summary = "Keep it under 500 characters.";
    if (d.seo_title.length > 70) e.seo_title = "Keep it under 70 characters.";
    if (d.meta_description.length > 170) e.meta_description = "Keep it under 170 characters.";
    if (d.download_limit && (Number(d.download_limit) < 1 || Number(d.download_limit) > 100)) e.download_limit = "Between 1 and 100.";
    return e;
  }

  const ERROR_TAB: Record<string, string> = { price: "pricing", download_limit: "pricing", pdf: "materials" };

  async function save(publish = false) {
    const found = validate(publish);
    setErrors(found);
    const first = Object.keys(found)[0];
    if (first) {
      setTab(ERROR_TAB[first] ?? "details");
      window.setTimeout(() => document.getElementById(`f-${first}`)?.focus(), 50);
      toast.error("Check the highlighted fields.");
      return;
    }
    setSaving(publish ? "publish" : "save");
    try {
      if (isNew) {
        const r = await exec("create", () => api.createProduct(toInput(d)));
        if (!r) return;
        setDirty(false);
        if (cover) {
          try { await api.uploadProductImage(r.id, cover); }
          catch (e) { toast.error(e instanceof ApiError ? `Saved, but the cover image failed: ${e.message}` : "Saved, but the cover image failed to upload."); }
        }
        let uploaded = false;
        if (pdf) {
          try { await api.uploadProductFile(r.id, pdf); uploaded = true; }
          catch (e) { toast.error(e instanceof ApiError ? `Saved, but the PDF failed: ${e.message}` : "Saved, but the PDF failed to upload."); }
        }
        if (publish) {
          // A PDF is not required to go live: buying opens once one passes the scan (switched on automatically).
          const live = await exec("publish", () => api.publishProduct(r.id));
          if (live) {
            toast.success(uploaded ? (live.current_file_id ? "Published with its PDF." : "Published. The PDF goes live for buyers as soon as its scan passes.")
              : "Published. Add the PDF when it is ready; buying opens once it passes the scan.");
          }
        } else {
          toast.success("Draft saved.");
        }
        router.replace(`/admin/products/${r.id}`);
      } else if (p) {
        const r = await exec("save", () => api.updateProduct(p.id, toInput(d)), "Saved.");
        if (r) { setDirty(false); product.reload(); }
      }
    } finally {
      setSaving(null);
    }
  }

  const lifecycle = async (action: "publish" | "archive" | "restore") => {
    if (!p) return;
    if (dirty) return void toast.error("Save your changes first.");
    const fn = { publish: api.publishProduct, archive: api.archiveProduct, restore: api.restoreProduct }[action];
    if (await exec(action, () => fn(p.id), { publish: "Published.", archive: "Archived.", restore: "Restored to draft." }[action])) product.reload();
  };

  // AI Copywriter: map the drafted values into this controlled form.
  const aiCurrent = () => {
    const [kind, oid] = d.organisation.split(":");
    const cur: Record<string, string> = {
      title: d.title, summary: d.summary, description: textOf(d.description), exam_type: d.exam_type,
      exam_year: d.exam_year, category_id: d.category_id, price: d.price,
      [kind === "employer" ? "employer_id" : "institution_id"]: oid ?? "",
    };
    return Object.fromEntries(Object.entries(cur).filter(([, v]) => v && String(v).trim()));
  };
  const aiFill = (fields: Record<string, string | number>) => {
    const changed: string[] = [];
    setD((cur) => {
      const next = { ...cur };
      for (const [k, raw] of Object.entries(fields)) {
        const v = String(raw);
        if (k === "title") { next.title = v; if (!slugTouched) next.slug = slugify(v); }
        else if (k === "summary") next.summary = v;
        else if (k === "description") next.description = textToHtml(v);
        else if (k === "exam_type") next.exam_type = v;
        else if (k === "exam_year") next.exam_year = v;
        else if (k === "category_id") next.category_id = v;
        else if (k === "employer_id") next.organisation = `employer:${v}`;
        else if (k === "institution_id") next.organisation = `institution:${v}`;
        else if (k === "price") next.price = v.replace(/\.00$/, "");
        else continue;
        changed.push(k);
      }
      return next;
    });
    setDirty(true);
    return changed;
  };

  if (!isNew && product.loading && !p) return <p className="flex items-center gap-2 text-sm text-slate-600"><Loader2 className="size-4 animate-spin" /> Loading…</p>;
  if (!isNew && !p) return <Alert tone="danger">Couldn&apos;t load this material.</Alert>;
  if (isNew && !can("products.create")) return <p className="text-sm text-slate-600">You do not have permission to create materials.</p>;

  const fieldProps = (k: string) => ({
    id: `f-${k}`,
    "aria-invalid": errors[k] ? (true as const) : undefined,
    "aria-describedby": errors[k] ? `f-${k}-error` : undefined,
    disabled: !canEdit,
  });

  const tabBadge = (name: string) => checks.some((c) => c.tab === name && !c.done && c.required)
    ? <span className="ml-1.5 size-1.5 rounded-full bg-amber-500" aria-label="needs attention" /> : null;

  return (
    <form noValidate onSubmit={(e) => { e.preventDefault(); void save(false); }} className="space-y-4">
      {/* Header: stays in view so Save and Publish are always one click away */}
      <div className="sticky top-16 z-20 -mx-4 border-b border-border bg-white/95 px-4 py-3 shadow-sm backdrop-blur sm:-mx-6 sm:px-6">
        <div className="flex flex-wrap items-center gap-3">
          <Button asChild variant="ghost" size="sm"><Link href="/admin/products"><ArrowLeft /> Study packs</Link></Button>
          <span className="hidden h-6 w-px bg-border sm:block" aria-hidden />
          <div className="min-w-0 flex-1">
            <div className="flex flex-wrap items-center gap-2">
              <h1 className="text-lg font-semibold text-navy-950">{isNew ? "New Study Pack" : "Edit Study Pack"}</h1>
              {p ? <StatusPill status={p.status} /> : <span className="rounded-full bg-slate-100 px-2 py-0.5 text-[11px] font-medium text-slate-700">Not saved</span>}
              {dirty ? <span className="rounded-full bg-amber-100 px-2 py-0.5 text-[11px] font-medium text-amber-900">Unsaved changes</span> : null}
            </div>
            <p className="truncate text-xs text-slate-500">{d.title || "Untitled"}{d.slug ? ` · /materials/${d.slug}` : ""}</p>
          </div>
          <div className="flex w-full flex-wrap items-center gap-2 sm:w-auto">
            {p?.status === "PUBLISHED" ? (
              <Button asChild variant="outline" size="sm"><a href={`/materials/${p.slug}`} target="_blank" rel="noreferrer"><ExternalLink /> View Live Page</a></Button>
            ) : null}
            {p && can("ai.use") ? (
              <Button type="button" variant="outline" size="sm" loading={busy === "ai"} onClick={async () => setAi((await exec("ai", () => api.classifyProduct(p.id))) ?? null)}><Wand2 /> Suggest tags</Button>
            ) : null}
            {canEdit ? <Button type="submit" variant={isNew && owner ? "outline" : "primary"} loading={saving === "save"} disabled={!!saving}><Save /> {isNew ? "Save draft" : "Save"}</Button> : null}
            {isNew && owner ? <Button type="button" onClick={() => void save(true)} loading={saving === "publish"} disabled={!!saving}><Send /> Publish</Button> : null}
          </div>
        </div>
      </div>

      {/* Product type and key facts */}
      <div className="grid grid-cols-2 gap-3 lg:grid-cols-[minmax(0,1.4fr)_repeat(4,minmax(0,1fr))]">
        <div className="col-span-2 rounded-xl border border-border bg-white p-4 shadow-sm lg:col-span-1">
          <Field id="f-product_type" label="Product type">
            <select {...fieldProps("product_type")} value={d.product_type} onChange={(e) => set("product_type", e.target.value as ProductType)} className={control}>
              {PRODUCT_TYPES.map((o) => <option key={o.value} value={o.value}>{o.label}</option>)}
            </select>
          </Field>
        </div>
        {([
          { label: "Price", icon: Banknote, value: /^\d+(\.\d{1,2})?$/.test(d.price) ? formatNaira(nairaToKobo(d.price), { exact: true }) : "Not set" },
          { label: "Category", icon: FolderTree, value: t?.categories.find((c) => c.id === d.category_id)?.name ?? "Not set" },
          { label: "Pages", icon: FileText, value: p?.page_count ? String(p.page_count) : "After upload" },
        ] as const).map(({ label, icon: Icon, value }) => (
          <div key={label} className="flex items-center gap-3 rounded-xl border border-border bg-white p-3 shadow-sm sm:p-4">
            <span className="flex size-9 shrink-0 items-center justify-center rounded-lg bg-primary/10 text-primary" aria-hidden><Icon className="size-4" /></span>
            <div className="min-w-0">
              <p className="text-xs text-slate-500">{label}</p>
              <p className={cn("truncate text-sm font-semibold", value === "Not set" || value === "After upload" ? "text-slate-400" : "text-navy-950")}>{value}</p>
            </div>
          </div>
        ))}
        {(() => {
          const done = checks.filter((c) => c.done).length;
          const pct = Math.round((done / checks.length) * 100);
          return (
            <button type="button" onClick={() => setTab("overview")} className="rounded-xl border border-border bg-white p-3 text-left shadow-sm transition hover:border-primary/40 sm:p-4">
              <p className="flex items-center justify-between text-xs text-slate-500">Readiness <span className="font-semibold tabular-nums text-navy-950">{done}/{checks.length}</span></p>
              <div className="mt-2 h-1.5 overflow-hidden rounded-full bg-slate-100" aria-hidden>
                <div className={cn("h-full rounded-full", pct === 100 ? "bg-emerald-500" : "bg-primary")} style={{ width: `${pct}%` }} />
              </div>
              <p className="mt-1.5 text-[11px] text-slate-500">{pct}% complete</p>
            </button>
          );
        })()}
      </div>

      {p && ai ? <AiSuggestions product={p} result={ai} canEdit={can("products.update")} onApplied={product.reload} onDismiss={() => setAi(null)} /> : null}

      <Tabs value={tab} onValueChange={setTab}>
        <TabsList className="flex w-full justify-start overflow-x-auto rounded-t-xl bg-white px-2 shadow-sm">
          <TabsTrigger value="overview" className="inline-flex items-center gap-2"><LayoutDashboard className="size-4" aria-hidden />Overview</TabsTrigger>
          <TabsTrigger value="details" className="inline-flex items-center gap-2"><Type className="size-4" aria-hidden />Details{tabBadge("details")}</TabsTrigger>
          <TabsTrigger value="cover" className="inline-flex items-center gap-2"><ImageIcon className="size-4" aria-hidden />Cover</TabsTrigger>
          <TabsTrigger value="materials" className="inline-flex items-center gap-2"><FileText className="size-4" aria-hidden />Materials{tabBadge("materials")}</TabsTrigger>
          <TabsTrigger value="pricing" className="inline-flex items-center gap-2"><Banknote className="size-4" aria-hidden />Pricing{tabBadge("pricing")}</TabsTrigger>
          <TabsTrigger value="settings" className="inline-flex items-center gap-2"><Settings2 className="size-4" aria-hidden />Settings</TabsTrigger>
        </TabsList>

        {/* ---------------- Overview */}
        <TabsContent value="overview" className="mt-4 space-y-4">
          {p && p.status === "DRAFT" && owner && can("products.publish") ? <QuickPublish product={p} onPublished={product.reload} />
            : p && p.status === "DRAFT" ? <PublishChecklist product={p} onGo={(x) => setTab(x === "rights" ? "settings" : "materials")} /> : null}
          {p && p.status === "PUBLISHED" && !p.current_file_id ? (
            <Alert tone="warning">
              This material is live, but buyers cannot purchase it until a PDF is added. Open <strong>Materials</strong> and upload the PDF; it is switched on for buyers as soon as it passes the security scan.
            </Alert>
          ) : null}
          <Readiness checks={checks} onGo={setTab} />
          {isNew ? (
            <Alert tone="info">Fill in the Details tab, add a cover and the PDF (or add the PDF later), set the price, then {owner ? "publish" : "save the draft for a publisher"}. You can also start with <strong>AI Copywriter</strong> in Details.</Alert>
          ) : null}
        </TabsContent>

        {/* ---------------- Details */}
        <TabsContent value="details" className="mt-4">
          <div className="grid gap-4 xl:grid-cols-[minmax(0,1fr)_22rem]">
            <div className="min-w-0 space-y-4">
              <Section icon={Type} title="Basics" description="The name, web address and description buyers see first.">
                <Field id="f-title" label="Title" error={errors.title} count={[d.title.length, 200]}>
                  <input {...fieldProps("title")} value={d.title} maxLength={200} onChange={(e) => set("title", e.target.value)}
                    placeholder="e.g. Access Bank Aptitude Test: Past Questions & Answers" className={cn(control, "h-10 text-base font-medium")} />
                </Field>
                <Field id="f-slug" label="Slug" error={errors.slug} hint={d.slug ? `prepzentra.com/materials/${d.slug}` : "Generated from the title."}>
                  <div className="flex gap-2">
                    <input {...fieldProps("slug")} value={d.slug} maxLength={120}
                      onChange={(e) => { setSlugTouched(true); set("slug", e.target.value.toLowerCase().replace(/[^a-z0-9-]/g, "-")); }}
                      className={cn(control, "font-mono text-[13px]")} />
                    <Button type="button" variant="outline" size="sm" className="h-9" disabled={!canEdit} onClick={() => { setSlugTouched(false); set("slug", slugify(d.title)); }}>Reset</Button>
                  </div>
                  {p?.status === "PUBLISHED" && d.slug !== p.slug ? <p className="mt-1 text-[11px] text-amber-800">Changing the slug of a live page breaks links already shared.</p> : null}
                </Field>
                <Field id="f-summary" label="Short description" error={errors.summary} count={[d.summary.length, 500]}
                  hint="One or two sentences for material cards and search results.">
                  <textarea {...fieldProps("summary")} value={d.summary} rows={2} onChange={(e) => set("summary", e.target.value)} className={cn(control, "h-auto resize-y py-2")} />
                </Field>
                {copywriter ? (
                  <div className="relative">
                    <AiFillBar productId={p?.id} getCurrent={aiCurrent} onFill={aiFill} />
                    <button type="button" onClick={() => setCopywriter(false)} className="absolute right-2 top-2 rounded p-1 text-slate-500 hover:bg-sun-100" aria-label="Close AI Copywriter"><X className="size-4" /></button>
                  </div>
                ) : null}
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-700">Description</p>
                  <RichText id="f-description" value={d.description} onChange={(html) => set("description", html)}
                    onCopywriter={() => setCopywriter((s) => !s)} copywriterOpen={copywriter} />
                </div>
              </Section>

              <Section icon={ListChecks} title="Highlights" description="Short selling points shown as a checklist near the price.">
                <LineList id="f-highlights" values={d.highlights} onChange={(v) => set("highlights", v)} max={8}
                  placeholder="e.g. 500+ questions in the real exam format" addLabel="Add highlight" />
              </Section>

              <Section icon={FileStack} title="Exam overview" description="Help candidates understand the test before they buy.">
                <Field id="f-intro" label="Introduction" optional count={[d.intro.length, 3000]}>
                  <textarea {...fieldProps("intro")} value={d.intro} rows={3} maxLength={3000} onChange={(e) => set("intro", e.target.value)}
                    placeholder="Who sets the test, how it is taken and what it measures." className={cn(control, "h-auto resize-y py-2")} />
                </Field>
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-700">Key stats <span className="font-normal text-slate-400">(up to 6)</span></p>
                  <div className="space-y-2">
                    {d.stats.map((s, i) => (
                      <div key={i} className="grid grid-cols-[1fr_1fr_auto] gap-1.5">
                        <input aria-label={`Stat ${i + 1} label`} value={s.label} maxLength={40} placeholder="Label, e.g. Duration"
                          onChange={(e) => set("stats", d.stats.map((x, j) => (j === i ? { ...x, label: e.target.value } : x)))} className={control} />
                        <input aria-label={`Stat ${i + 1} value`} value={s.value} maxLength={40} placeholder="Value, e.g. 60 minutes"
                          onChange={(e) => set("stats", d.stats.map((x, j) => (j === i ? { ...x, value: e.target.value } : x)))} className={control} />
                        <IconBtn label="Remove stat" onClick={() => set("stats", d.stats.filter((_, j) => j !== i))}><Trash2 /></IconBtn>
                      </div>
                    ))}
                    <Button type="button" variant="outline" size="sm" disabled={d.stats.length >= 6} onClick={() => set("stats", [...d.stats, { label: "", value: "" }])}><Plus /> Add stat</Button>
                  </div>
                </div>
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-700">Question types</p>
                  <ChipInput id="f-question_types" values={d.question_types} onChange={(v) => set("question_types", v)} max={12}
                    placeholder="Type and press Enter, e.g. Numerical reasoning" />
                </div>
              </Section>

              <Section icon={CircleHelp} title="FAQ" description="Answer the questions buyers ask before paying."
                actions={<Button type="button" variant="outline" size="sm" disabled={d.faqs.length >= 15 || !canEdit} onClick={() => set("faqs", [...d.faqs, { question: "", answer: "" }])}><Plus /> Add question</Button>}>
                {d.faqs.length ? d.faqs.map((f, i) => (
                  <div key={i} className="rounded-md border border-border p-3">
                    <div className="flex items-center gap-1.5">
                      <span className="text-xs font-semibold text-slate-400">Q{i + 1}</span>
                      <input aria-label={`Question ${i + 1}`} value={f.question} maxLength={200} placeholder="Question"
                        onChange={(e) => set("faqs", d.faqs.map((x, j) => (j === i ? { ...x, question: e.target.value } : x)))} className={cn(control, "font-medium")} />
                      <IconBtn label="Move up" disabled={i === 0} onClick={() => { const n = [...d.faqs]; [n[i - 1], n[i]] = [n[i]!, n[i - 1]!]; set("faqs", n); }}><ArrowUp /></IconBtn>
                      <IconBtn label="Move down" disabled={i === d.faqs.length - 1} onClick={() => { const n = [...d.faqs]; [n[i + 1], n[i]] = [n[i]!, n[i + 1]!]; set("faqs", n); }}><ArrowDown /></IconBtn>
                      <IconBtn label="Remove question" onClick={() => set("faqs", d.faqs.filter((_, j) => j !== i))}><Trash2 /></IconBtn>
                    </div>
                    <textarea aria-label={`Answer ${i + 1}`} value={f.answer} rows={2} maxLength={2000} placeholder="Answer"
                      onChange={(e) => set("faqs", d.faqs.map((x, j) => (j === i ? { ...x, answer: e.target.value } : x)))} className={cn(control, "mt-2 h-auto resize-y py-2")} />
                  </div>
                )) : <p className="text-sm text-slate-500">No questions yet. Common ones: “Is this the latest format?”, “How do I download after paying?”</p>}
              </Section>
            </div>

            <div className="min-w-0 space-y-4">
              <Section icon={Building2} title="Organisation & category" description="Where this pack appears on the site.">
                <Field id="f-organisation" label="Organisation" optional hint="The employer or school this pack prepares for.">
                  <select {...fieldProps("organisation")} value={d.organisation} onChange={(e) => set("organisation", e.target.value)} className={control}>
                    <option value="">None</option>
                    {t?.employers.length ? <optgroup label="Employers">{t.employers.map((o) => <option key={o.id} value={`employer:${o.id}`}>{o.name}</option>)}</optgroup> : null}
                    {t?.institutions.length ? <optgroup label="Schools & exam bodies">{t.institutions.map((o) => <option key={o.id} value={`institution:${o.id}`}>{o.name}</option>)}</optgroup> : null}
                  </select>
                </Field>
                <Field id="f-category_id" label="Category">
                  <select {...fieldProps("category_id")} value={d.category_id} onChange={(e) => set("category_id", e.target.value)} className={control}>
                    <option value="">None</option>
                    {t?.categories.map((c) => <option key={c.id} value={c.id}>{c.name}</option>)}
                  </select>
                </Field>
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-700">Also listed in <span className="font-normal text-slate-400">(up to 5)</span></p>
                  <div className="max-h-36 space-y-0.5 overflow-y-auto rounded-md border border-input p-1.5">
                    {t?.categories.filter((c) => c.id !== d.category_id).map((c) => {
                      const on = d.also_category_ids.includes(c.id);
                      return (
                        <label key={c.id} className="flex cursor-pointer items-center gap-2 rounded px-1.5 py-1 text-sm hover:bg-slate-50">
                          <input type="checkbox" checked={on} disabled={!canEdit || (!on && d.also_category_ids.length >= 5)} className="accent-blue-600"
                            onChange={() => set("also_category_ids", on ? d.also_category_ids.filter((x) => x !== c.id) : [...d.also_category_ids, c.id])} />
                          {c.name}
                        </label>
                      );
                    })}
                    {!t?.categories.length ? <p className="px-1.5 py-1 text-xs text-slate-500">No categories yet.</p> : null}
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <Field id="f-exam_type" label="Exam type" optional>
                    <input {...fieldProps("exam_type")} value={d.exam_type} maxLength={40} placeholder="e.g. Aptitude test" onChange={(e) => set("exam_type", e.target.value)} className={control} />
                  </Field>
                  <Field id="f-exam_year" label="Year" optional>
                    <input {...fieldProps("exam_year")} type="number" min={1970} max={2100} value={d.exam_year} placeholder="2027" onChange={(e) => set("exam_year", e.target.value)} className={control} />
                  </Field>
                </div>
                <Field id="f-job_level" label="Job level" optional>
                  <input {...fieldProps("job_level")} list="job-levels" value={d.job_level} maxLength={40} placeholder="e.g. Graduate trainee" onChange={(e) => set("job_level", e.target.value)} className={control} />
                  <datalist id="job-levels">{JOB_LEVELS.map((x) => <option key={x} value={x} />)}</datalist>
                </Field>
                <Field id="f-requirements" label="Requires" optional hint="Eligibility, e.g. “B.Sc, minimum second class lower”.">
                  <input {...fieldProps("requirements")} value={d.requirements} maxLength={300} onChange={(e) => set("requirements", e.target.value)} className={control} />
                </Field>
                <div>
                  <p className="mb-1 text-xs font-medium text-slate-700">Tags <span className="font-normal text-slate-400">(up to 15)</span></p>
                  <ChipInput id="f-tags" values={d.tags} onChange={(v) => set("tags", v)} max={15} placeholder="Type and press Enter" />
                </div>
              </Section>

              <Section icon={Search} title="SEO" description="How it appears in Google."
                actions={<Button type="button" variant="outline" size="sm" className="w-full" disabled={!canEdit || !d.title.trim()} onClick={() => {
                  const s = autoSeo(d, orgName);
                  (Object.keys(s) as (keyof Draft)[]).forEach((k) => set(k, s[k] as never));
                  toast.success("SEO fields drafted. Review before saving.");
                }}><Wand2 /> Auto-Generate SEO</Button>}>
                <Field id="f-seo_title" label="SEO title" error={errors.seo_title} count={[d.seo_title.length, 60]} hint="Under 60 characters shows in full.">
                  <input {...fieldProps("seo_title")} value={d.seo_title} maxLength={70} placeholder={d.title || "Defaults to the title"} onChange={(e) => set("seo_title", e.target.value)} className={control} />
                </Field>
                <Field id="f-meta_description" label="Meta description" error={errors.meta_description} count={[d.meta_description.length, 155]}>
                  <textarea {...fieldProps("meta_description")} value={d.meta_description} rows={3} maxLength={170} placeholder={d.summary || "Defaults to the short description"} onChange={(e) => set("meta_description", e.target.value)} className={cn(control, "h-auto resize-none py-2")} />
                </Field>
                <Field id="f-focus_keyword" label="Focus keyword" optional
                  hint={d.focus_keyword && !`${d.seo_title} ${d.meta_description}`.toLowerCase().includes(d.focus_keyword.toLowerCase()) ? "Tip: use the keyword in the SEO title or description." : undefined}>
                  <input {...fieldProps("focus_keyword")} value={d.focus_keyword} maxLength={80} placeholder="e.g. access bank aptitude test" onChange={(e) => set("focus_keyword", e.target.value)} className={control} />
                </Field>
                <Field id="f-canonical_url" label="Canonical URL" optional error={errors.canonical_url} hint="Only if this content's main copy lives at another address.">
                  <input {...fieldProps("canonical_url")} value={d.canonical_url} maxLength={500} placeholder="https://…" onChange={(e) => set("canonical_url", e.target.value)} className={control} />
                </Field>
                <label className="flex items-start gap-2 text-sm">
                  <input type="checkbox" checked={d.noindex} disabled={!canEdit} onChange={(e) => set("noindex", e.target.checked)} className="mt-0.5 accent-blue-600" />
                  <span><span className="font-medium text-navy-950">Noindex</span> <span className="text-slate-500">(hide from search engines)</span></span>
                </label>
                <div className="rounded-md border border-border bg-slate-50 p-3" aria-label="Search result preview">
                  <p className="text-[11px] text-slate-500">prepzentra.com › materials › {d.slug || "…"}</p>
                  <p className="truncate text-[15px] text-[#1a0dab]">{d.seo_title || d.title || "Page title"}</p>
                  <p className="line-clamp-2 text-xs text-slate-600">{d.meta_description || d.summary || "Meta description"}</p>
                </div>
              </Section>
            </div>
          </div>
        </TabsContent>

        {/* ---------------- Cover */}
        <TabsContent value="cover" className="mt-4">
          <div className="mx-auto max-w-xl">
            {p ? <CoverImage product={p} onChanged={product.reload} /> : <Section icon={ImageIcon} title="Cover image"><PendingFile kind="image" value={cover} onChange={(f) => { setCover(f); setDirty(true); }} /></Section>}
          </div>
        </TabsContent>

        {/* ---------------- Materials */}
        <TabsContent value="materials" className="mt-4 space-y-4">
          {p ? (
            <>
              <FilesPanel product={p} onChanged={product.reload} />
              <PreviewsPanel productId={p.id} />
            </>
          ) : (
            <Section icon={FileText} title="Study material (PDF)" description="Free preview pages can be added after the first save.">
              <PendingFile kind="pdf" value={pdf} onChange={(f) => { setPdf(f); setDirty(true); setErrors(({ pdf: _x, ...r }) => r); }} />
              {errors.pdf ? <p className="text-xs text-red-700">{errors.pdf}</p> : null}
            </Section>
          )}
        </TabsContent>

        {/* ---------------- Pricing */}
        <TabsContent value="pricing" className="mt-4">
          <div className="grid max-w-3xl gap-4 md:grid-cols-2">
            <Section icon={Banknote} title="Price">
              <Field id="f-price" label="Price (₦)" error={errors.price} hint="Minimum ₦50 to publish. Changes apply to new checkouts only.">
                <input {...fieldProps("price")} inputMode="decimal" value={d.price} placeholder="3500" onChange={(e) => set("price", e.target.value)} className={cn(control, "h-10 text-base font-semibold")} />
              </Field>
              <p className="text-sm text-slate-600">Shown on the site as <strong className="text-navy-950">{/^\d+(\.\d{1,2})?$/.test(d.price) ? formatNaira(nairaToKobo(d.price), { exact: true }) : "—"}</strong></p>
            </Section>
            <Section icon={SlidersHorizontal} title="Access">
              <Field id="f-download_limit" label="Downloads per purchase" error={errors.download_limit} hint="Leave empty to use the site default.">
                <input {...fieldProps("download_limit")} type="number" min={1} max={100} value={d.download_limit} onChange={(e) => set("download_limit", e.target.value)} className={control} />
              </Field>
            </Section>
          </div>
        </TabsContent>

        {/* ---------------- Settings */}
        <TabsContent value="settings" className="mt-4 space-y-4">
          {p ? (
            <>
              <Section icon={BadgeCheck} title="Status" description="Archived materials are hidden from the site; buyers keep their downloads.">
                <div className="flex flex-wrap items-center gap-2">
                  <StatusPill status={p.status} />
                  {can("products.publish") && p.status === "DRAFT" ? <Button type="button" size="sm" loading={busy === "publish"} onClick={() => lifecycle("publish")}><Send /> Publish</Button> : null}
                  {can("products.publish") && p.status === "PUBLISHED" ? <Button type="button" size="sm" variant="outline" loading={busy === "archive"} onClick={() => lifecycle("archive")}><Archive /> Archive</Button> : null}
                  {can("products.publish") && p.status === "ARCHIVED" ? <Button type="button" size="sm" variant="outline" loading={busy === "restore"} onClick={() => lifecycle("restore")}><RotateCcw /> Restore to draft</Button> : null}
                </div>
              </Section>
              <RightsPanel productId={p.id} onChanged={product.reload} />
              {can("products.publish") ? (
                <Section icon={ShieldAlert} title="Danger zone">
                  <DeleteButton what="material" name={p.title} label="Delete material" variant="outline"
                    onDelete={() => api.deleteProduct(p.id)} onDone={() => router.push("/admin/products")}
                    note="Its files, previews and rights records are deleted too. A material that has ever been ordered can't be deleted: archive it instead, so customers keep their receipts and downloads." />
                </Section>
              ) : null}
            </>
          ) : <Alert tone="info">Status, rights and deletion are available after the first save.</Alert>}
        </TabsContent>
      </Tabs>
    </form>
  );
}
