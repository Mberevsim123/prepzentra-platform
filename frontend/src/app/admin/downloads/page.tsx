import type { Metadata } from "next";
import { DownloadsSection } from "@/features/admin/sections/people";

export const metadata: Metadata = { title: "Download log" };

export default function Page() {
  return <DownloadsSection />;
}
