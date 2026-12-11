import type { Metadata } from "next";
import { MaterialEditor } from "@/features/admin/sections/material-editor";

export const metadata: Metadata = { title: "Add new material" };

export default function Page() {
  return <MaterialEditor />;
}
