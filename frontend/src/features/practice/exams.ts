/** The three examination sections. One set of pages serves them all; only these words differ. */
export const EXAMS = {
  jamb: {
    body: "JAMB",
    label: "JAMB",
    eyebrow: "JAMB UTME",
    title: "JAMB UTME practice and past questions",
    description: "Practise JAMB UTME subjects online, one question at a time, with every answer explained. Take a timed mock when you are ready.",
    category: "jamb",
  },
  waec: {
    body: "WAEC",
    label: "WAEC",
    eyebrow: "WAEC WASSCE",
    title: "WAEC WASSCE practice and past questions",
    description: "Practise WASSCE objective questions online, one at a time, with every answer explained. Take a timed mock when you are ready.",
    category: "waec",
  },
  neco: {
    body: "NECO",
    label: "NECO",
    eyebrow: "NECO SSCE",
    title: "NECO SSCE practice and past questions",
    description: "Practise NECO SSCE objective questions online, one at a time, with every answer explained. Take a timed mock when you are ready.",
    category: "neco",
  },
} as const;

export type ExamSlug = keyof typeof EXAMS;

export const PLANS_PATH = "/practice/plans";
export const setupPath = (examId: string, subjectId: string) => `/practice/subjects/${examId}/${subjectId}`;
export const sessionPath = (id: string) => `/practice/sessions/${id}`;
export const examPath = (body: string) => `/${body.toLowerCase()}`;
