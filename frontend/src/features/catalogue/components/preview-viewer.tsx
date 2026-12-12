"use client";

import { Eye, Lock } from "lucide-react";
import * as React from "react";
import { Button } from "@/components/ui/button";
import { Modal } from "@/components/ui/overlays";
import { previewPageUrl } from "../api";

/**
 * "Preview pages": opens the free sample pages inside the site as watermarked images. There is no PDF and no
 * download option; only the sample pages are ever sent, so the full material stays behind payment.
 */
export function PreviewViewer({ slug, previewId, title, pages, firstPage, totalPages, buy }: {
  slug: string;
  previewId: string;
  title: string;
  pages: number;
  firstPage: number;
  totalPages?: number | null;
  buy: React.ReactNode;
}) {
  const [open, setOpen] = React.useState(false);
  const lastPage = firstPage + pages - 1;
  const block = (e: React.SyntheticEvent) => e.preventDefault();
  return (
    <>
      <Button type="button" variant="outline" size="sm" onClick={() => setOpen(true)}>
        <Eye /> Preview pages
      </Button>
      <Modal open={open} onOpenChange={setOpen} title={title} className="max-w-3xl"
        description={`Pages ${firstPage}${pages > 1 ? `–${lastPage}` : ""}${totalPages ? ` of ${totalPages}` : ""} · free sample, view only`}>
        <div className="-mx-6 max-h-[62dvh] space-y-4 overflow-y-auto bg-slate-100 px-4 py-4 sm:px-6" onContextMenu={block}>
          {Array.from({ length: pages }, (_, i) => (
            // eslint-disable-next-line @next/next/no-img-element -- served (and watermarked) by the API
            <img
              key={i}
              src={previewPageUrl(slug, previewId, i + 1)}
              alt={`Preview page ${firstPage + i}`}
              loading={i === 0 ? "eager" : "lazy"}
              decoding="async"
              draggable={false}
              onDragStart={block}
              className="mx-auto block w-full max-w-2xl select-none rounded-sm bg-white shadow-sm"
              style={{ aspectRatio: "1 / 1.414" }}
            />
          ))}
        </div>
        <div className="mt-5 flex flex-col gap-3 sm:flex-row sm:items-center sm:justify-between">
          <p className="flex items-center gap-2 text-sm text-slate-600">
            <Lock className="size-4 shrink-0 text-navy-700" aria-hidden /> Buy to get the full PDF{totalPages ? ` (${totalPages} pages)` : ""}.
          </p>
          <div className="sm:w-56">{buy}</div>
        </div>
      </Modal>
    </>
  );
}
