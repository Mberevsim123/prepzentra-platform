import type { SearchParams } from "@/features/catalogue/components/catalogue-browser";
import { ExamSection, examMetadata } from "@/features/practice/components/exam-section";

export const metadata = examMetadata("jamb");

export default async function Page({ searchParams }: { searchParams: Promise<SearchParams> }) {
  return <ExamSection slug="jamb" searchParams={await searchParams} />;
}
