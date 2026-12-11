import type { Metadata } from "next";
import { WebhooksSection } from "@/features/admin/sections/finance";

export const metadata: Metadata = { title: "Webhook events" };

export default function Page() {
  return <WebhooksSection />;
}
