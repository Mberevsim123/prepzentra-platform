import type { Metadata } from "next";
import { StudyPackEditor } from "@/features/admin/sections/study-pack-editor";

export const metadata: Metadata = { title: "Edit study pack" };

export default async function Page({ params }: { params: Promise<{ id: string }> }) {
  return <StudyPackEditor id={(await params).id} />;
}
