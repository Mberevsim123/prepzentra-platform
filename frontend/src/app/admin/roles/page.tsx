import type { Metadata } from "next";
import { RolesSection } from "@/features/admin/sections/system";

export const metadata: Metadata = { title: "Roles & permissions" };

export default function Page() {
  return <RolesSection />;
}
