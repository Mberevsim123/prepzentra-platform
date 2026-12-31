import type { Metadata } from "next";
import { MyPracticeView } from "@/features/practice/components/my-practice-view";

export const metadata: Metadata = { title: "My practice" };

export default function PracticePage() {
  return <MyPracticeView />;
}
