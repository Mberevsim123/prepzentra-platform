import type { Metadata } from "next";
import { ProductsSection } from "@/features/admin/sections/catalogue";

export const metadata: Metadata = { title: "Materials" };

export default function Page() {
  return <ProductsSection />;
}
