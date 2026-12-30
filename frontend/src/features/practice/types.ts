/** Mirrors backend/app/modules/practice/schemas.py and subscriptions/schemas.py. */
import type { ISODateTime, UUID } from "@/lib/api/types";

export type Letter = "A" | "B" | "C" | "D" | "E";
export type Mode = "LEARNING" | "MOCK";
export type Difficulty = "EASY" | "MEDIUM" | "HARD";

export interface CatalogueSubject {
  subject_id: UUID;
  name: string;
  session_size: number;
  mock_minutes: number;
  has_questions: boolean;
  /** Enough questions for one full session, so a mock is possible. */
  ready: boolean;
}

export interface CatalogueExam {
  examination_id: UUID;
  code: string;
  body: string;
  name: string;
  subjects: CatalogueSubject[];
}

export interface ExamAccess {
  examination_id: UUID;
  code: string;
  name: string;
  has_access: boolean;
  access_until: ISODateTime | null;
}

export interface TopicChoice {
  topic_id: UUID;
  name: string;
  available: number;
}

export interface PaperChoice {
  paper_id: UUID;
  year: number;
  sitting: string;
  available: number;
}

export interface SessionInput {
  examination_id: UUID;
  subject_id: UUID;
  mode: Mode;
  topic_ids?: UUID[];
  difficulty?: Difficulty;
  choose_from?: "ALL" | "INCORRECT" | "BOOKMARKED";
  paper_id?: UUID;
  size?: number;
}

export interface PracticeSession {
  id: UUID;
  examination_id: UUID;
  subject_id: UUID;
  mode: Mode;
  status: "ACTIVE" | "COMPLETED";
  total: number;
  deadline_at: ISODateTime | null;
  created_at: ISODateTime;
  finished_at: ISODateTime | null;
  score: number | null;
  answered: number | null;
  marked_out_of: number | null;
}

export type ItemState = "UNANSWERED" | "ANSWERED" | "CORRECT" | "INCORRECT" | "REMOVED";

export interface PracticeSessionDetail extends PracticeSession {
  server_time: ISODateTime;
  items: { position: number; state: ItemState }[];
}

export interface QuestionResult {
  correct: boolean | null;
  correct_option: Letter;
  explanation: string;
}

export interface PracticeQuestion {
  question_id: UUID;
  position: number;
  total: number;
  kind: "PAST" | "PRACTICE";
  written_with_ai: boolean;
  paper_year: number | null;
  topic: string;
  difficulty: Difficulty;
  passage: string | null;
  stem: string;
  options: { label: Letter; text: string }[];
  chosen_option: Letter | null;
  bookmarked: boolean;
  attribution: string | null;
  result: QuestionResult | null;
}

export interface AnswerResult {
  saved: boolean;
  chosen_option: Letter;
  session_completed: boolean;
  result: QuestionResult | null;
}

export interface ProgressRow {
  id: UUID;
  name: string;
  answered: number;
  correct: number;
  percent: number;
  last_answered_at: ISODateTime;
}

export interface Bookmark {
  question_id: UUID;
  topic: string;
  stem: string;
  created_at: ISODateTime;
}

export type ReportReason = "WRONG_ANSWER" | "WRONG_EXPLANATION" | "UNCLEAR" | "OFF_SYLLABUS" | "OTHER";

export interface SubscriptionOffer {
  id: UUID;
  name: string;
  price_kobo: number;
  currency: string;
  duration_days: number;
  scope_kind: "ALL" | "SELECTED";
  examinations: { id: UUID; code: string; name: string }[];
}

export interface SubscriptionQuote {
  plan_id: UUID;
  price_kobo: number;
  currency: string;
  starts_at: ISODateTime;
  ends_at: ISODateTime;
  extends_current: boolean;
}

export interface ExamSubscription {
  id: UUID;
  plan_id: UUID;
  plan_name: string;
  price_kobo: number;
  order_id: UUID;
  order_reference: string;
  state: "ACTIVE" | "UPCOMING" | "EXPIRED" | "REVOKED";
  starts_at: ISODateTime;
  ends_at: ISODateTime;
  revoked_at: ISODateTime | null;
}
