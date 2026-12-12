import type { Metadata } from "next";
import { StudyPackEditor } from "@/features/admin/sections/study-pack-editor";

export const metadata: Metadata = { title: "New study pack" };

export default function Page() {
  return <StudyPackEditor />;
}
