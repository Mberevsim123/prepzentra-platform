import type { Metadata } from "next";
import { AgentsSection } from "@/features/admin/sections/agents";

export const metadata: Metadata = { title: "AI agents" };

export default function Page() {
  return <AgentsSection />;
}
