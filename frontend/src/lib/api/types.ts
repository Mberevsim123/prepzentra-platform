/**
 * Types mirroring the FastAPI contract (docs/api/openapi.json). Money is always integer kobo; the frontend only
 * formats it. Totals, discounts and payment outcomes are computed and authorised by the backend.
 */

export type UUID = string;
export type ISODateTime = string;

export interface Page<T> {
  items: T[];
  page: number;
  page_size: number;
  total: number;
}

export interface Ref {
  id: UUID;
  name: string;
  slug: string;
}

export interface Category {
  id: UUID;
  name: string;
  slug: string;
  description: string | null;
  parent_id: UUID | null;
  sort_order: number;
  status: string;
}

export interface Institution {
  id: UUID;
  name: string;
  short_name: string | null;
  slug: string;
  state: string | null;
  description: string | null;
}

export interface Employer {
  id: UUID;
  name: string;
  slug: string;
  sector: string | null;
  website: string | null;
  description: string | null;
}

export interface Preview {
  id: UUID;
  title: string;
  excerpt: string | null;
  page_from: number | null;
  page_to: number | null;
  has_file: boolean;
  status: string;
}

export interface Product {
  id: UUID;
  /** Whether the material can be ordered; the PDF may still be in preparation. */
  available?: boolean;
  file_ready?: boolean;
  slug: string;
  title: string;
  summary: string | null;
  description: string | null;
  price_kobo: number;
  currency: string;
  exam_type: string | null;
  exam_year: number | null;
  page_count: number | null;
  image_url: string | null;
  published_at: ISODateTime | null;
  updated_at: ISODateTime;
  category: Ref | null;
  institution: Ref | null;
  employer: Ref | null;
  previews: Preview[];
  product_type?: ProductType;
  highlights?: string[];
  exam_overview?: ExamOverview;
  faqs?: FaqItem[];
  tags?: string[];
  also_categories?: Ref[];
  job_level?: string | null;
  requirements?: string | null;
  seo_title?: string | null;
  meta_description?: string | null;
  focus_keyword?: string | null;
  canonical_url?: string | null;
  noindex?: boolean;
}

export type ProductType = "study_pack" | "past_questions" | "practice_test" | "study_guide" | "bundle";
export interface KeyStat { label: string; value: string }
export interface ExamOverview { intro?: string | null; stats?: KeyStat[]; question_types?: string[] }
export interface FaqItem { question: string; answer: string }

export type ProductSort = "-published_at" | "published_at" | "-updated_at" | "updated_at" | "price_kobo" | "-price_kobo" | "title" | "-title" | "relevance";

export interface ProductQuery {
  q?: string;
  category?: string;
  institution?: string;
  employer?: string;
  exam_type?: string;
  min_price_kobo?: number;
  max_price_kobo?: number;
  sort?: ProductSort;
  page?: number;
  page_size?: number;
}

export interface Job {
  id: UUID;
  slug: string;
  title: string;
  summary: string | null;
  description: string | null;
  eligibility: string | null;
  application_instructions: string | null;
  external_application_url: string | null;
  application_deadline: ISODateTime | null;
  employment_type: string | null;
  location: string | null;
  state: string | null;
  is_expired: boolean;
  published_at: ISODateTime | null;
  category: Ref | null;
  employer: Ref | null;
}

export type EmploymentType = "FULL_TIME" | "PART_TIME" | "CONTRACT" | "INTERNSHIP" | "NYSC" | "GRADUATE_TRAINEE" | "VOLUNTEER";

export interface JobQuery {
  q?: string;
  employer?: string;
  sort?: "published_at" | "-published_at" | "application_deadline" | "-application_deadline" | "title";
  category?: string;
  state?: string;
  employment_type?: string;
  include_expired?: boolean;
  page?: number;
  page_size?: number;
}

export interface CartItem {
  id: UUID;
  product_id: UUID;
  slug: string;
  title: string;
  unit_price_kobo: number;
  discount_kobo: number;
  available: boolean;
  file_ready: boolean;
  saved_for_later: boolean;
}

export interface Cart {
  id: UUID;
  currency: string;
  items: CartItem[];
  subtotal_kobo: number;
  discount_kobo: number;
  total_kobo: number;
  discount_code: string | null;
  discount_error: string | null;
}

export type OrderStatus =
  | "PENDING_PAYMENT"
  | "PAID"
  | "CANCELLED"
  | "EXPIRED"
  | "PARTIALLY_REFUNDED"
  | "REFUNDED";

export interface OrderItem {
  id: UUID;
  product_id: UUID;
  file_version_id: UUID | null;
  product_title_snapshot: string;
  product_slug_snapshot: string;
  unit_price_kobo: number;
  discount_kobo: number;
}

export interface Order {
  id: UUID;
  sale_kind: "DIGITAL_PRODUCT" | "EXAM_SUBSCRIPTION";
  order_reference: string;
  status: OrderStatus;
  currency: string;
  subtotal_kobo: number;
  discount_kobo: number;
  total_kobo: number;
  discount_code_snapshot: string | null;
  created_at: ISODateTime;
  expires_at: ISODateTime;
  paid_at: ISODateTime | null;
  /** Empty for a subscription, which is described by `subscription` instead. */
  items: OrderItem[];
  subscription: { plan_id: UUID; plan_name_snapshot: string; price_kobo: number; duration_days: number } | null;
}

export type PaymentStatus =
  | "INITIATED"
  | "PENDING"
  | "UNKNOWN"
  | "SUCCEEDED"
  | "FAILED"
  | "ABANDONED"
  | "CANCELLED"
  | "PARTIALLY_REFUNDED"
  | "REFUNDED";

export interface Payment {
  id: UUID;
  order_id: UUID;
  /** Reference sent to Paystack (the same 8 digits as `short_ref` for payments made since short IDs began). */
  reference: string;
  /** The 8-digit payment ID shown to people. */
  short_ref: string;
  status: PaymentStatus;
  amount_kobo: number;
  currency: string;
  attempt_number: number;
  authorization_url: string | null;
  access_code: string | null;
  failure_reason: string | null;
  paid_at: ISODateTime | null;
  verified_at: ISODateTime | null;
  refunded_kobo: number;
}

export interface Entitlement {
  id: UUID;
  order_id: UUID;
  order_reference: string;
  product_id: UUID;
  slug: string;
  title: string;
  status: string;
  ready: boolean;
  file_version: number | null;
  download_limit: number;
  downloads_used: number;
  downloads_remaining: number;
  created_at: ISODateTime;
}

export interface DownloadGrant {
  token: string;
  redeem_url: string;
  method: string;
  expires_at: ISODateTime;
}

export interface Receipt {
  id: UUID;
  receipt_number: string;
  /** The 8-digit receipt ID shown to people. */
  short_number: string;
  /** The payment's 8-digit ID. */
  payment_short_ref: string | null;
  /** The order's current short reference (PZ + 6 characters). */
  order_ref: string | null;
  order_id: UUID;
  payment_id: UUID;
  amount_kobo: number;
  currency: string;
  issued_at: ISODateTime;
  generation_status: "PENDING" | "GENERATED" | "FAILED" | string;
  download_available: boolean;
  snapshot: Record<string, unknown>;
}

export type Region = "NORTH_CENTRAL" | "NORTH_EAST" | "NORTH_WEST" | "SOUTH_EAST" | "SOUTH_SOUTH" | "SOUTH_WEST";

export interface User {
  id: UUID;
  email: string;
  full_name: string | null;
  phone: string | null;
  region: Region | null;
  state_of_origin: string | null;
  status: string;
  roles: string[];
  mfa_enabled: boolean;
  verified_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface RegisterInput {
  email: string;
  password: string;
  full_name?: string | null;
  phone?: string | null;
  region?: Region | null;
  state_of_origin?: string | null;
  accept_terms: boolean;
}

export interface LoginResult {
  user: User;
  csrf_token: string;
  expires_at: ISODateTime;
  mfa_required: boolean;
  mfa_enrollment_required: boolean;
  access_token: string | null;
}

export interface SupportRequestInput {
  category: "general" | "payment" | "download" | "data_request" | "account";
  subject: string;
  message: string;
  order_id?: UUID | null;
}

export interface ContentPage {
  id: UUID;
  slug: string;
  title: string;
  body: string | null;
  status: string;
  published_at: ISODateTime | null;
  updated_at: ISODateTime;
}

/** Shape of every error the backend returns: `{ "error": { code, message, correlation_id, details } }`. */
export interface ApiErrorBody {
  error: {
    code: string;
    message: string;
    correlation_id?: string;
    details?: unknown;
  };
}

// ================================================================================================ account (self-service)
export interface Message {
  message: string;
}

export interface ProfileUpdate {
  full_name?: string | null;
  phone?: string | null;
  region?: Region | null;
  state_of_origin?: string | null;
}

export interface SessionInfo {
  id: UUID;
  created_at: ISODateTime;
  last_seen_at: ISODateTime;
  expires_at: ISODateTime;
  ip_address: string | null;
  user_agent: string | null;
  current: boolean;
}

export type ConsentPurpose = "marketing_email" | "terms_and_privacy" | "analytics";
/** GET/POST /me/consents return an object keyed by purpose. */
export type Consents = Partial<Record<ConsentPurpose, boolean>>;

export interface SupportTicket {
  id: UUID;
  category: string;
  subject: string;
  status: string;
  created_at: ISODateTime;
}

export interface DataExport {
  profile: Record<string, unknown>;
  orders: Record<string, unknown>[];
  payments: Record<string, unknown>[];
  receipts: Record<string, unknown>[];
  entitlements: Record<string, unknown>[];
  consents: Record<string, unknown>[];
  support_requests: Record<string, unknown>[];
}

export interface MfaEnrollment {
  secret: string;
  otpauth_uri: string;
}

export interface MfaConfirmation {
  recovery_codes: string[];
  csrf_token: string;
  access_token?: string | null;
}

/** Exactly one of `code` (6 digits) or `recovery_code`. */
export interface MfaCode {
  code?: string;
  recovery_code?: string;
}

export interface SearchHit {
  type: "product" | "job";
  id: UUID;
  slug: string;
  title: string;
  summary: string | null;
  rank: number;
  snippet?: string | null;
  price_kobo?: number | null;
}

export interface SearchResult {
  query: string;
  items: SearchHit[];
  page: number;
  page_size: number;
  total: number;
}

// ================================================================================================ administration
export type StaffRole = "customer" | "editor" | "publisher" | "finance_officer" | "support_officer" | "administrator" | "audit_reader" | "super_admin";

export interface RoleInfo {
  name: string;
  description: string | null;
  permissions: string[];
}

export interface AdminDashboard {
  materials?: Record<string, number> | null;
  finance?: Record<string, number> | null;
  fulfilment?: Record<string, number> | null;
  support?: Record<string, number> | null;
  operations?: Record<string, number> | null;
}

/** GET /admin/reports — mirrors backend payments.service.finance_report. `daily` lists only days with payments. */
export interface Report {
  period_days: number;
  currency: string;
  paid_orders: number;
  gross_kobo: number;
  refunded_kobo: number;
  net_kobo: number;
  orders_by_status: Record<string, number>;
  open_reconciliation_cases: number;
  pending_refunds: number;
  daily: { day: string; payments: number; gross_kobo: number }[];
  previous?: { paid_orders: number; gross_kobo: number; refunded_kobo: number; net_kobo: number };
  top_products?: { product_id: string; title: string; units: number; revenue_kobo: number }[];
  by_category?: { category: string; units: number; revenue_kobo: number }[];
}

export interface CustomerOverview {
  user: User;
  orders?: Record<string, unknown> | null;
  payments?: Record<string, unknown> | null;
  entitlements?: Record<string, unknown> | null;
  receipts?: Record<string, unknown> | null;
  support_requests?: Record<string, unknown> | null;
}

export interface AuditRecord {
  id: UUID;
  actor_id: UUID | null;
  action: string;
  resource_type: string | null;
  resource_id: string | null;
  outcome: string;
  correlation_id: string | null;
  details: Record<string, unknown> | null;
  timestamp: ISODateTime;
}

export interface OutboxEvent {
  id: UUID;
  event_type: string;
  status: "PENDING" | "PROCESSING" | "DONE" | "FAILED" | string;
  attempts: number;
  last_error: string | null;
  created_at: ISODateTime;
}

export interface SupportAdmin {
  id: UUID;
  user_id: UUID | null;
  category: string;
  subject: string;
  message: string;
  order_id: UUID | null;
  status: "OPEN" | "IN_PROGRESS" | "RESOLVED" | "CLOSED" | string;
  assigned_to?: UUID | null;
  resolution: string | null;
  created_at: ISODateTime;
  updated_at?: ISODateTime | null;
}

export interface AdminPreview extends Omit<Preview, "has_file"> {
  has_file?: boolean;
}

export interface AdminProduct extends Omit<Product, "previews"> {
  status: "DRAFT" | "PUBLISHED" | "ARCHIVED" | string;
  current_file_id: UUID | null;
  download_limit: number | null;
  rights_status?: string | null;
  previews?: AdminPreview[];
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface ProductInput {
  title: string;
  category_id?: UUID | null;
  institution_id?: UUID | null;
  employer_id?: UUID | null;
  summary?: string | null;
  description?: string | null;
  exam_type?: string | null;
  exam_year?: number | null;
  price_kobo: number;
  download_limit?: number | null;
  slug?: string | null;
  product_type?: ProductType;
  highlights?: string[];
  exam_overview?: ExamOverview;
  faqs?: FaqItem[];
  tags?: string[];
  also_category_ids?: UUID[];
  job_level?: string | null;
  requirements?: string | null;
  seo_title?: string | null;
  meta_description?: string | null;
  focus_keyword?: string | null;
  canonical_url?: string | null;
  noindex?: boolean;
}

export interface ProductFile {
  id: UUID;
  product_id: UUID;
  version: number;
  original_filename: string;
  sha256: string;
  clean_sha256: string | null;
  file_size: number;
  page_count: number | null;
  scan_status: string;
  scan_detail: string | null;
  status: string;
  created_at: ISODateTime;
  processed_at: ISODateTime | null;
  published_at: ISODateTime | null;
}

export type LicenceType = "OWNED" | "LICENSED" | "PUBLIC_DOMAIN" | "AUTHOR_CONSENT";

export interface RightsRecord {
  id: UUID;
  product_id: UUID;
  rights_holder: string;
  licence_type: LicenceType | string;
  evidence_reference: string;
  evidence_notes: string | null;
  valid_until: ISODateTime | null;
  status: string;
  submitted_by: UUID | null;
  reviewed_by: UUID | null;
  review_note: string | null;
  reviewed_at: ISODateTime | null;
  created_at: ISODateTime;
}

export interface ReviewQueue {
  files_ready_to_publish: ProductFile[];
  files_failed_processing: ProductFile[];
  rights_pending_review: RightsRecord[];
  previews_awaiting_approval: AdminPreview[];
}

export interface AdminJob extends Job {
  status: "DRAFT" | "SCHEDULED" | "PUBLISHED" | "EXPIRED" | "ARCHIVED" | string;
  publish_at: ISODateTime | null;
  created_at: ISODateTime;
  updated_at: ISODateTime;
}

export interface JobInput {
  title: string;
  employer_id?: UUID | null;
  job_category_id?: UUID | null;
  summary?: string | null;
  description?: string | null;
  location?: string | null;
  state?: string | null;
  employment_type?: EmploymentType | null;
  eligibility?: string | null;
  application_deadline?: ISODateTime | null;
  application_instructions?: string | null;
  external_application_url?: string | null;
  change_note?: string | null;
}

export interface Revision {
  id: UUID;
  revision: number;
  snapshot: Record<string, unknown>;
  change_note: string | null;
  changed_by: UUID | null;
  created_at: ISODateTime;
}

export interface Refund {
  id: UUID;
  payment_id: UUID;
  order_id: UUID;
  reference: string;
  amount_kobo: number;
  reason: string;
  status: string;
  revoke_access: boolean;
  requested_by: UUID;
  approved_by: UUID | null;
  decision_note: string | null;
  failure_reason: string | null;
  created_at: ISODateTime;
  completed_at: ISODateTime | null;
}

export interface ReconciliationCase {
  id: UUID;
  kind: string;
  status: "OPEN" | "RESOLVED" | string;
  payment_id: UUID | null;
  order_id: UUID | null;
  provider_reference: string | null;
  details: Record<string, unknown> | null;
  resolution: string | null;
  resolution_action: string | null;
  created_at: ISODateTime;
  resolved_at: ISODateTime | null;
}

export interface WebhookEvent {
  id: UUID;
  provider: string;
  event_type: string;
  reference: string | null;
  status: "RECEIVED" | "PROCESSED" | "IGNORED" | string;
  note: string | null;
  payload: Record<string, unknown>;
  payload_hash: string;
  received_at: ISODateTime;
  processed_at: ISODateTime | null;
}

export interface PaymentDetail {
  payment: Payment;
  refunds: Refund[];
  reconciliation_cases: ReconciliationCase[];
  webhook_events: WebhookEvent[];
}

export interface Discount {
  id: UUID;
  code: string;
  description: string | null;
  kind: "PERCENT" | "FIXED" | string;
  value: number;
  min_subtotal_kobo: number;
  max_discount_kobo: number | null;
  max_redemptions: number | null;
  redemptions_count: number;
  per_user_limit: number;
  category_id: UUID | null;
  starts_at: ISODateTime | null;
  ends_at: ISODateTime | null;
  status: "ACTIVE" | "DISABLED" | string;
}

export interface DiscountInput {
  code: string;
  description?: string | null;
  kind: "PERCENT" | "FIXED";
  value: number;
  min_subtotal_kobo?: number;
  max_discount_kobo?: number | null;
  max_redemptions?: number | null;
  per_user_limit?: number;
  category_id?: UUID | null;
  starts_at?: ISODateTime | null;
  ends_at?: ISODateTime | null;
}

export interface AdminEntitlement extends Entitlement {
  user_id: UUID;
  watermark_status: string;
  revoke_reason: string | null;
}

export interface DownloadEvent {
  id: UUID;
  event: "GRANT_ISSUED" | "REDEEMED" | "DENIED" | "GRANT_EXPIRED" | string;
  user_id: UUID | null;
  entitlement_id: UUID | null;
  detail: string | null;
  ip_address: string | null;
  created_at: ISODateTime;
}

export interface NotificationRecord {
  id: UUID;
  user_id: UUID | null;
  channel: string;
  template: string;
  category: string;
  recipient: string;
  status: string;
  attempts: number;
  last_error: string | null;
  provider_message_id: string | null;
  created_at: ISODateTime;
  sent_at: ISODateTime | null;
  delivered_at: ISODateTime | null;
}

// ------------------------------------------------------------------------------------------------ agents (docs/agents.md)
export type AgentTaskStatus =
  | "CREATED" | "PLANNING" | "AWAITING_APPROVAL" | "QUEUED" | "RUNNING" | "VALIDATING"
  | "COMPLETED" | "FAILED" | "CANCELLED" | "EXPIRED";

export interface AgentInfo {
  id: UUID;
  slug: string;
  name: string;
  description: string;
  status: "ACTIVE" | "INACTIVE";
  permissions: string[];
  allowed_tools: string[];
  provider_preference: string | null;
  max_steps: number | null;
  is_builtin?: boolean;
}

export interface AgentTask {
  id: UUID;
  agent_id: UUID;
  initiated_by: UUID | null;
  parent_id: UUID | null;
  depth: number;
  objective: string;
  status: AgentTaskStatus;
  priority: number;
  deadline_at: ISODateTime;
  max_steps: number;
  steps_used: number;
  token_budget: number;
  tokens_used: number;
  cost_budget_usd: number;
  cost_used_usd: number;
  provider: string | null;
  result: string | null;
  error_code: string | null;
  error_message: string | null;
  flagged: boolean;
  attempts: number;
  source: string;
  session_id: UUID | null;
  plan: Record<string, unknown> & { tools?: string[]; approach?: string | null } | null;
  required_permissions: string[] | null;
  created_at: ISODateTime;
  started_at: ISODateTime | null;
  finished_at: ISODateTime | null;
}

export interface AgentStep {
  seq: number;
  provider: string;
  model: string;
  stop_reason: string;
  summary: string | null;
  input_tokens: number;
  output_tokens: number;
  cost_usd: number;
  created_at: ISODateTime;
}

export interface AgentToolCall {
  id: UUID;
  call_id: string;
  tool: string;
  risk: string | null;
  arguments: Record<string, unknown>;
  decision: "ALLOWED" | "DENIED" | "APPROVAL_REQUIRED" | "FAILED";
  reason: string | null;
  output: string | null;
  duration_ms: number | null;
  flagged: boolean;
  created_at: ISODateTime;
}

export interface AgentApproval {
  id: UUID;
  task_id: UUID;
  tool: string;
  risk: string;
  arguments: Record<string, unknown>;
  status: "PENDING" | "APPROVED" | "REJECTED" | "EXPIRED";
  requested_at: ISODateTime;
  decided_by: UUID | null;
  decided_at: ISODateTime | null;
  note: string | null;
}

export interface AgentTaskDetail {
  task: AgentTask;
  agent_slug: string | null;
  context: { items: { kind: string; ref: string | null; provenance: string; sensitivity: string; tokens: number }[]; token_estimate: number } | null;
  messages: { id: UUID; kind: string; schema_version: number; payload: Record<string, unknown>; created_at: ISODateTime }[];
  steps: AgentStep[];
  tool_calls: AgentToolCall[];
  approvals: AgentApproval[];
  children: AgentTask[];
}

export interface AgentControl {
  enabled: boolean;
  reason: string | null;
  updated_at: ISODateTime;
  deployment_enabled: boolean;
}

export interface AgentProviders {
  agents_enabled_setting: boolean;
  order: string[];
  providers: { provider: string; model: string; circuit: "closed" | "open" | "half-open"; consecutive_failures: number }[];
}

export interface AgentUsage {
  days: number;
  today_cost_usd: number;
  daily_limit_usd: number;
  by_model: { provider: string; model: string; calls: number; input_tokens: number; output_tokens: number; cost_usd: number }[];
  tasks_by_status: Record<string, number>;
}

export interface AgentTool {
  name: string;
  description: string;
  risk: "LOW" | "MEDIUM" | "HIGH";
  approval: boolean;
  required_permissions: string[];
  allowed_agents: string[] | null;
}

// ------------------------------------------------------------------------------------------------ agents (Sprints 2–6)
export interface AgentDetail extends AgentInfo {
  system_prompt: string;
  daily_budget_usd: number | null;
  is_builtin: boolean;
}
export interface AgentMemory {
  id: UUID; scope: "USER" | "AGENT" | "ORG"; content: string; provenance: string; trust: "HUMAN" | "AGENT";
  sensitivity: string; created_at: ISODateTime; expires_at: ISODateTime;
}
export interface KnowledgeDoc {
  id: UUID; title: string; source_url: string | null; visibility: "PUBLIC" | "STAFF" | "RESTRICTED";
  required_permission: string | null; sensitivity: string; provenance: string; created_at: ISODateTime; expires_at: ISODateTime | null;
}
export interface ResearchSource {
  id: UUID; name: string; url: string; category: string; credibility: "HIGH" | "MEDIUM" | "LOW"; active: boolean;
  check_interval_hours: number; last_checked_at: ISODateTime | null; last_status: string | null;
}
export interface ResearchFinding {
  id: UUID; url: string; title: string; summary: string; category: string | null; published_at: ISODateTime | null;
  deadline_at: ISODateTime | null; application_url: string | null; credibility_score: number; fraud_signals: string[];
  status: string; job_id: UUID | null; verification_note: string | null; created_at: ISODateTime;
}
export interface PublishingReview {
  id: UUID; job_id: UUID; finding_id: UUID | null; status: "PENDING" | "APPROVED" | "REJECTED";
  checks: Record<string, boolean>; reviewer_id: UUID | null; decided_at: ISODateTime | null; note: string | null; created_at: ISODateTime;
}
export interface AgentSchedule {
  id: UUID; agent_id: UUID; name: string; objective: string; kind: "INTERVAL" | "EVENT"; interval_minutes: number | null;
  event_type: string | null; enabled: boolean; created_by: UUID; next_run_at: ISODateTime | null; last_run_at: ISODateTime | null;
  last_task_id: UUID | null;
}
export interface AgentEventItem {
  id: UUID; type: string; severity: "INFO" | "WARNING" | "CRITICAL"; agent_id: UUID | null; task_id: UUID | null;
  message: string; details: Record<string, unknown>; acknowledged_at: ISODateTime | null; created_at: ISODateTime;
}
export interface AgentMetrics {
  days: number;
  agents: Record<string, { completed: number; failed: number; other: number; avg_seconds: number | null; success_rate: number | null }>;
  tool_usage: Record<string, Record<string, number>>;
  pending_approvals: number; flagged_tasks: number; open_alerts: number; research: Record<string, number>; delegations: number;
}
export interface AssistantAnswer {
  id: UUID; session_id: UUID | null; status: AgentTaskStatus; objective: string; result: string | null;
  error_message: string | null; created_at: ISODateTime; finished_at: ISODateTime | null;
}
