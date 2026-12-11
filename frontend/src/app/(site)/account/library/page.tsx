import type { Metadata } from "next";
import { LibraryView } from "@/features/account/components/account-views";

export const metadata: Metadata = { title: "My materials" };

export default function LibraryPage() {
  return <LibraryView />;
}
