import type { Metadata } from "next";
import { ProductDetailSection } from "@/features/admin/sections/catalogue";

export const metadata: Metadata = { title: "Material" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <ProductDetailSection id={(await params).id} />;
}
