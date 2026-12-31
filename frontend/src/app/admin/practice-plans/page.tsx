import type { Metadata } from "next";
import { PracticePlansSection } from "@/features/admin/sections/practice-plans";

export const metadata: Metadata = { title: "Practice plans" };

export default function PracticePlansPage() {
  return <PracticePlansSection />;
}
