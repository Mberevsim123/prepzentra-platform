import type { Metadata } from "next";
import { AgentTaskSection } from "@/features/admin/sections/agents";

export const metadata: Metadata = { title: "Agent task" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <AgentTaskSection id={(await params).id} />;
}
