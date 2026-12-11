import type { Metadata } from "next";
import { AssistantPanel } from "@/features/account/components/assistant";
import { SupportHistoryView } from "@/features/account/components/settings-views";

export const metadata: Metadata = { title: "Help & AI assistant" };

export default function Page() {
  return (
    <>
      <AssistantPanel />
      <SupportHistoryView />
    </>
  );
}
