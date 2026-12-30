/**
 * Examination practice and subscriptions. The server chooses the questions, keeps the time, marks the answers and
 * decides who has access; the screens only show what it returns.
 */

import { apiRequest } from "@/lib/api/client";
import type { Order, Page } from "@/lib/api/types";
import type {
  AnswerResult,
  Bookmark,
  CatalogueExam,
  ExamAccess,
  ExamSubscription,
  Letter,
  PaperChoice,
  PracticeQuestion,
  PracticeSession,
  PracticeSessionDetail,
  ProgressRow,
  ReportReason,
  SessionInput,
  SubscriptionOffer,
  SubscriptionQuote,
  TopicChoice,
} from "./types";

// ---- public
export const getCatalogue = (): Promise<CatalogueExam[]> => apiRequest("/practice/catalogue", { next: { revalidate: 60 } });
export const listOffers = (): Promise<SubscriptionOffer[]> => apiRequest("/exam-subscription-plans", { next: { revalidate: 60 } });

// ---- subscription
export const examAccess = (): Promise<ExamAccess[]> => apiRequest("/me/exam-access");
export const mySubscriptions = async (): Promise<ExamSubscription[]> =>
  (await apiRequest<Page<ExamSubscription>>("/me/exam-subscriptions", { query: { page_size: 50 } })).items;
export const quotePlan = (planId: string): Promise<SubscriptionQuote> =>
  apiRequest("/me/exam-subscriptions/quote", { query: { plan_id: planId } });
/** Creates the order only. Payment and activation follow the ordinary, server-verified payment flow. */
export const orderPlan = (planId: string, expectedPriceKobo: number, idempotencyKey: string): Promise<Order> =>
  apiRequest("/exam-subscriptions/checkout", {
    method: "POST",
    idempotencyKey,
    body: { plan_id: planId, expected_price_kobo: expectedPriceKobo },
  });

// ---- practice
export const subjectChoices = (examId: string, subjectId: string): Promise<{ topics: TopicChoice[]; papers: PaperChoice[] }> =>
  apiRequest(`/practice/examinations/${examId}/subjects/${subjectId}`);
export const startSession = (input: SessionInput): Promise<PracticeSessionDetail> =>
  apiRequest("/practice/sessions", { method: "POST", body: input });
export const listSessions = (query: { examination_id?: string; status?: "ACTIVE" | "COMPLETED"; page?: number; page_size?: number }) =>
  apiRequest<Page<PracticeSession>>("/practice/sessions", { query });
export const getSession = (id: string): Promise<PracticeSessionDetail> => apiRequest(`/practice/sessions/${id}`);
export const finishSession = (id: string): Promise<PracticeSessionDetail> =>
  apiRequest(`/practice/sessions/${id}/finish`, { method: "POST" });
export const getQuestion = (sessionId: string, position: number): Promise<PracticeQuestion> =>
  apiRequest(`/practice/sessions/${sessionId}/questions/${position}`);
export const sendAnswer = (sessionId: string, position: number, option: Letter): Promise<AnswerResult> =>
  apiRequest(`/practice/sessions/${sessionId}/questions/${position}/answer`, { method: "PUT", body: { option } });

export const subjectProgress = async (examId: string): Promise<ProgressRow[]> =>
  (await apiRequest<{ subjects: ProgressRow[] }>(`/practice/progress/${examId}`)).subjects;
export const topicProgress = async (examId: string, subjectId: string): Promise<ProgressRow[]> =>
  (await apiRequest<{ topics: ProgressRow[] }>(`/practice/progress/${examId}/${subjectId}`)).topics;

export const listBookmarks = (examId: string, subjectId: string, page = 1): Promise<Page<Bookmark>> =>
  apiRequest("/practice/bookmarks", { query: { examination_id: examId, subject_id: subjectId, page, page_size: 20 } });
export const setBookmark = (questionId: string, on: boolean): Promise<void> =>
  apiRequest(`/practice/bookmarks/${questionId}`, { method: on ? "PUT" : "DELETE" });
export const reportQuestion = (questionId: string, reason: ReportReason, details?: string): Promise<{ status: string }> =>
  apiRequest(`/practice/questions/${questionId}/reports`, { method: "POST", body: { reason, details: details || null } });
