import type { SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { ExamSection, examMetadata } from "@/features/practice/components/exam-section";

export const metadata = examMetadata("neco");

export default async function Page({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return <ExamSection slug="neco" searchParams={await searchParams} />;
}
