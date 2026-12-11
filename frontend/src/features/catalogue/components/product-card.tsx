import { ArrowRight, Building2, Eye, FileText, School } from "lucide-react";
import Link from "next/link";
import { Price } from "@/components/shared";
import { Badge, Card } from "@/components/ui/primitives";
import type { Product } from "@/lib/api/types";
import { formatDate } from "@/lib/utils";
import { productImageUrl } from "../api";

const RECENT_DAYS = 30;

export function isRecentlyUpdated(p: Product): boolean {
  return !!p.published_at && Date.now() - new Date(p.published_at).getTime() < RECENT_DAYS * 86_400_000;
}

/** Cover tile generated from the product's own data (no stock imagery, no third-party logos). */
export function ProductCover({ product, className }: { product: Product; className?: string }) {
  const isNursing = product.category?.slug === "school-of-nursing";
  const owner = product.institution?.name ?? product.employer?.name ?? product.category?.name ?? "PrepZentra";
  const image = productImageUrl(product);
  if (image) {
    return (
      <div className={`relative aspect-[4/3] overflow-hidden rounded-md bg-slate-100 ${className ?? ""}`} aria-hidden>
        {/* Plain <img>: covers are served by the API origin, sized by the backend. */}
        <img src={image} alt="" loading="lazy" decoding="async" className="size-full object-cover" />
      </div>
    );
  }
  return (
    <div
      className={`relative flex aspect-[4/3] flex-col justify-between overflow-hidden rounded-md p-4 ${
        isNursing ? "bg-emerald-900" : "bg-navy-900"
      } ${className ?? ""}`}
      aria-hidden
    >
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
  );
}

export function ProductCard({ product }: { product: Product }) {
  return (
    <Card className="group relative flex h-full w-full flex-col p-3 transition-shadow hover:shadow-raised">
      <ProductCover product={product} />
      <div className="flex flex-1 flex-col px-1 pb-1 pt-4">
        {/* Fixed-height rows (badges, 2-line title, 1-line meta) keep every card in a grid identical. */}
        <div className="flex h-6 flex-wrap gap-1.5 overflow-hidden">
          {isRecentlyUpdated(product) ? <Badge tone="success">Recently updated</Badge> : null}
          {product.previews.length ? (
            <Badge tone="navy">
              <Eye className="size-3" aria-hidden /> Free preview
            </Badge>
          ) : null}
        </div>
        <h3 className="mt-2.5 line-clamp-2 min-h-[2lh] text-[15px] font-semibold leading-snug text-navy-950">
          {/* Whole card is clickable through this link (stretched), keeping one tab stop per card. */}
          <Link href={`/materials/${product.slug}`} className="after:absolute after:inset-0 after:rounded-lg">
            {product.title}
          </Link>
        </h3>
        <p className="mt-1.5 truncate text-sm text-slate-600">
          {product.page_count ? `${product.page_count} pages · ` : ""}Updated {formatDate(product.published_at)}
        </p>
        <div className="mt-auto flex items-center justify-between pt-4">
          <Price kobo={product.price_kobo} className="text-lg" />
          {/* Visual cue only: the title link above already makes the whole card clickable. */}
          <span aria-hidden className="flex size-8 shrink-0 items-center justify-center rounded-full bg-sun-400 text-navy-950 shadow-sm transition-colors group-hover:bg-sun-500">
            <ArrowRight className="size-4 transition-transform group-hover:translate-x-0.5" strokeWidth={2.5} />
          </span>
        </div>
      </div>
    </Card>
  );
}

export function ProductGrid({ products }: { products: Product[] }) {
  return (
    <ul className="grid auto-rows-fr grid-cols-1 gap-5 sm:grid-cols-2 lg:grid-cols-3 xl:grid-cols-4">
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
