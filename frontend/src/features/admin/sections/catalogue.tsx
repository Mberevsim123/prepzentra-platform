"use client";

import { Wand2, Archive, ArrowLeft, Check, CheckCircle2, Circle, Download, Loader2, Rocket, ShieldCheck, XCircle, FileUp, ImagePlus, Pencil, Plus, RefreshCw, RotateCcw, Send, Sparkles, Trash2, X } from "lucide-react";
import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import * as React from "react";
import { toast } from "sonner";
import { Button } from "@/components/ui/button";
import { Tabs, TabsContent, TabsList, TabsTrigger } from "@/components/ui/overlays";
import { Alert, Card } from "@/components/ui/primitives";
import { useSession } from "@/features/auth/session-provider";
import type { AdminProduct, Category, Employer, Institution } from "@/lib/api/types";
import { formatAmount, formatDate, formatDateTime, formatNaira } from "@/lib/utils";
import { productImageUrl } from "@/features/catalogue/api";
import { ApiError } from "@/lib/api/client";
import * as api from "../api";
import { AiFillBar } from "../components/ai-fill";
import {
  AdminHeader, DataTable, DeleteButton, FilterSelect, type FieldSpec, FormDialog, type FormValues, imageProblem, pdfProblem, JsonBlock, KeyValues, Mono, nairaToKobo, Pager,
  SearchBox, SecurityNote, StatusPill, Toolbar, useAction, useDialog, useList, useLoad,
} from "../components/kit";

const LICENCES = [
  { value: "OWNED", label: "Owned (work for hire)" }, { value: "LICENSED", label: "Licensed from rights holder" },
  { value: "AUTHOR_CONSENT", label: "Author's written consent" }, { value: "PUBLIC_DOMAIN", label: "Public domain" },
];

export function useTaxonomy() {
  return useLoad(async () => {
    const [categories, institutions, employers] = await Promise.all([
      api.adminCategories().catch(() => [] as Category[]), api.adminInstitutions().catch(() => [] as Institution[]), api.adminEmployers().catch(() => [] as Employer[]),
    ]);
    return { categories, institutions, employers };
  }, []);
}

function productFields(t: ReturnType<typeof useTaxonomy>["data"], p?: AdminProduct): FieldSpec[] {
  return [
    { name: "title", label: "Title", required: true, minLength: 3, maxLength: 200, defaultValue: p?.title },
    { name: "summary", label: "Summary", type: "textarea", maxLength: 500, defaultValue: p?.summary },
    { name: "description", label: "Description (shown on the product page)", type: "textarea", maxLength: 50000, defaultValue: htmlToText(p?.description),
      hint: "Plain text: separate paragraphs with a blank line; start list lines with “• ”. Formatting is applied automatically." },
    { name: "category_id", label: "Category", type: "select", options: t?.categories.map((c) => ({ value: c.id, label: c.name })), defaultValue: p?.category?.id },
    { name: "institution_id", label: "School / institution", type: "select", options: t?.institutions.map((c) => ({ value: c.id, label: c.name })), defaultValue: p?.institution?.id },
    { name: "employer_id", label: "Employer", type: "select", options: t?.employers.map((c) => ({ value: c.id, label: c.name })), defaultValue: p?.employer?.id },
    { name: "exam_type", label: "Exam type", maxLength: 40, defaultValue: p?.exam_type },
    { name: "exam_year", label: "Edition year", type: "number", defaultValue: p?.exam_year },
    { name: "price", label: "Price in naira", type: "money", required: true, defaultValue: p ? (p.price_kobo / 100).toFixed(2) : undefined },
    { name: "download_limit", label: "Downloads per purchase", type: "number", defaultValue: p?.download_limit ?? 5 },
  ];
}

/** Stored descriptions are HTML; the form edits them as readable plain text (the server converts back on save). */
function htmlToText(html: string | null | undefined): string | undefined {
  if (!html) return undefined;
  const text = html
    .replace(/<br\s*\/?>/gi, "\n")
    .replace(/<li[^>]*>/gi, "\n• ")
    .replace(/<\/(p|div|ul|ol|h[1-6])>/gi, "\n\n")
    .replace(/<[^>]+>/g, "")
    .replace(/&nbsp;/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'");
  return text.replace(/[ \t]+\n/g, "\n").replace(/\n{3,}/g, "\n\n").trim();
}

export function productInput(v: FormValues) {
  const n = (x: unknown) => (x === "" || x == null ? null : Number(x));
  return {
    title: String(v.title), summary: String(v.summary) || null, description: String(v.description ?? "") || null,
    category_id: String(v.category_id) || null,
    institution_id: String(v.institution_id) || null, employer_id: String(v.employer_id) || null, exam_type: String(v.exam_type) || null,
    exam_year: n(v.exam_year), price_kobo: nairaToKobo(String(v.price)), download_limit: n(v.download_limit),
  };
}

// ================================================================================================ list
export function ProductsSection() {
  const { can, user } = useSession();
  const owner = isSuperAdmin(user);
  const list = useList((q) => api.listAdminProducts(q), { status: "", q: "" });
  return (
    <>
      <AdminHeader
        title="Materials"
        description={owner ? "Create a material, attach its PDF and publish — all in one step." : "Draft → upload & scan file → approve rights → approve previews → publish."}
        actions={can("products.create") ? <Button asChild><Link href="/admin/products/new"><Plus /> New material</Link></Button> : null}
      />
      <Toolbar>
        <SearchBox label="Search materials" placeholder="Title, slug or exam" value={list.filters.q} onChange={(v) => list.setFilter("q", v)} />
        <FilterSelect label="Status" value={list.filters.status} onChange={(v) => list.setFilter("status", v)} options={["DRAFT", "PUBLISHED", "ARCHIVED"]} />
      </Toolbar>
      <DataTable
        caption="Materials"
        rows={list.data?.items}
        loading={list.loading}
        error={list.error}
        onRetry={list.reload}
        columns={[
          { header: "Title", cell: (p) => <Link href={`/admin/products/${p.id}`} className="font-medium text-navy-950 underline-offset-4 hover:underline">{p.title}</Link> },
          { header: "Category", cell: (p) => p.category?.name ?? "—" },
          { header: "Rights", cell: (p) => <StatusPill status={p.rights_status ?? "PENDING"} /> },
          { header: "File", cell: (p) => (p.current_file_id ? <StatusPill status="PUBLISHED" /> : <span className="text-slate-500">None</span>) },
          { header: "Updated", cell: (p) => formatDate(p.updated_at) },
          { header: "Status", cell: (p) => <StatusPill status={p.status} /> },
          { header: "Price (₦)", align: "right", cell: (p) => <span className="font-semibold tabular-nums">{formatAmount(p.price_kobo)}</span> },
        ]}
      />
      {list.data ? <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} /> : null}
    </>
  );
}

// ================================================================================================ AI suggestions
interface Suggestions { tags?: string[]; exam_type?: string | null; summary?: string | null; fallback?: boolean }

/** "Suggest tags" result as readable chips and fields, each with an Apply button. Nothing changes until applied. */
function AiSuggestions({ product, result, canEdit, onApplied, onDismiss }: {
  product: AdminProduct; result: Record<string, unknown>; canEdit: boolean; onApplied: () => void; onDismiss: () => void;
}) {
  const { exec, busy } = useAction();
  const s = (result.suggestions ?? {}) as Suggestions;
  const tags = (s.tags ?? []).filter(Boolean);
  const apply = async (key: "exam_type" | "summary", value: string) => {
    if (await exec(key, () => api.updateProduct(product.id, { [key]: value }), key === "summary" ? "Summary updated." : "Exam type updated.")) onApplied();
  };
  const copyTags = async () => {
    await navigator.clipboard.writeText(tags.join(", "));
    toast.success("Tags copied.");
  };
  const Row = ({ label, value, field, current }: { label: string; value: string; field: "exam_type" | "summary"; current?: string | null }) => (
    <div className="grid gap-2 border-t border-border py-3 sm:grid-cols-[8rem_1fr_auto] sm:items-start">
      <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">{label}</p>
      <div className="min-w-0">
        <p className="text-sm text-navy-950">{value}</p>
        {current && current !== value ? <p className="mt-1 text-xs text-slate-500">Current: {current}</p> : null}
      </div>
      {canEdit ? (
        current === value
          ? <span className="inline-flex items-center gap-1 text-xs font-medium text-emerald-700"><Check className="size-3.5" aria-hidden /> In use</span>
          : <Button size="sm" variant="outline" loading={busy === field} onClick={() => void apply(field, value)}>Apply</Button>
      ) : null}
    </div>
  );
  return (
    <Card className="mb-6 p-4" aria-label="AI suggestions">
      <div className="flex items-start justify-between gap-3">
        <div>
          <h2 className="flex items-center gap-2 text-sm font-semibold text-navy-950"><Sparkles className="size-4 text-sun-700" aria-hidden /> AI suggestions</h2>
          <p className="mt-0.5 text-xs text-slate-500">
            {s.fallback ? "Drafted by the basic keyword helper because the AI service was unavailable. " : ""}Nothing has changed: apply what you want to keep.
          </p>
        </div>
        <Button size="icon" variant="ghost" aria-label="Dismiss suggestions" onClick={onDismiss}><X /></Button>
      </div>
      {tags.length ? (
        <div className="mt-3 grid gap-2 border-t border-border py-3 sm:grid-cols-[8rem_1fr_auto] sm:items-start">
          <p className="text-xs font-semibold uppercase tracking-wide text-slate-500">Tags</p>
          <ul className="flex flex-wrap gap-1.5">
            {tags.map((t) => <li key={t} className="rounded-full border border-border bg-slate-50 px-2.5 py-0.5 text-xs font-medium text-navy-950">{t}</li>)}
          </ul>
          <Button size="sm" variant="ghost" onClick={() => void copyTags()}>Copy</Button>
        </div>
      ) : null}
      {s.exam_type ? <Row label="Exam type" value={s.exam_type} field="exam_type" current={product.exam_type} /> : null}
      {s.summary ? <Row label="Summary" value={s.summary} field="summary" current={product.summary} /> : null}
      {!tags.length && !s.exam_type && !s.summary ? <p className="mt-3 text-sm text-slate-600">No suggestions this time. Add a description or upload the PDF, then try again.</p> : null}
    </Card>
  );
}

// ================================================================================================ detail
export function ProductDetailSection({ id }: { id: string }) {
  const { can, user } = useSession();
  const router = useRouter();
  const product = useLoad(() => api.getAdminProduct(id), [id]);
  const taxonomy = useTaxonomy();
  const { exec, busy } = useAction();
  const edit = useDialog();
  const [ai, setAi] = React.useState<Record<string, unknown> | null>(null);
  const [tab, setTab] = React.useState("details");
  const p = product.data;

  if (product.loading && !p) return <p className="text-sm text-slate-600">Loading…</p>;
  if (!p) return <Alert tone="danger">Couldn't load this material.</Alert>;

  const lifecycle = async (action: "publish" | "archive" | "restore") => {
    const fn = { publish: api.publishProduct, archive: api.archiveProduct, restore: api.restoreProduct }[action];
    if (await exec(action, () => fn(p.id), { publish: "Published.", archive: "Archived.", restore: "Restored to draft." }[action])) product.reload();
  };

  return (
    <>
      <Link href="/admin/products" className="mb-4 inline-flex items-center gap-1 text-sm text-slate-600 hover:text-navy-950"><ArrowLeft className="size-4" aria-hidden /> All materials</Link>
      <AdminHeader
        title={p.title}
        description={`/${p.slug} · created ${formatDate(p.created_at)} · updated ${formatDateTime(p.updated_at)}`}
        actions={
          <>
            <StatusPill status={p.status} />
            {can("products.update") ? <Button variant="outline" size="sm" onClick={() => edit.open(true)}><Pencil /> Edit</Button> : null}
            {can("products.update") ? <Button variant="outline" size="sm" onClick={() => edit.open(true)}><Wand2 /> Improve with AI</Button> : null}
            {can("ai.use") ? <Button variant="outline" size="sm" loading={busy === "ai"} onClick={async () => setAi((await exec("ai", () => api.classifyProduct(p.id))) ?? null)}><Sparkles /> Suggest tags</Button> : null}
            {can("products.publish") && p.status === "DRAFT" ? <Button size="sm" loading={busy === "publish"} onClick={() => lifecycle("publish")}><Send /> Publish</Button> : null}
            {can("products.publish") && p.status === "PUBLISHED" ? <Button size="sm" variant="outline" loading={busy === "archive"} onClick={() => lifecycle("archive")}><Archive /> Archive</Button> : null}
            {can("products.publish") && p.status === "ARCHIVED" ? <Button size="sm" variant="outline" loading={busy === "restore"} onClick={() => lifecycle("restore")}><RotateCcw /> Restore</Button> : null}
            {can("products.publish") ? (
              <DeleteButton
                what="material" name={p.title} label="Delete" variant="outline"
                onDelete={() => api.deleteProduct(p.id)} onDone={() => router.push("/admin/products")}
                note="Its files, previews and rights records are deleted too. A material that has ever been ordered can't be deleted: archive it instead, so customers keep their receipts and downloads."
              />
            ) : null}
          </>
        }
      />
      {ai ? <AiSuggestions product={p} result={ai} canEdit={can("products.update")} onApplied={product.reload} onDismiss={() => setAi(null)} /> : null}
      {p.status === "DRAFT" && isSuperAdmin(user) && can("products.publish") ? (
        <QuickPublish product={p} onPublished={product.reload} />
      ) : p.status === "DRAFT" ? (
        <PublishChecklist product={p} onGo={setTab} />
      ) : null}
      <Tabs value={tab} onValueChange={setTab}>
        <TabsList>
          <TabsTrigger value="details">Details</TabsTrigger>
          <TabsTrigger value="files">Files</TabsTrigger>
          <TabsTrigger value="rights">Rights</TabsTrigger>
          <TabsTrigger value="previews">Previews</TabsTrigger>
        </TabsList>
        <TabsContent value="details" className="mt-6">
          <div className="grid gap-6 lg:grid-cols-[1fr_20rem]">
            <Card className="p-5">
              <KeyValues items={[
                ["Price", formatNaira(p.price_kobo, { exact: true })], ["Downloads per purchase", p.download_limit ?? "Default"], ["Category", p.category?.name],
                ["Institution", p.institution?.name], ["Employer", p.employer?.name], ["Exam", [p.exam_type, p.exam_year].filter(Boolean).join(" · ") || "—"],
                ["Pages", p.page_count], ["Published", p.published_at ? formatDateTime(p.published_at) : "Not yet"], ["Summary", p.summary],
              ]} />
            </Card>
            <CoverImage product={p} onChanged={product.reload} />
          </div>
        </TabsContent>
        <TabsContent value="files" className="mt-6"><FilesPanel product={p} onChanged={product.reload} /></TabsContent>
        <TabsContent value="rights" className="mt-6"><RightsPanel productId={p.id} onChanged={product.reload} /></TabsContent>
        <TabsContent value="previews" className="mt-6"><PreviewsPanel productId={p.id} /></TabsContent>
      </Tabs>
      <FormDialog
        {...edit.props}
        title="Edit material"
        warning={<>
          {p.status === "PUBLISHED" ? <Alert tone="warning">Price changes apply to new checkouts only; existing orders keep their price.</Alert> : null}
          {can("products.update") ? <AiFillBar productId={p.id} /> : null}
        </>}
        fields={productFields(taxonomy.data, p)}
        submitLabel="Save changes"
        onSubmit={async (v) => {
          const r = await exec("edit", () => api.updateProduct(p.id, productInput(v)), "Saved.");
          if (r) product.reload();
          return !!r;
        }}
      />
    </>
  );
}

export const isSuperAdmin = (user: { roles: string[] } | null | undefined) => !!user?.roles.includes("super_admin");

type Phase = "none" | "uploading" | "scanning" | "stalled" | "clean" | "failed" | "publishing";

/** A scan normally finishes inside the upload request; past this, stop waiting and let the admin act. */
const SCAN_STALL_MS = 45_000;

/**
 * Super admin one-step publishing: attach the PDF and publish. The server still virus-scans and sanitises every
 * upload (a few seconds); rights are self-certified and audited server-side, so there is nothing else to approve.
 */
function QuickPublish({ product, onPublished }: { product: AdminProduct; onPublished: () => void }) {
  const router = useRouter();
  const params = useSearchParams();
  const files = useLoad(() => api.productFiles(product.id), [product.id]);
  const { exec } = useAction();
  const input = React.useRef<HTMLInputElement>(null);
  const [auto, setAuto] = React.useState(params.get("autopublish") === "1");
  const [local, setLocal] = React.useState<Phase | null>(null);
  const [now, setNow] = React.useState(() => Date.now());

  const newest = files.data?.[0];
  const pending = !!newest && newest.status === "QUARANTINED" && (newest.scan_status === "PENDING" || newest.scan_status === "CLEAN");
  const stalled = pending && now - new Date(newest.created_at).getTime() > SCAN_STALL_MS;
  const scanning = pending && !stalled;
  const failed = !!newest && (newest.status === "REJECTED" || newest.scan_status === "INFECTED" || newest.scan_status === "ERROR");
  const clean = !!newest && newest.scan_status === "CLEAN" && (newest.status === "READY" || newest.status === "PUBLISHED");
  const phase: Phase = local ?? (!newest ? "none" : stalled ? "stalled" : scanning ? "scanning" : failed ? "failed" : clean ? "clean" : "none");
  const priceOk = product.price_kobo >= 5000;

  // Poll while a scan is still running. Uploads are normally scanned before the upload request returns, so this
  // only covers the rare file the background worker finishes; polling stops once the scan counts as stalled.
  React.useEffect(() => {
    if (!scanning) return;
    const t = window.setInterval(() => {
      setNow(Date.now());
      files.reload();
    }, 2000);
    return () => window.clearInterval(t);
  }, [scanning, files.reload]);

  const publish = React.useCallback(async () => {
    setLocal("publishing");
    const r = await exec("publish", () => api.publishProduct(product.id), "Published — it is now live on the website.");
    setLocal(null);
    setAuto(false);
    if (params.get("autopublish")) router.replace(`/admin/products/${product.id}`);
    if (r) onPublished();
  }, [exec, product.id, onPublished, params, router]);

  // Auto-publish once the scan passes, if the admin asked for it.
  React.useEffect(() => {
    if (auto && clean && priceOk && local === null) void publish();
  }, [auto, clean, priceOk, local, publish]);

  const choose = async (file: File) => {
    const problem = pdfProblem(file);
    if (problem) return void toast.error(problem);
    setLocal("uploading");
    const r = await exec("upload", () => api.uploadProductFile(product.id, file));
    setLocal(null);
    setNow(Date.now());
    if (r) {
      if (r.status === "REJECTED") toast.error("This PDF did not pass the security scan. Upload a different copy.");
      else if (r.status === "READY") toast.success("PDF uploaded and passed the security scan.");
      else toast.success("PDF uploaded. Finishing the security scan…");
      setAuto(true);
      files.reload();
    }
  };

  if (!files.data) return null;

  const steps = [
    { label: "Attach PDF", state: phase === "none" || phase === "uploading" ? (phase === "uploading" ? "busy" : "todo") : "done" },
    { label: "Security scan", state: phase === "scanning" ? "busy" : phase === "failed" || phase === "stalled" ? "fail" : phase === "clean" || phase === "publishing" ? "done" : "todo" },
    { label: "Live on the website", state: phase === "publishing" ? "busy" : "todo" },
  ] as const;

  return (
    <Card className="mb-6 overflow-hidden border-sun-300">
      <div className="flex flex-wrap items-center justify-between gap-4 bg-gradient-to-r from-sun-50 to-white p-5">
        <div>
          <h2 className="flex items-center gap-2 font-semibold text-navy-950"><Rocket className="size-5 text-sun-700" aria-hidden /> Publish this material</h2>
          <p className="mt-1 text-sm text-slate-600">
            {phase === "none" && "Attach the PDF buyers will download. It goes live automatically once the security scan passes."}
            {phase === "uploading" && "Uploading your PDF…"}
            {phase === "scanning" && (auto ? "Scanning for viruses — it will publish automatically in a few seconds." : "Scanning for viruses — this takes a few seconds.")}
            {phase === "clean" && (priceOk ? "Your PDF passed the security scan. Publish when you are ready." : "Set a price of at least ₦50 (Edit) before publishing.")}
            {phase === "stalled" && "The security scan for this PDF did not finish. Upload the PDF again, or check again in a moment."}
            {phase === "failed" && `This PDF did not pass the security scan${newest?.scan_detail ? ` (${newest.scan_detail})` : ""}. Upload a different copy.`}
            {phase === "publishing" && "Publishing…"}
          </p>
        </div>
        <div className="flex flex-wrap gap-2">
          <input ref={input} type="file" accept="application/pdf,.pdf" className="sr-only" aria-label="Choose PDF" onChange={(e) => {
            const f = e.target.files?.[0];
            e.target.value = "";
            if (f) void choose(f);
          }} />
          {phase === "clean" ? (
            <>
              <Button variant="outline" onClick={() => input.current?.click()}><FileUp /> Replace PDF</Button>
              <Button size="lg" onClick={() => void publish()} disabled={!priceOk}><Send /> Publish now</Button>
            </>
          ) : phase === "stalled" ? (
            <>
              <Button variant="outline" onClick={() => { setNow(Date.now()); files.reload(); }}><RefreshCw /> Check again</Button>
              <Button size="lg" onClick={() => input.current?.click()}><FileUp /> Upload PDF again</Button>
            </>
          ) : phase === "none" || phase === "failed" ? (
            <Button size="lg" onClick={() => input.current?.click()}><FileUp /> {phase === "failed" ? "Upload another PDF" : "Upload PDF & publish"}</Button>
          ) : (
            <Button size="lg" disabled><Loader2 className="animate-spin" /> {phase === "uploading" ? "Uploading…" : phase === "publishing" ? "Publishing…" : "Scanning…"}</Button>
          )}
        </div>
      </div>
      <ol className="grid grid-cols-3 border-t border-sun-200 text-sm">
        {steps.map((s, i) => (
          <li key={s.label} className={`flex items-center gap-2 px-5 py-3 ${i ? "border-l border-sun-200" : ""}`}>
            {s.state === "done" ? <CheckCircle2 className="size-5 shrink-0 text-emerald-700" aria-hidden />
              : s.state === "busy" ? <Loader2 className="size-5 shrink-0 animate-spin text-sun-700" aria-hidden />
              : s.state === "fail" ? <XCircle className="size-5 shrink-0 text-red-700" aria-hidden />
              : <Circle className="size-5 shrink-0 text-slate-300" aria-hidden />}
            <span className={s.state === "todo" ? "text-slate-500" : "font-medium text-navy-950"}>{s.label}</span>
            <span className="sr-only">{{ done: "(done)", busy: "(in progress)", fail: "(failed)", todo: "(to do)" }[s.state]}</span>
          </li>
        ))}
      </ol>
      <p className="flex items-center gap-2 border-t border-sun-200 bg-white px-5 py-2.5 text-xs text-slate-600">
        <ShieldCheck className="size-4 text-emerald-700" aria-hidden />
        As super admin you publish directly. Rights are recorded under your name in the audit log; files are always virus-scanned and watermarked for buyers.
      </p>
    </Card>
  );
}

/** What still stands between this draft and publication, mirroring the server's publish checks. */
function PublishChecklist({ product, onGo }: { product: AdminProduct; onGo: (tab: string) => void }) {
  const { user } = useSession();
  const data = useLoad(() => Promise.all([api.productFiles(product.id), api.listRights(product.id)]), [product]);
  if (!data.data) return null;
  const [files, rights] = data.data;
  const current = files.find((f) => f.id === product.current_file_id) ?? files[0];
  const clean = files.find((f) => f.scan_status === "CLEAN");
  const published = files.some((f) => f.status === "PUBLISHED" && f.scan_status === "CLEAN");
  const approved = rights.some((r) => r.status === "APPROVED" && (!r.valid_until || new Date(r.valid_until) > new Date()));
  const pendingMine = rights.find((r) => r.status === "PENDING" && r.submitted_by === user?.id);
  const pending = rights.find((r) => r.status === "PENDING");

  const steps: { done: boolean; title: string; hint: string; tab: string }[] = [
    {
      done: files.length > 0,
      title: "Upload the PDF",
      hint: "Files tab → Upload PDF. This is the file buyers download.",
      tab: "files",
    },
    {
      done: !!clean,
      title: "File passes the security scan",
      hint: current ? `Current status: ${current.scan_status.toLowerCase()}. The job queue scans it within a minute.` : "Happens automatically after upload.",
      tab: "files",
    },
    {
      done: rights.length > 0,
      title: "Record distribution rights",
      hint: "Rights tab → Add rights record: who owns the content and your evidence that you may sell it.",
      tab: "rights",
    },
    {
      done: approved,
      title: "Rights approved by a second person",
      hint: pendingMine
        ? "You submitted this record, so another admin must approve it (maker-checker). Ask the editor to submit and you approve, or vice versa."
        : pending
          ? "Rights tab → Approve the pending record."
          : "Approve a rights record in the Rights tab.",
      tab: "rights",
    },
    {
      done: published,
      title: "Approve the file",
      hint: "Files tab → Publish on the clean file (needs approved rights).",
      tab: "files",
    },
    {
      done: product.price_kobo >= 5000,
      title: "Price of at least ₦50",
      hint: "Edit → Price.",
      tab: "details",
    },
  ];
  const remaining = steps.filter((s) => !s.done).length;
  return (
    <Card className="mb-6 p-5">
      <div className="flex flex-wrap items-baseline justify-between gap-2">
        <h2 className="font-semibold text-navy-950">Ready to publish?</h2>
        <p className={`text-sm font-medium ${remaining ? "text-sun-800" : "text-emerald-800"}`}>
          {remaining ? `${remaining} of ${steps.length} steps left` : "All checks pass — you can publish."}
        </p>
      </div>
      <ol className="mt-4 grid gap-2 sm:grid-cols-2 lg:grid-cols-3">
        {steps.map((s, i) => (
          <li key={s.title}>
            <button
              type="button"
              onClick={() => onGo(s.tab)}
              className={`flex h-full w-full items-start gap-3 rounded-lg border p-3 text-left transition-colors ${
                s.done ? "border-emerald-200 bg-emerald-50/60" : "border-sun-300 bg-sun-50 hover:border-sun-500"
              }`}
            >
              {s.done ? (
                <CheckCircle2 className="mt-0.5 size-5 shrink-0 text-emerald-700" aria-hidden />
              ) : (
                <Circle className="mt-0.5 size-5 shrink-0 text-sun-700" aria-hidden />
              )}
              <span>
                <span className="block text-sm font-semibold text-navy-950">
                  {i + 1}. {s.title} <span className="sr-only">{s.done ? "(done)" : "(to do)"}</span>
                </span>
                {s.done ? null : <span className="mt-0.5 block text-xs leading-relaxed text-slate-700">{s.hint}</span>}
              </span>
            </button>
          </li>
        ))}
      </ol>
    </Card>
  );
}

function CoverImage({ product, onChanged }: { product: AdminProduct; onChanged: () => void }) {
  const { can } = useSession();
  const { exec, busy } = useAction();
  const input = React.useRef<HTMLInputElement>(null);
  return (
    <Card className="p-5">
      <h3 className="text-sm font-semibold text-navy-950">Cover image</h3>
      <p className="mt-1 text-xs text-slate-600">JPEG, PNG or WebP. Re-encoded and stripped of metadata by the server.</p>
      <div className="mt-3 flex aspect-[4/3] items-center justify-center overflow-hidden rounded-md border border-dashed border-slate-300 bg-slate-50 text-sm text-slate-500">
        {productImageUrl(product) ? <img src={productImageUrl(product)!} alt="" className="size-full object-cover" /> : "No image — a branded cover is shown"}
      </div>
      {can("products.update") ? (
        <div className="mt-3 flex gap-2">
          <input ref={input} type="file" accept="image/jpeg,image/png,image/webp" className="sr-only" aria-label="Upload cover image" onChange={async (e) => {
            const file = e.target.files?.[0];
            e.target.value = "";
            if (!file) return;
            const problem = imageProblem(file);
            if (problem) return void toast.error(problem);
            if (await exec("img", () => api.uploadProductImage(product.id, file), "Cover image uploaded.")) onChanged();
          }} />
          <Button size="sm" variant="outline" loading={busy === "img"} onClick={() => input.current?.click()}><ImagePlus /> Upload</Button>
          {product.image_url ? <Button size="sm" variant="ghost" loading={busy === "del"} onClick={async () => { if (await exec("del", () => api.deleteProductImage(product.id), "Image removed.")) onChanged(); }}><Trash2 /> Remove</Button> : null}
        </div>
      ) : null}
    </Card>
  );
}

function FilesPanel({ product, onChanged }: { product: AdminProduct; onChanged: () => void }) {
  const { can } = useSession();
  const files = useLoad(() => api.productFiles(product.id), [product.id]);
  const { exec, busy } = useAction();
  const reject = useDialog<string>();
  const input = React.useRef<HTMLInputElement>(null);
  const refresh = () => { files.reload(); onChanged(); };
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <SecurityNote>Uploads are virus-scanned and sanitised (scripts, links and metadata removed) before they can be published. Buyers get a watermarked copy.</SecurityNote>
        {can("products.create") ? (
          <>
            <input ref={input} type="file" accept="application/pdf" className="sr-only" aria-label="Upload PDF" onChange={async (e) => {
              const file = e.target.files?.[0];
              e.target.value = "";
              if (!file) return;
              if (file.type !== "application/pdf" && !/\.pdf$/i.test(file.name)) return void toast.error("Upload a PDF file.");
              if (file.size > 100 * 1024 * 1024) return void toast.error("Files must be under 100 MB.");
              if (await exec("upload", () => api.uploadProductFile(product.id, file), "Uploaded. Scanning…")) refresh();
            }} />
            <Button size="sm" loading={busy === "upload"} onClick={() => input.current?.click()}><FileUp /> Upload new version</Button>
          </>
        ) : null}
      </div>
      <DataTable
        caption="Files"
        rows={files.data}
        loading={files.loading}
        error={files.error}
        onRetry={files.reload}
        empty="No file uploaded yet."
        columns={[
          { header: "Version", cell: (f) => `v${f.version}${f.id === product.current_file_id ? " (live)" : ""}` },
          { header: "File", cell: (f) => <span className="break-all">{f.original_filename}</span> },
          { header: "Size", cell: (f) => `${(f.file_size / 1_048_576).toFixed(1)} MB${f.page_count ? ` · ${f.page_count} pp` : ""}` },
          { header: "Scan", cell: (f) => <span title={f.scan_detail ?? undefined}><StatusPill status={f.scan_status} /></span> },
          { header: "Status", cell: (f) => <StatusPill status={f.status} /> },
          { header: "", align: "right", cell: (f) => (
            <div className="flex justify-end gap-1">
              {api.fileContentUrl(f.id) ? <Button asChild size="sm" variant="ghost"><a href={api.fileContentUrl(f.id)!} aria-label={`Download ${f.original_filename}`}><Download /></a></Button> : null}
              {can("products.publish") && f.status === "READY" ? <Button size="sm" loading={busy === `pub-${f.id}`} onClick={async () => { if (await exec(`pub-${f.id}`, () => api.publishFile(f.id), "File published.")) refresh(); }}>Publish</Button> : null}
              {can("products.publish") && ["READY", "FAILED"].includes(f.status) ? <Button size="sm" variant="ghost" onClick={() => reject.open(f.id)}>Reject</Button> : null}
              {["PROCESSING", "UPLOADED", "SCANNING"].includes(f.status) ? <Button size="sm" variant="ghost" loading={busy === `chk-${f.id}`} onClick={async () => { const r = await exec(`chk-${f.id}`, () => api.getFile(f.id)); if (r) { toast.message(`Scan: ${r.scan_status.toLowerCase()} · status: ${r.status.toLowerCase()}`); files.reload(); } }}>Check status</Button> : null}
              {can("products.update") && ["FAILED", "REJECTED"].includes(f.status) ? <Button size="sm" variant="ghost" loading={busy === `scan-${f.id}`} onClick={async () => { if (await exec(`scan-${f.id}`, () => api.rescanFile(f.id), "Rescan queued.")) files.reload(); }}><RefreshCw /> Rescan</Button> : null}
            </div>
          ) },
        ]}
      />
      <FormDialog {...reject.props} title="Reject file" fields={[{ name: "reason", label: "Reason", type: "textarea", required: true, minLength: 5, maxLength: 500 }]} submitLabel="Reject file" tone="destructive"
        onSubmit={async (v) => { const r = await exec("reject", () => api.rejectFile(reject.target!, String(v.reason)), "File rejected."); if (r) files.reload(); return !!r; }} />
    </>
  );
}

function RightsPanel({ productId, onChanged }: { productId: string; onChanged: () => void }) {
  const { can } = useSession();
  const rights = useLoad(() => api.listRights(productId), [productId]);
  const { exec } = useAction();
  const add = useDialog();
  const review = useDialog<{ id: string; decision: "APPROVED" | "REJECTED" | "REVOKED" }>();
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">Evidence that we may sell this material. Approved rights are required before publishing.</p>
        {can("products.update") ? <Button size="sm" onClick={() => add.open(true)}><Plus /> Add rights record</Button> : null}
      </div>
      <DataTable
        caption="Rights records"
        rows={rights.data}
        loading={rights.loading}
        error={rights.error}
        onRetry={rights.reload}
        empty="No rights evidence recorded."
        columns={[
          { header: "Rights holder", cell: (r) => r.rights_holder },
          { header: "Licence", cell: (r) => LICENCES.find((l) => l.value === r.licence_type)?.label ?? r.licence_type },
          { header: "Evidence", cell: (r) => <span className="line-clamp-2 max-w-xs">{r.evidence_reference}</span> },
          { header: "Valid until", cell: (r) => (r.valid_until ? formatDate(r.valid_until) : "No expiry") },
          { header: "Status", cell: (r) => <StatusPill status={r.status} /> },
          { header: "", align: "right", cell: (r) => can("products.publish") ? (
            <div className="flex justify-end gap-1">
              {r.status === "PENDING" ? <><Button size="sm" onClick={() => review.open({ id: r.id, decision: "APPROVED" })}><Check /> Approve</Button><Button size="sm" variant="ghost" onClick={() => review.open({ id: r.id, decision: "REJECTED" })}><X /> Reject</Button></> : null}
              {r.status === "APPROVED" ? <Button size="sm" variant="ghost" onClick={() => review.open({ id: r.id, decision: "REVOKED" })}>Revoke</Button> : null}
            </div>
          ) : null },
        ]}
      />
      <FormDialog
        {...add.props}
        title="Add rights record"
        fields={[
          { name: "rights_holder", label: "Rights holder", required: true, minLength: 2, maxLength: 200 },
          { name: "licence_type", label: "Licence type", type: "select", required: true, options: LICENCES },
          { name: "evidence_reference", label: "Evidence reference", required: true, minLength: 3, maxLength: 300, hint: "Contract number, letter reference or storage location." },
          { name: "evidence_notes", label: "Notes", type: "textarea", maxLength: 5000 },
          { name: "valid_until", label: "Valid until", type: "date" },
        ]}
        submitLabel="Submit for review"
        onSubmit={async (v) => {
          const r = await exec("add", () => api.submitRights(productId, {
            rights_holder: String(v.rights_holder), licence_type: String(v.licence_type) as "OWNED", evidence_reference: String(v.evidence_reference),
            evidence_notes: String(v.evidence_notes) || null, valid_until: v.valid_until ? new Date(String(v.valid_until)).toISOString() : null,
          }), "Submitted for review.");
          if (r) { rights.reload(); onChanged(); }
          return !!r;
        }}
      />
      <FormDialog
        {...review.props}
        title={review.target ? { APPROVED: "Approve rights", REJECTED: "Reject rights", REVOKED: "Revoke rights" }[review.target.decision] : ""}
        description={review.target?.decision === "REVOKED" ? "The material can't be sold while its rights are revoked." : undefined}
        fields={[{ name: "note", label: "Review note", type: "textarea", required: review.target?.decision !== "APPROVED", minLength: 3, maxLength: 2000 }]}
        submitLabel="Confirm"
        tone={review.target?.decision === "APPROVED" ? "primary" : "destructive"}
        onSubmit={async (v) => {
          const r = await exec("review", () => api.reviewRights(review.target!.id, review.target!.decision, String(v.note) || null), "Rights updated.");
          if (r) { rights.reload(); onChanged(); }
          return !!r;
        }}
      />
    </>
  );
}

function PreviewsPanel({ productId }: { productId: string }) {
  const { can } = useSession();
  const previews = useLoad(() => api.listPreviews(productId), [productId]);
  const { exec, busy } = useAction();
  const add = useDialog();
  return (
    <>
      <div className="mb-4 flex flex-wrap items-center justify-between gap-3">
        <p className="text-sm text-slate-600">Free sample pages cut from the live file. Only approved previews are public.</p>
        {can("products.update") ? <Button size="sm" onClick={() => add.open(true)}><Plus /> New preview</Button> : null}
      </div>
      <DataTable
        caption="Previews"
        rows={previews.data}
        loading={previews.loading}
        error={previews.error}
        onRetry={previews.reload}
        empty="No previews yet."
        columns={[
          { header: "Title", cell: (v) => v.title },
          { header: "Pages", cell: (v) => (v.page_from ? `${v.page_from}–${v.page_to ?? v.page_from}` : "—") },
          { header: "File", cell: (v) => (v.has_file ? "Generated" : "Pending") },
          { header: "Status", cell: (v) => <StatusPill status={v.status} /> },
          { header: "", align: "right", cell: (v) => can("products.publish") ? (
            <div className="flex justify-end gap-1">
              {v.status !== "APPROVED" ? <Button size="sm" loading={busy === `a-${v.id}`} onClick={async () => { if (await exec(`a-${v.id}`, () => api.approvePreview(v.id), "Preview approved.")) previews.reload(); }}>Approve</Button> : null}
              {v.status === "APPROVED" ? <Button size="sm" variant="ghost" loading={busy === `w-${v.id}`} onClick={async () => { if (await exec(`w-${v.id}`, () => api.withdrawPreview(v.id), "Preview withdrawn.")) previews.reload(); }}>Withdraw</Button> : null}
            </div>
          ) : null },
        ]}
      />
      <FormDialog
        {...add.props}
        title="New preview"
        fields={[
          { name: "title", label: "Title", required: true, minLength: 2, maxLength: 200, defaultValue: "Sample questions with answers" },
          { name: "excerpt", label: "Description", type: "textarea", maxLength: 10000 },
          { name: "page_from", label: "From page", type: "number" },
          { name: "page_to", label: "To page", type: "number" },
        ]}
        submitLabel="Create preview"
        onSubmit={async (v) => {
          const from = v.page_from ? Number(v.page_from) : null;
          const to = v.page_to ? Number(v.page_to) : null;
          if (from && to && to < from) return toast.error("'To page' must be after 'From page'."), false;
          const r = await exec("add", () => api.createPreview(productId, { title: String(v.title), excerpt: String(v.excerpt) || null, page_from: from, page_to: to }), "Preview created.");
          if (r) previews.reload();
          return !!r;
        }}
      />
    </>
  );
}

// ================================================================================================ review queue
export function ReviewQueueSection() {
  const queue = useLoad(api.reviewQueue, []);
  const q = queue.data;
  const count = q ? q.files_ready_to_publish.length + q.files_failed_processing.length + q.rights_pending_review.length + q.previews_awaiting_approval.length : 0;
  const block = (title: string, rows: { id: string; label: string; productId?: string; status: string; note?: string | null }[]) => (
    <Card>
      <h2 className="border-b border-border px-5 py-3 text-sm font-semibold text-navy-950">{title} <span className="text-slate-500">({rows.length})</span></h2>
      {rows.length ? (
        <ul className="divide-y divide-border">
          {rows.map((r) => (
            <li key={r.id} className="flex items-center justify-between gap-3 px-5 py-3 text-sm">
              <div className="min-w-0">
                {r.productId ? <Link href={`/admin/products/${r.productId}`} className="font-medium text-navy-950 underline-offset-4 hover:underline">{r.label}</Link> : <span className="font-medium text-navy-950">{r.label}</span>}
                {r.note ? <p className="text-xs text-red-700">{r.note}</p> : null}
              </div>
              <StatusPill status={r.status} />
            </li>
          ))}
        </ul>
      ) : <p className="px-5 py-6 text-sm text-slate-600">Nothing waiting.</p>}
    </Card>
  );
  return (
    <>
      <AdminHeader title="Review queue" description={queue.loading ? "Loading…" : `${count} item${count === 1 ? "" : "s"} waiting for a publisher.`} actions={<Button variant="outline" onClick={queue.reload}><RefreshCw /> Refresh</Button>} />
      {queue.error ? <Alert tone="danger">Couldn't load the review queue.</Alert> : null}
      {q ? (
        <div className="grid gap-6 lg:grid-cols-2">
          {block("Files ready to publish", q.files_ready_to_publish.map((f) => ({ id: f.id, label: f.original_filename, productId: f.product_id, status: f.status })))}
          {block("Files that failed processing", q.files_failed_processing.map((f) => ({ id: f.id, label: f.original_filename, productId: f.product_id, status: f.status, note: f.scan_detail })))}
          {block("Rights awaiting review", q.rights_pending_review.map((r) => ({ id: r.id, label: r.rights_holder, productId: r.product_id, status: r.status })))}
          {block("Previews awaiting approval", q.previews_awaiting_approval.map((v) => ({ id: v.id, label: v.title, status: v.status })))}
        </div>
      ) : null}
    </>
  );
}

// ================================================================================================ taxonomy
type TaxKind = "categories" | "institutions" | "employers" | "job-categories";

export function TaxonomySection() {
  const { can } = useSession();
  const tabs: { value: TaxKind; label: string; show: boolean }[] = [
    { value: "categories", label: "Categories", show: can("catalogue.manage") },
    { value: "institutions", label: "Schools & institutions", show: can("catalogue.manage") },
    { value: "employers", label: "Employers", show: can("catalogue.manage") },
    { value: "job-categories", label: "Job categories", show: can("jobs.create") },
  ];
  const visible = tabs.filter((t) => t.show);
  return (
    <>
      <AdminHeader title="Categories & partners" description="Names used to organise materials and job updates. Slugs are generated by the server." />
      <Tabs defaultValue={visible[0]?.value}>
        <TabsList>{visible.map((t) => <TabsTrigger key={t.value} value={t.value}>{t.label}</TabsTrigger>)}</TabsList>
        {visible.map((t) => <TabsContent key={t.value} value={t.value} className="mt-6"><TaxonomyTable kind={t.value} /></TabsContent>)}
      </Tabs>
    </>
  );
}

function TaxonomyTable({ kind }: { kind: TaxKind }) {
  const { can } = useSession();
  type Row = { id: string; name: string; slug: string } & Record<string, unknown>;
  const load = { categories: api.adminCategories, institutions: api.adminInstitutions, employers: api.adminEmployers, "job-categories": api.adminJobCategories }[kind] as () => Promise<Row[]>;
  const rows = useLoad(load, [kind]);
  const { exec } = useAction();
  const dialog = useDialog<Row | "new">();
  const editing = dialog.target && dialog.target !== "new" ? dialog.target : null;
  const fields: FieldSpec[] = {
    categories: [
      { name: "name", label: "Name", required: true, minLength: 2, maxLength: 120, defaultValue: editing?.name },
      { name: "description", label: "Description", type: "textarea" as const, maxLength: 2000, defaultValue: editing?.description as string },
      { name: "sort_order", label: "Sort order", type: "number" as const, defaultValue: (editing?.sort_order as number) ?? 0 },
      ...(editing ? [{ name: "status", label: "Status", type: "select" as const, required: true, options: [{ value: "ACTIVE", label: "Active" }, { value: "ARCHIVED", label: "Archived" }], defaultValue: editing.status as string }] : []),
    ],
    institutions: [
      { name: "name", label: "Name", required: true, minLength: 2, maxLength: 200, defaultValue: editing?.name },
      { name: "short_name", label: "Short name", maxLength: 40, defaultValue: editing?.short_name as string },
      { name: "state", label: "State", maxLength: 40, defaultValue: editing?.state as string },
      { name: "description", label: "Description", type: "textarea" as const, maxLength: 5000, defaultValue: editing?.description as string },
    ],
    employers: [
      { name: "name", label: "Name", required: true, minLength: 2, maxLength: 200, defaultValue: editing?.name },
      { name: "sector", label: "Sector", maxLength: 80, defaultValue: editing?.sector as string },
      { name: "website", label: "Website", maxLength: 2083, defaultValue: editing?.website as string, hint: "Official site, starting with https://" },
      { name: "description", label: "Description", type: "textarea" as const, maxLength: 5000, defaultValue: editing?.description as string },
    ],
    "job-categories": [{ name: "name", label: "Name", required: true, minLength: 2, maxLength: 120, defaultValue: editing?.name }],
  }[kind];
  const canEdit = kind === "job-categories" ? can("jobs.publish") : can("catalogue.manage");

  async function save(v: FormValues) {
    const body = Object.fromEntries(Object.entries(v).map(([k, x]) => [k, k === "sort_order" ? Number(x || 0) : x === "" ? null : x]));
    if (kind === "employers" && body.website && !/^https:\/\//.test(String(body.website))) return toast.error("Website must start with https://"), false;
    const id = editing?.id;
    const call = {
      categories: () => (id ? api.updateCategory(id, body) : api.createCategory(body)),
      institutions: () => (id ? api.updateInstitution(id, body) : api.createInstitution(body)),
      employers: () => (id ? api.updateEmployer(id, body) : api.createEmployer(body)),
      "job-categories": () => (id ? api.updateJobCategory(id, String(body.name)) : api.createJobCategory(String(body.name))),
    }[kind] as () => Promise<unknown>;
    const r = await exec("save", call, id ? "Saved." : "Created.");
    if (r) rows.reload();
    return !!r;
  }

  return (
    <>
      {canEdit ? <div className="mb-4 flex justify-end"><Button size="sm" onClick={() => dialog.open("new")}><Plus /> Add</Button></div> : null}
      <DataTable
        caption={kind}
        rows={rows.data}
        loading={rows.loading}
        error={rows.error}
        onRetry={rows.reload}
        onRowClick={canEdit ? (r) => dialog.open(r) : undefined}
        columns={[
          { header: "Name", cell: (r) => r.name },
          { header: "Slug", cell: (r) => <Mono>{r.slug}</Mono> },
          ...(kind === "categories" ? [{ header: "Status", cell: (r: Row) => <StatusPill status={r.status as string} /> }] : []),
          ...(kind === "employers" ? [{ header: "Sector", cell: (r: Row) => (r.sector as string) ?? "—" }] : []),
          ...(kind === "institutions" ? [{ header: "State", cell: (r: Row) => (r.state as string) ?? "—" }] : []),
          ...(canEdit ? [{
            header: "", align: "right" as const, cell: (r: Row) => (
              <DeleteButton
                what={{ categories: "category", institutions: "school", employers: "employer", "job-categories": "blog topic" }[kind]}
                name={r.name}
                onDelete={() => ({ categories: api.deleteCategory, institutions: api.deleteInstitution, employers: api.deleteEmployer, "job-categories": api.deleteJobCategory }[kind])(r.id)}
                onDone={rows.reload}
                note="It can only be deleted when nothing uses it any more. If materials, posts or discount codes still use it, you'll be told which, so you can move them first."
              />
            ),
          }] : []),
        ]}
      />
      <FormDialog {...dialog.props} title={editing ? `Edit ${editing.name}` : "Add"} fields={fields} submitLabel={editing ? "Save" : "Create"} onSubmit={save} />
    </>
  );
}

