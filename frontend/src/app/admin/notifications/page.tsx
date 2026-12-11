import type { Metadata } from "next";
import { NotificationsSection } from "@/features/admin/sections/people";

export const metadata: Metadata = { title: "Email log" };

export default function Page() {
  return <NotificationsSection />;
}
