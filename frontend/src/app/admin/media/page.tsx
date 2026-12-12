import type { Metadata } from "next";
import { MediaLibrarySection } from "@/features/admin/sections/media";

export const metadata: Metadata = { title: "Media library" };

export default function Page() {
  return <MediaLibrarySection />;
}
