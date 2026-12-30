import type { SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { ExamSection, examMetadata } from "@/features/practice/components/exam-section";

export const metadata = examMetadata("waec");

export default async function Page({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return <ExamSection slug="waec" searchParams={await searchParams} />;
}
