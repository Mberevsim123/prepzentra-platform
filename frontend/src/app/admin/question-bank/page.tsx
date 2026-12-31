import type { Metadata } from "next";
import { QuestionBankSection } from "@/features/admin/sections/question-bank";

export const metadata: Metadata = { title: "Question bank" };

export default function QuestionBankPage() {
  return <QuestionBankSection />;
}
