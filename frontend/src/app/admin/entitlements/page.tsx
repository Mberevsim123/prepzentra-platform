import type { Metadata } from "next";
import { EntitlementsSection } from "@/features/admin/sections/people";

export const metadata: Metadata = { title: "Entitlements" };

export default function Page() {
  return <EntitlementsSection />;
}
