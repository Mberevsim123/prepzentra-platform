"use client";

import { Copy, ExternalLink, FileText, Image as ImageIcon, Images, Loader2, Shapes, TextQuote } from "lucide-react";
import Link from "next/link";
import * as React from "react";
import { toast } from "sonner";
import { EmptyState } from "@/components/shared";
import { Button } from "@/components/ui/button";
import { Alert } from "@/components/ui/primitives";
import { SITE_LOGOS } from "@/lib/exam-bodies";
import { cn, formatDateTime } from "@/lib/utils";
import * as api from "../api";
import { AdminHeader, Pager, SearchBox, StatusPill, useList } from "../components/kit";

type Tab = "" | api.MediaKind | "logos";

const KIND_LABEL: Record<api.MediaKind, string> = { cover: "Cover image", pdf: "PDF", preview: "Free preview" };

function bytes(n: number | null): string | null {
  if (n == null) return null;
  if (n < 1024) return `${n} B`;
  if (n < 1024 * 1024) return `${(n / 1024).toFixed(0)} KB`;
  return `${(n / 1024 / 1024).toFixed(1)} MB`;
}

async function copy(text: string) {
  try {
    await navigator.clipboard.writeText(new URL(text, window.location.origin).toString());
    toast.success("Link copied.");
  } catch {
    toast.error("Could not copy the link.");
  }
}

/** Thumbnail: the real image for covers and logos, a document tile for PDFs and previews. */
function Thumb({ item }: { item: api.MediaItem }) {
  if (item.kind === "cover" && item.url) {
    return (
      <div className="relative aspect-[5/7] overflow-hidden rounded-md bg-slate-100">
        <img src={api.mediaUrl(item.url)} alt="" loading="lazy" className="absolute inset-0 size-full scale-110 object-cover opacity-70 blur-lg" />
        <img src={api.mediaUrl(item.url)} alt="" loading="lazy" className="relative size-full object-contain" />
      </div>
    );
  }
  const Icon = item.kind === "pdf" ? FileText : TextQuote;
  return (
    <div className={cn("flex aspect-[5/7] flex-col items-center justify-center gap-2 rounded-md",
      item.kind === "pdf" ? "bg-red-50 text-red-700" : "bg-sky-50 text-sky-700")}>
      <Icon className="size-10" strokeWidth={1.5} aria-hidden />
      <span className="text-xs font-semibold uppercase tracking-wide">{item.kind === "pdf" ? "PDF" : "Preview"}</span>
      {item.page_count ? <span className="text-[11px] text-slate-600">{item.page_count} pages</span> : null}
    </div>
  );
}

function MediaCard({ item }: { item: api.MediaItem }) {
  const meta = [KIND_LABEL[item.kind], bytes(item.size_bytes), item.content_type?.replace("image/", "").replace("application/", "").toUpperCase()]
    .filter(Boolean).join(" · ");
  return (
    <li className="flex flex-col overflow-hidden rounded-xl border border-border bg-white shadow-sm">
      <div className="p-3 pb-0"><Thumb item={item} /></div>
      <div className="flex flex-1 flex-col gap-1 p-3">
        <p className="line-clamp-2 text-sm font-semibold leading-snug text-navy-950" title={item.name}>{item.name}</p>
        <p className="truncate text-xs text-slate-500">{meta}</p>
        <Link href={`/admin/products/${item.product_id}`} className="truncate text-xs font-medium text-primary hover:underline" title={item.product_title}>
          {item.product_title}
        </Link>
        <div className="mt-1 flex flex-wrap items-center gap-1.5">
          <StatusPill status={item.status} />
          <span className="text-[11px] text-slate-500">{formatDateTime(item.created_at)}</span>
        </div>
        <div className="mt-auto flex gap-1.5 pt-2">
          {item.url ? (
            <>
              <Button asChild size="sm" variant="outline" className="flex-1">
                <a href={api.mediaUrl(item.url)} target="_blank" rel="noreferrer"><ExternalLink /> Open</a>
              </Button>
              <Button type="button" size="sm" variant="ghost" aria-label={`Copy link to ${item.name}`} onClick={() => void copy(api.mediaUrl(item.url!))}>
                <Copy />
              </Button>
            </>
          ) : (
            <p className="text-[11px] text-slate-500">{item.kind === "preview" ? "Text excerpt or not public yet" : "Available once the scan finishes"}</p>
          )}
        </div>
      </div>
    </li>
  );
}

function LogoGrid({ q }: { q: string }) {
  const logos = SITE_LOGOS.filter((l) => !q || l.name.toLowerCase().includes(q.toLowerCase()));
  if (!logos.length) return <EmptyState icon={Shapes} title="No logos match" description="Try another name." />;
  return (
    <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-5 xl:grid-cols-6">
      {logos.map((l) => (
        <li key={l.src} className="flex flex-col overflow-hidden rounded-xl border border-border bg-white shadow-sm">
          <div className="flex h-28 items-center justify-center p-4"><img src={l.src} alt="" className="max-h-full max-w-full object-contain" /></div>
          <div className="flex items-center justify-between gap-2 border-t border-border p-3">
            <div className="min-w-0">
              <p className="truncate text-sm font-semibold text-navy-950">{l.name}</p>
              <p className="truncate text-[11px] text-slate-500">{l.src.split("/").pop()}</p>
            </div>
            <Button type="button" size="sm" variant="ghost" aria-label={`Copy link to ${l.name}`} onClick={() => void copy(l.src)}><Copy /></Button>
          </div>
        </li>
      ))}
    </ul>
  );
}

export function MediaLibrarySection() {
  const [tab, setTab] = React.useState<Tab>("");
  const list = useList((q) => api.listMedia(q), { q: "", kind: "" }, 24);
  const summary = (list.data as api.MediaPage | null)?.summary;
  const total = summary ? summary.covers + summary.pdfs + summary.previews : null;

  const tabs: { value: Tab; label: string; icon: React.ComponentType<{ className?: string }>; count: number | null }[] = [
    { value: "", label: "All media", icon: Images, count: total },
    { value: "cover", label: "Cover images", icon: ImageIcon, count: summary?.covers ?? null },
    { value: "pdf", label: "PDFs", icon: FileText, count: summary?.pdfs ?? null },
    { value: "preview", label: "Free previews", icon: TextQuote, count: summary?.previews ?? null },
    { value: "logos", label: "Site logos", icon: Shapes, count: SITE_LOGOS.length },
  ];
  const choose = (t: Tab) => {
    setTab(t);
    if (t !== "logos") list.setFilter("kind", t);
  };

  return (
    <div>
      <AdminHeader
        title="Media library"
        description="Every cover image, PDF version and free preview stored on PrepZentra, plus the exam-body logos used on the site. Upload or replace media from the material it belongs to."
      />

      <div className="mb-4 flex flex-wrap gap-2" role="tablist" aria-label="Media type">
        {tabs.map(({ value, label, icon: Icon, count }) => (
          <button
            key={label}
            type="button"
            role="tab"
            aria-selected={tab === value}
            onClick={() => choose(value)}
            className={cn("inline-flex items-center gap-2 rounded-full border px-3.5 py-1.5 text-sm font-medium transition",
              tab === value ? "border-primary bg-primary text-white" : "border-border bg-white text-slate-700 hover:border-primary/40")}
          >
            <Icon className="size-4" aria-hidden /> {label}
            {count != null ? <span className={cn("rounded-full px-1.5 text-xs tabular-nums", tab === value ? "bg-white/20" : "bg-slate-100")}>{count}</span> : null}
          </button>
        ))}
      </div>

      <div className="mb-5">
        <SearchBox value={list.filters.q} onChange={(v) => list.setFilter("q", v)} placeholder="Search by file or material name" label="Search media" />
      </div>

      {tab === "logos" ? (
        <LogoGrid q={list.filters.q} />
      ) : list.error ? (
        <Alert tone="danger">Couldn&apos;t load the media library.</Alert>
      ) : !list.data ? (
        <p className="flex items-center gap-2 text-sm text-slate-600"><Loader2 className="size-4 animate-spin" /> Loading media…</p>
      ) : list.data.items.length === 0 ? (
        <EmptyState icon={Images} title="No media here yet" description="Covers, PDFs and previews appear here as soon as they are uploaded to a material." />
      ) : (
        <>
          <ul className="grid grid-cols-2 gap-4 sm:grid-cols-3 lg:grid-cols-4 xl:grid-cols-6">
            {list.data.items.map((item) => <MediaCard key={item.id} item={item} />)}
          </ul>
          <div className="mt-6">
            <Pager page={list.page} pageSize={list.pageSize} total={list.data.total} onPage={list.setPage} />
          </div>
        </>
      )}
    </div>
  );
}
