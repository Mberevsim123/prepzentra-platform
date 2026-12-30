/** Staff client for examination practice: plans, subscriptions, the question bank and AI question writing. */
import { apiRequest } from "@/lib/api/client";
import type { ISODateTime, Page, UUID } from "@/lib/api/types";
import type { Difficulty, ExamSubscription, Letter, ReportReason } from "@/features/practice/types";
import type { ListQuery } from "./api";

const get = <T>(path: string, query?: ListQuery) => apiRequest<T>(path, { query });
const send = <T>(method: "POST" | "PUT" | "PATCH", path: string, body?: unknown) => apiRequest<T>(path, { method, body });

export interface ExamRef { id: UUID; code: string; name: string }
export interface Plan {
  id: UUID; name: string; price_kobo: number; duration_days: number; scope_kind: "ALL" | "SELECTED"; status: "DRAFT" | "APPROVED" | "ARCHIVED";
  created_at: ISODateTime; reviewed_at: ISODateTime | null; owner_approved: boolean;
}
export interface PlanInput { name: string; price_kobo: number; duration_days: number; scope_kind: "ALL" | "SELECTED"; examination_ids: UUID[] }
export interface StaffSubscription extends ExamSubscription { user_id: UUID }

export interface Coverage {
  examination_id: UUID; subject_id: UUID; body: string; subject: string; topics: number; published: number; session_size: number;
  bank_target: number; mock_seconds_per_question: number; auto_generate: boolean; ready: boolean;
}
export interface SettingInput { session_size: number; bank_target: number; mock_seconds_per_question: number; auto_generate: boolean }
export interface TopicCoverage { topic_id: UUID; name: string; outline: string; status: "ACTIVE" | "ARCHIVED"; published: number; target: number }
export interface SyllabusReference { id: UUID; examination_id: UUID; subject_id: UUID; title: string; url: string; status: "PENDING" | "READY" | "FAILED"; created_at: ISODateTime }
export interface QuestionJob {
  id: UUID; kind: "RESEARCH" | "GENERATE"; examination_id: UUID; subject_id: UUID; status: "QUEUED" | "RUNNING" | "DONE" | "FAILED";
  requested: number; discarded: number; published: number; attempts: number; cost_usd: string; error_message: string | null; created_at: ISODateTime;
}

export interface Paper { id: UUID; examination_id: UUID; subject_id: UUID; year: number; sitting: string; status: "ACTIVE" | "ARCHIVED" }
export interface Source {
  id: UUID; title: string; rights_holder: string; licence: string; source_url: string | null; attribution: string | null;
  evidence_reference: string | null; valid_until: ISODateTime | null; status: "DRAFT" | "APPROVED" | "WITHDRAWN";
}
export interface QuestionContent {
  passage: string | null; stem: string; option_a: string; option_b: string; option_c: string; option_d: string; option_e: string | null;
  correct_option: Letter; explanation: string; difficulty: Difficulty;
}
export interface QuestionVersion extends QuestionContent { id: UUID; number: number; ai_provider: string | null; ai_model: string | null; created_at: ISODateTime }
export interface QuestionValidation {
  id: UUID; version_id: UUID; method: "HUMAN" | "AI"; ai_provider: string | null; chosen_option: Letter | null; single_answer: boolean;
  explanation_correct: boolean; passed: boolean; notes: string | null; created_at: ISODateTime;
}
export interface BankQuestion {
  id: UUID; examination_id: UUID; subject_id: UUID; topic_id: UUID; origin: "PAST" | "PRACTICE"; created_with: "HUMAN" | "AI";
  paper_id: UUID | null; paper_number: number | null; source_id: UUID; status: "DRAFT" | "PUBLISHED" | "WITHDRAWN"; published_version_id: UUID | null; created_at: ISODateTime;
}
export interface BankQuestionDetail extends BankQuestion { versions: QuestionVersion[]; validations: QuestionValidation[] }
export interface QuestionReport {
  id: UUID; question_id: UUID; version_id: UUID; reason: ReportReason; details: string | null; status: "OPEN" | "UPHELD" | "DISMISSED";
  created_at: ISODateTime; resolution_note: string | null;
}

// ---- plans (subscriptions.plans.manage); subscriptions (orders.read_all to list)
export const listExaminations = async () => (await get<Page<ExamRef>>("/academic/examinations", { page_size: 100 })).items;
export const listPlans = (q: ListQuery) => get<Page<Plan>>("/admin/exam-subscription-plans", q);
export const createPlan = (b: PlanInput) => send<Plan>("POST", "/admin/exam-subscription-plans", b);
export const approvePlan = (id: string) => send<Plan>("POST", `/admin/exam-subscription-plans/${id}/approve`);
export const archivePlan = (id: string) => send<Plan>("POST", `/admin/exam-subscription-plans/${id}/archive`);
export const planScope = (id: string) => get<{ scope_kind: string; examination_ids: UUID[] }>(`/admin/exam-subscription-plans/${id}/scope`);
export const listSubscriptions = (q: ListQuery) => get<Page<StaffSubscription>>("/admin/exam-subscriptions", q);
export const revokeSubscription = (id: string, reason: string) => send<StaffSubscription>("POST", `/admin/exam-subscriptions/${id}/revoke`, { reason });

// ---- subjects and AI question writing (questions.read; changes need questions.review)
export const coverage = async () => (await get<{ items: Coverage[] }>("/admin/question-generation/coverage")).items;
export const saveSetting = (exam: string, subject: string, b: SettingInput) => send("PUT", `/admin/question-generation/subjects/${exam}/${subject}`, b);
export const topicCoverage = async (exam: string, subject: string) =>
  (await get<{ items: TopicCoverage[] }>(`/admin/question-generation/subjects/${exam}/${subject}/topics`)).items;
export const changeTopic = (exam: string, topic: string, b: { outline?: string; status?: "ACTIVE" | "ARCHIVED" }) =>
  send<void>("PATCH", `/admin/question-generation/topics/${exam}/${topic}`, b);
export const listReferences = (q: ListQuery) => get<Page<SyllabusReference>>("/admin/question-generation/references", q);
export const addReference = (b: { examination_id: string; subject_id: string; title: string; url: string; text?: string }) =>
  send<SyllabusReference>("POST", "/admin/question-generation/references", b);
export const listJobs = (q: ListQuery) => get<Page<QuestionJob>>("/admin/question-generation/jobs", q);

// ---- question bank (questions.read / questions.write / questions.review)
export const listPapers = (q: ListQuery) => get<Page<Paper>>("/admin/question-bank/papers", q);
export const createPaper = (b: { examination_id: string; subject_id: string; year: number; sitting: string }) => send<Paper>("POST", "/admin/question-bank/papers", b);
export const setPaperStatus = (id: string, status: Paper["status"]) => send<Paper>("PATCH", `/admin/question-bank/papers/${id}`, { status });
export const listSources = (q: ListQuery) => get<Page<Source>>("/admin/question-bank/sources", q);
export const createSource = (b: Record<string, unknown>) => send<Source>("POST", "/admin/question-bank/sources", b);
export const approveSource = (id: string) => send<Source>("POST", `/admin/question-bank/sources/${id}/approve`);
export const withdrawSource = (id: string, reason: string) => send<Source>("POST", `/admin/question-bank/sources/${id}/withdraw`, { reason });
export const listQuestions = (q: ListQuery) => get<Page<BankQuestion>>("/admin/question-bank/questions", q);
export const getBankQuestion = (id: string) => get<BankQuestionDetail>(`/admin/question-bank/questions/${id}`);
export const createQuestion = (b: Record<string, unknown>) => send<BankQuestion>("POST", "/admin/question-bank/questions", b);
export const addVersion = (id: string, b: QuestionContent) => send<QuestionVersion>("POST", `/admin/question-bank/questions/${id}/versions`, b);
export const validateQuestion = (id: string, b: { version: number; chosen_option: Letter; single_answer: boolean; explanation_correct: boolean; notes: string | null }) =>
  send<QuestionValidation>("POST", `/admin/question-bank/questions/${id}/validations`, b);
export const publishQuestion = (id: string, version: number) => send<BankQuestion>("POST", `/admin/question-bank/questions/${id}/publish`, { version });
export const withdrawQuestion = (id: string, reason: string) => send<BankQuestion>("POST", `/admin/question-bank/questions/${id}/withdraw`, { reason });
export const listReports = (q: ListQuery) => get<Page<QuestionReport>>("/admin/question-reports", q);
export const resolveReport = (id: string, status: "UPHELD" | "DISMISSED", note: string) => send<QuestionReport>("POST", `/admin/question-reports/${id}/resolve`, { status, note });
