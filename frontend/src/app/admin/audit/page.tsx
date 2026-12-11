import type { Metadata } from "next";
import { AuditSection } from "@/features/admin/sections/system";

export const metadata: Metadata = { title: "Audit log" };

export default function Page() {
  return <AuditSection />;
}
