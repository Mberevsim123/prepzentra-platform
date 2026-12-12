import type * as React from "react";
import { ArrowRight, Building2, Eye, FileText, School } from "lucide-react";
import Link from "next/link";
import { Price } from "@/components/shared";
import { Badge } from "@/components/ui/primitives";
import type { Product } from "@/lib/api/types";
import { formatDate } from "@/lib/utils";
import { COVER_WIDTHS, productImageUrl } from "../api";

const RECENT_DAYS = 30;

export function isRecentlyUpdated(p: Product): boolean {
  return !!p.published_at && Date.now() - new Date(p.published_at).getTime() < RECENT_DAYS * 86_400_000;
}

/** Cover tile generated from the product's own data (no stock imagery, no third-party logos). */
/**
 * 3D book mockup (5:7, the proportion of a printed study book): the cover turned slightly to the right with the
 * spine visible on the left, a page block and a floor shadow, like a bookshop listing. Uploaded images are shown
 * whole, never cropped: an image that is not already portrait sits on a soft blurred copy of itself.
 */
function BookShell({ className, children }: { className?: string; children: React.ReactNode }) {
  return (
    <div className={`book3d ${className ?? ""}`} aria-hidden>
      <div className="book3d__shadow" />
      <div className="book3d__body">
        <div className="book3d__pages" />
        <div className="book3d__front">{children}</div>
      </div>
    </div>
  );
}

export function ProductCover({ product, className, eager = false }: { product: Product; className?: string; eager?: boolean }) {
  const isNursing = product.category?.slug === "school-of-nursing";
  const owner = product.institution?.name ?? product.employer?.name ?? product.category?.name ?? "PrepZentra";
  const image = productImageUrl(product, 480);
  if (image) {
    // Small WebP copies at the size each screen needs (covers display at most ~16rem wide), never the original.
    const srcSet = COVER_WIDTHS.map((w) => `${productImageUrl(product, w)} ${w}w`).join(", ");
    return (
      <BookShell className={className}>
        {/* Plain <img>: covers are served (and resized) by the API origin. The blurred fill only needs the tiny copy. */}
        <img src={productImageUrl(product, 240) ?? image} alt="" loading={eager ? "eager" : "lazy"} decoding="async"
          className="absolute inset-0 size-full scale-110 object-cover opacity-80 blur-xl" />
        <img src={image} srcSet={srcSet} sizes="(max-width: 640px) 45vw, 256px" alt="" decoding="async"
          loading={eager ? "eager" : "lazy"} fetchPriority={eager ? "high" : "auto"}
          className="relative size-full object-contain" />
      </BookShell>
    );
  }
  return (
    <BookShell className={className}>
      <div className={`flex size-full flex-col justify-between p-4 pl-5 ${isNursing ? "bg-emerald-900" : "bg-navy-900"}`}>
        <div className="flex items-center gap-2 text-xs font-semibold uppercase tracking-wide text-white/80">
          {isNursing ? <School className="size-4" /> : <Building2 className="size-4" />}
          {product.exam_type ?? product.category?.name}
        </div>
        <div>
          <p className="line-clamp-2 text-lg font-bold leading-snug text-white">{owner}</p>
          <p className="mt-1 text-xs text-white/70">{product.exam_year ? `${product.exam_year} edition` : "Current edition"}</p>
        </div>
        <FileText className="absolute -bottom-3 -right-3 size-24 text-white/[0.07]" />
      </div>
    </BookShell>
  );
}

export function ProductCard({ product }: { product: Product }) {
  // Borderless bookshop tile. Only the arrow opens the material (one link, one tab stop, a clear target).
  return (
    <article className="flex h-full w-full flex-col">
      <ProductCover product={product} />
      <div className="flex flex-1 flex-col pt-3">
        {/* Fixed-height rows (badges, 2-line title, 1-line meta) keep every tile in a grid identical. */}
        <div className="flex h-6 flex-wrap gap-1.5 overflow-hidden">
          {product.available === false ? <Badge tone="warning">PDF coming soon</Badge> : null}
          {isRecentlyUpdated(product) ? <Badge tone="success">Recently updated</Badge> : null}
          {product.previews.length ? (
            <Badge tone="navy">
              <Eye className="size-3" aria-hidden /> Free preview
            </Badge>
          ) : null}
        </div>
        <p className="mt-1.5 truncate text-xs text-slate-500">{product.category?.name ?? product.exam_type ?? "Study material"}</p>
        <h3 className="mt-0.5 line-clamp-2 min-h-[2lh] text-sm font-semibold leading-snug text-navy-950">{product.title}</h3>
        <p className="mt-1 truncate text-xs text-slate-600">
          {product.page_count ? `${product.page_count} pages · ` : ""}Updated {formatDate(product.published_at)}
        </p>
        <div className="mt-auto flex items-center justify-between gap-2 pt-3">
          <Price kobo={product.price_kobo} className="text-base" />
          <Link
            href={`/materials/${product.slug}`}
            aria-label={`View details: ${product.title}`}
            title="View details"
            className="group/arrow flex size-9 shrink-0 items-center justify-center rounded-full bg-sun-400 text-navy-950 shadow-sm transition-colors hover:bg-sun-500 focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring focus-visible:ring-offset-2"
          >
            <ArrowRight className="size-4 transition-transform group-hover/arrow:translate-x-0.5" strokeWidth={2.5} aria-hidden />
          </Link>
        </div>
      </div>
    </article>
  );
}

export function ProductGrid({ products }: { products: Product[] }) {
  return (
    <ul className="product-grid">
      {products.map((p) => (
        <li key={p.id} className="flex">
          <div className="flex w-full">
            <ProductCard product={p} />
          </div>
        </li>
      ))}
    </ul>
  );
}
