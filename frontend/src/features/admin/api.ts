/**
 * Typed client for every /admin/* endpoint (backend: administration, catalogue, content, payments, fulfilment,
 * receipts, notifications and ai routers). Each function names the permission the backend enforces.
 *
 * Financial writes send an Idempotency-Key; refund decisions and reconciliation resolution also need a recent MFA
 * step-up (the caller wraps them with `useStepUp().run`). The frontend never computes amounts or outcomes.
 */

import { apiRequest, type RequestOptions } from "@/lib/api/client";
import type {
  AgentDetail,
  AgentEventItem,
  AgentMemory,
  AgentMetrics,
  AgentSchedule,
  KnowledgeDoc,
  PublishingReview,
  ResearchFinding,
  ResearchSource,
  AgentApproval,
  AgentControl,
  AgentInfo,
  AgentProviders,
  AgentTask,
  AgentTaskDetail,
  AgentTool,
  AgentUsage,
  AdminDashboard,
  AdminEntitlement,
  AdminJob,
  AdminPreview,
  AdminProduct,
  AuditRecord,
  Category,
  CustomerOverview,
  DataExport,
  Discount,
  DiscountInput,
  DownloadEvent,
  Employer,
  Institution,
  JobInput,
  LicenceType,
  Message,
  NotificationRecord,
  Order,
  OutboxEvent,
  Page,
  ContentPage,
  Payment,
  PaymentDetail,
  ProductFile,
  ProductInput,
  Receipt,
  ReconciliationCase,
  Ref,
  Refund,
  Report,
  ReviewQueue,
  Revision,
  RightsRecord,
  RoleInfo,
  StaffRole,
  SupportAdmin,
  User,
  WebhookEvent,
} from "@/lib/api/types";
import { config } from "@/lib/config";

type Q = Record<string, string | number | boolean | undefined | null>;
export type ListQuery = Q & { page?: number; page_size?: number };

function call<T>(path: string, options: RequestOptions = {}): Promise<T> {
  return apiRequest<T>(path, options);
}

const get = <T>(path: string, query?: Q) => call<T>(path, { query });
const post = <T>(path: string, body?: unknown, idempotencyKey?: string) => call<T>(path, { method: "POST", body, idempotencyKey });
const patch = <T>(path: string, body: unknown) => call<T>(path, { method: "PATCH", body });
const del = <T>(path: string) => call<T>(path, { method: "DELETE" });

// ------------------------------------------------------------------------------------------------ overview (admin.access, reports.read)
export const dashboard = () => get<AdminDashboard>("/admin/dashboard");
export const reports = (days = 30) => get<Report>("/admin/reports", { days });
export const operationsSummary = () => get<Record<string, unknown>>("/admin/operations/summary"); // operations.manage

// ------------------------------------------------------------------------------------------------ people (users.*, roles.assign, privacy.manage)
export const listCustomers = (q: ListQuery) => get<Page<User>>("/admin/customers", q);
export const listUsers = (q: ListQuery) => get<Page<User>>("/admin/users", q);
export const getUser = (id: string) => get<User>(`/admin/users/${id}`);
export const userOverview = (id: string) => get<CustomerOverview>(`/admin/users/${id}/overview`);
export const changeRole = (id: string, role: StaffRole, action: "assign" | "remove") => post<User>(`/admin/users/${id}/roles`, { role, action });
export const changeStatus = (id: string, status: "ACTIVE" | "SUSPENDED", reason: string) => post<User>(`/admin/users/${id}/status`, { status, reason });
export const revokeUserSessions = (id: string) => post<Message>(`/admin/users/${id}/sessions/revoke`);
export const unlockUser = (id: string) => post<User>(`/admin/users/${id}/unlock`);
export const resetUserMfa = (id: string, reason: string) => post<User>(`/admin/users/${id}/mfa/reset`, { reason });
export const sendPasswordReset = (id: string) => post<Message>(`/admin/users/${id}/password-reset`);
export const resendUserVerification = (id: string) => post<Message>(`/admin/users/${id}/verification/resend`);
export const exportUserData = (id: string) => get<DataExport>(`/admin/users/${id}/data-export`);
export const eraseUser = (id: string, reason: string, supportRequestId?: string | null) =>
  post<Record<string, unknown>>(`/admin/users/${id}/erase`, { reason, confirm: true, support_request_id: supportRequestId || null });
export const listRoles = () => get<RoleInfo[]>("/admin/roles");

// ------------------------------------------------------------------------------------------------ audit & operations
export const auditLog = (q: ListQuery) => get<Page<AuditRecord>>("/admin/audit", q); // audit.read
export const outboxEvents = (q: ListQuery) => get<Page<OutboxEvent>>("/admin/operations/events", q); // operations.manage
export const retryOutboxEvent = (id: string) => post<Message>(`/admin/operations/events/${id}/retry`);
export const notifications = (q: ListQuery) => get<Page<NotificationRecord>>("/admin/notifications", q); // notifications.read
export const downloadEvents = (q: ListQuery) => get<Page<DownloadEvent>>("/admin/downloads/events", q); // audit.read

// ------------------------------------------------------------------------------------------------ support (support.manage)
export const listSupport = (q: ListQuery) => get<Page<SupportAdmin>>("/admin/support/requests", q);
export const getSupport = (id: string) => get<SupportAdmin>(`/admin/support/requests/${id}`);
export const updateSupport = (id: string, status: string, resolution?: string | null) =>
  patch<SupportAdmin>(`/admin/support/requests/${id}`, { status, resolution: resolution || null });
export const assignSupport = (id: string, assigneeId: string) => post<SupportAdmin>(`/admin/support/requests/${id}/assign`, { assignee_id: assigneeId });

// ------------------------------------------------------------------------------------------------ taxonomy (catalogue.manage)
export const adminCategories = () => get<Category[]>("/admin/categories");
export const createCategory = (b: Partial<Category>) => post<Category>("/admin/categories", b);
export const updateCategory = (id: string, b: Partial<Category>) => patch<Category>(`/admin/categories/${id}`, b);
export const adminInstitutions = () => get<Institution[]>("/admin/institutions");
export const createInstitution = (b: Partial<Institution>) => post<Institution>("/admin/institutions", b);
export const updateInstitution = (id: string, b: Partial<Institution>) => patch<Institution>(`/admin/institutions/${id}`, b);
export const adminEmployers = () => get<Employer[]>("/admin/employers");
export const createEmployer = (b: Partial<Employer>) => post<Employer>("/admin/employers", b);
export const updateEmployer = (id: string, b: Partial<Employer>) => patch<Employer>(`/admin/employers/${id}`, b);

// ------------------------------------------------------------------------------------------------ products (products.*)
export const listAdminProducts = (q: ListQuery) => get<Page<AdminProduct>>("/admin/products", q);
export const getAdminProduct = (id: string) => get<AdminProduct>(`/admin/products/${id}`);
export const createProduct = (b: ProductInput) => post<AdminProduct>("/admin/products", b);
export const updateProduct = (id: string, b: Partial<ProductInput>) => patch<AdminProduct>(`/admin/products/${id}`, b);
export const publishProduct = (id: string) => post<AdminProduct>(`/admin/products/${id}/publish`);
export const archiveProduct = (id: string) => post<AdminProduct>(`/admin/products/${id}/archive`);
export const restoreProduct = (id: string) => post<AdminProduct>(`/admin/products/${id}/restore`);
export const reviewQueue = () => get<ReviewQueue>("/admin/review-queue");
export function uploadProductImage(id: string, file: File) {
  const form = new FormData();
  form.append("file", file);
  return call<{ image_url: string }>(`/admin/products/${id}/image`, { method: "PUT", form });
}
export const deleteProductImage = (id: string) => del<AdminProduct>(`/admin/products/${id}/image`);
export const productFiles = (id: string) => get<ProductFile[]>(`/admin/products/${id}/files`);
export function uploadProductFile(productId: string, file: File) {
  const form = new FormData();
  form.append("product_id", productId);
  form.append("file", file);
  return call<ProductFile>("/admin/files/uploads", { method: "POST", form });
}
export const getFile = (id: string) => get<ProductFile>(`/admin/files/${id}`);
export const publishFile = (id: string) => post<ProductFile>(`/admin/files/${id}/publish`);
export const rejectFile = (id: string, reason: string) => post<ProductFile>(`/admin/files/${id}/reject`, { reason });
export const rescanFile = (id: string) => post<ProductFile>(`/admin/files/${id}/rescan`);
/** Staff-only download of the stored file (cookie-authenticated GET, products.read). */
export const fileContentUrl = (id: string) => `${config.apiBaseUrl}/admin/files/${id}/content`;
export const listRights = (productId: string) => get<RightsRecord[]>(`/admin/products/${productId}/rights`);
export const submitRights = (
  productId: string,
  b: { rights_holder: string; licence_type: LicenceType; evidence_reference: string; evidence_notes?: string | null; valid_until?: string | null },
) => post<RightsRecord>(`/admin/products/${productId}/rights`, b);
export const reviewRights = (rightsId: string, decision: "APPROVED" | "REJECTED" | "REVOKED", note?: string | null) =>
  post<RightsRecord>(`/admin/rights/${rightsId}/review`, { decision, note: note || null });
export const listPreviews = (productId: string) => get<AdminPreview[]>(`/admin/products/${productId}/previews`);
export const createPreview = (productId: string, b: { title: string; excerpt?: string | null; page_from?: number | null; page_to?: number | null }) =>
  post<AdminPreview>(`/admin/products/${productId}/previews`, b);
export const approvePreview = (id: string) => post<AdminPreview>(`/admin/previews/${id}/approve`);
export const withdrawPreview = (id: string) => post<AdminPreview>(`/admin/previews/${id}/withdraw`);
export const classifyProduct = (id: string) => post<Record<string, unknown>>(`/admin/ai/products/${id}/classify`); // ai.use

// ------------------------------------------------------------------------------------------------ recruitment & pages (jobs.*, pages.*)
export const listAdminJobs = (q: ListQuery) => get<Page<AdminJob>>("/admin/jobs", q);
export const getAdminJob = (id: string) => get<AdminJob>(`/admin/jobs/${id}`);
export const createJob = (b: JobInput) => post<AdminJob>("/admin/jobs", b);
export const updateJob = (id: string, b: Partial<JobInput>) => patch<AdminJob>(`/admin/jobs/${id}`, b);
export const publishJob = (id: string, publishAt?: string | null) => post<AdminJob>(`/admin/jobs/${id}/publish`, publishAt ? { publish_at: publishAt } : undefined);
export const archiveJob = (id: string) => post<AdminJob>(`/admin/jobs/${id}/archive`);
export const jobRevisions = (id: string) => get<Revision[]>(`/admin/jobs/${id}/revisions`);
export const adminJobCategories = () => get<Ref[]>("/admin/job-categories");
export const createJobCategory = (name: string) => post<Ref>("/admin/job-categories", { name });
export const updateJobCategory = (id: string, name: string) => patch<Ref>(`/admin/job-categories/${id}`, { name });
export const listPages = () => get<ContentPage[]>("/admin/pages");
export const createPage = (b: { title: string; slug?: string | null; body?: string | null; change_note?: string | null }) => post<ContentPage>("/admin/pages", b);
export const updatePage = (id: string, b: { title?: string; body?: string | null; change_note?: string | null }) => patch<ContentPage>(`/admin/pages/${id}`, b);
export const publishPage = (id: string) => post<ContentPage>(`/admin/pages/${id}/publish`);
export const archivePage = (id: string) => post<ContentPage>(`/admin/pages/${id}/archive`);
export const pageRevisions = (id: string) => get<Revision[]>(`/admin/pages/${id}/revisions`);

// ------------------------------------------------------------------------------------------------ finance (orders.*, payments.*, refunds.*, discounts.manage)
export const listOrders = (q: ListQuery) => get<Page<Order>>("/admin/orders", q);
export const getOrderDetail = (id: string) => get<Record<string, unknown> & { order?: Order }>(`/admin/orders/${id}`);
export const cancelOrder = (id: string, reason: string) => post<Order>(`/admin/orders/${id}/cancel`, { reason });
export const listPayments = (q: ListQuery) => get<Page<Payment>>("/admin/payments", q);
export const getPaymentDetail = (id: string) => get<PaymentDetail>(`/admin/payments/${id}`);
/** Re-verify with Paystack (MFA session; no step-up). The backend decides the outcome. */
export const verifyPayment = (id: string) => post<{ outcome: string; payment: Payment }>(`/admin/payments/${id}/verify`);
/** refunds.create + MFA step-up. Amount omitted = full remaining amount (server-computed). */
export const requestRefund = (paymentId: string, b: { amount_kobo?: number | null; reason: string; revoke_access: boolean }, key: string) =>
  post<Refund>(`/payments/${paymentId}/refunds`, b, key);
export const listRefunds = (q: ListQuery) => get<Page<Refund>>("/admin/refunds", q);
export const getRefund = (id: string) => get<Refund>(`/admin/refunds/${id}`);
/** refunds.approve + MFA step-up. Approval executes the refund at Paystack on the server. */
export const decideRefund = (refundId: string, decision: "APPROVE" | "REJECT", note: string | null, key: string) =>
  post<Refund>("/admin/refunds", { refund_id: refundId, decision, note }, key);
export const syncRefund = (id: string) => post<{ refund: Refund }>(`/admin/refunds/${id}/sync`);
export const listCases = (q: ListQuery) => get<Page<ReconciliationCase>>("/admin/reconciliation", q);
export const getCase = (id: string) => get<ReconciliationCase>(`/admin/reconciliation/${id}`);
export const resolveCase = (id: string, action: "MARK_RESOLVED" | "REFUND_PAYMENT" | "RECHECK", note: string, key: string) =>
  post<ReconciliationCase>(`/admin/reconciliation/${id}/resolve`, { action, note }, key);
export const runReconciliation = () => post<Record<string, unknown>>("/admin/reconciliation/run");
export const listWebhooks = (q: ListQuery) => get<Page<WebhookEvent>>("/admin/webhooks", q);
export const getWebhook = (id: string) => get<WebhookEvent>(`/admin/webhooks/${id}`);
export const reprocessWebhook = (id: string) => post<WebhookEvent>(`/admin/webhooks/${id}/reprocess`);
export const listDiscounts = () => get<Discount[]>("/admin/discounts");
export const createDiscount = (b: DiscountInput) => post<Discount>("/admin/discounts", b);
export const updateDiscount = (id: string, b: { status?: "ACTIVE" | "DISABLED"; ends_at?: string | null; max_redemptions?: number | null; description?: string | null }) =>
  patch<Discount>(`/admin/discounts/${id}`, b);
export const listReceipts = (q: ListQuery) => get<Page<Receipt>>("/admin/receipts", q); // receipts.read_all
export const regenerateReceipt = (id: string) => post<Receipt>(`/admin/receipts/${id}/regenerate`); // receipts.manage

// ------------------------------------------------------------------------------------------------ fulfilment (entitlements.*)
export const listEntitlements = (q: ListQuery) => get<Page<AdminEntitlement>>("/admin/entitlements", q);
export const getEntitlement = (id: string) => get<AdminEntitlement>(`/admin/entitlements/${id}`);
export const setEntitlementStatus = (id: string, status: "ACTIVE" | "REVOKED", reason: string) =>
  post<AdminEntitlement>(`/admin/entitlements/${id}/status`, { status, reason });
export const grantExtraDownloads = (id: string, additional: number, reason: string) =>
  post<AdminEntitlement>(`/admin/entitlements/${id}/extra-downloads`, { additional, reason });
export const regenerateEntitlement = (id: string) => post<AdminEntitlement>(`/admin/entitlements/${id}/regenerate`);


// ------------------------------------------------------------------------------------------------ agents (agents.*)
export const listAgents = () => get<AgentInfo[]>("/admin/agents");
export const setAgentStatus = (slug: string, status: "ACTIVE" | "INACTIVE") => patch<AgentInfo>(`/admin/agents/registry/${slug}`, { status });
export const agentControl = () => get<AgentControl>("/admin/agents/control");
export const setAgentControl = (enabled: boolean, reason?: string | null) =>
  call<AgentControl>("/admin/agents/control", { method: "PUT", body: { enabled, reason: reason || null } });
export const agentProviders = () => get<AgentProviders>("/admin/agents/providers");
export const agentTools = () => get<AgentTool[]>("/admin/agents/tools");
export const agentUsage = (days = 7) => get<AgentUsage>("/admin/agents/usage", { days });
export const listAgentTasks = (q: ListQuery) => get<Page<AgentTask>>("/admin/agents/tasks", q);
export const agentTask = (id: string) => get<AgentTaskDetail>(`/admin/agents/tasks/${id}`);
export const createAgentTask = (b: { agent: string; objective: string; priority?: number; session_id?: string | null }) => post<AgentTask>("/admin/agents/tasks", b);
export const cancelAgentTask = (id: string) => post<AgentTask>(`/admin/agents/tasks/${id}/cancel`);
export const listAgentApprovals = (q: ListQuery) => get<Page<AgentApproval>>("/admin/agents/approvals", q);
export const decideAgentApproval = (id: string, decision: "APPROVE" | "REJECT", note?: string | null) =>
  post<AgentApproval>(`/admin/agents/approvals/${id}/decide`, { decision, note: note || null });

export const agentDetail = (slug: string) => get<AgentDetail>(`/admin/agents/registry/${slug}`);
export const configureAgent = (slug: string, b: Partial<Pick<AgentDetail, "name" | "description" | "system_prompt" | "max_steps">> & { daily_budget_usd?: number | null; provider_preference?: string | null }) =>
  call<AgentDetail>(`/admin/agents/registry/${slug}/config`, { method: "PUT", body: b });
export const setAgentTools = (slug: string, tools: string[]) => call<AgentDetail>(`/admin/agents/registry/${slug}/capabilities`, { method: "PUT", body: { tools } });
export const listMemories = (q: ListQuery) => get<Page<AgentMemory>>("/admin/agents/memories", q);
export const addOrgMemory = (content: string, sensitivity: string) => post<AgentMemory>("/admin/agents/memories", { content, sensitivity });
export const deleteMemory = (id: string) => del<void>(`/admin/agents/memories/${id}`);
export const listKnowledge = (q: ListQuery) => get<Page<KnowledgeDoc>>("/admin/agents/knowledge", q);
export const addKnowledge = (b: { title: string; content: string; visibility: string; required_permission?: string | null; sensitivity?: string; source_url?: string | null }) =>
  post<KnowledgeDoc>("/admin/agents/knowledge", b);
export const deleteKnowledge = (id: string) => del<void>(`/admin/agents/knowledge/${id}`);
export const researchSources = () => get<ResearchSource[]>("/admin/agents/research/sources");
export const addResearchSource = (b: { name: string; url: string; category: string; check_interval_hours?: number }) => post<ResearchSource>("/admin/agents/research/sources", b);
export const updateResearchSource = (id: string, b: Partial<ResearchSource>) => patch<ResearchSource>(`/admin/agents/research/sources/${id}`, b);
export const researchFindings = (q: ListQuery) => get<Page<ResearchFinding>>("/admin/agents/research/findings", q);
export const decideFinding = (id: string, status: "VERIFIED" | "REJECTED", note?: string | null) => post<ResearchFinding>(`/admin/agents/research/findings/${id}/decision`, { status, note: note || null });
export const publishingReviews = (q: ListQuery) => get<Page<PublishingReview>>("/admin/agents/research/reviews", q);
export const decidePublishing = (id: string, decision: "APPROVE" | "REJECT", note?: string | null) => post<PublishingReview>(`/admin/agents/research/reviews/${id}/decide`, { decision, note: note || null });
export const agentSchedules = () => get<AgentSchedule[]>("/admin/agents/schedules");
export const triggerableEvents = () => get<string[]>("/admin/agents/schedules/events");
export const createSchedule = (b: { agent: string; name: string; objective: string; kind: "INTERVAL" | "EVENT"; interval_minutes?: number | null; event_type?: string | null }) =>
  post<AgentSchedule>("/admin/agents/schedules", b);
export const updateSchedule = (id: string, b: { enabled?: boolean }) => patch<AgentSchedule>(`/admin/agents/schedules/${id}`, b);
export const deleteSchedule = (id: string) => del<void>(`/admin/agents/schedules/${id}`);
export const agentEvents = (q: ListQuery) => get<Page<AgentEventItem>>("/admin/agents/events", q);
export const acknowledgeAgentEvent = (id: string) => post<AgentEventItem>(`/admin/agents/events/${id}/acknowledge`);
export const agentMetrics = (days = 7) => get<AgentMetrics>("/admin/agents/metrics", { days });
export const registerAgent = (b: { slug: string; name: string; description: string; system_prompt: string; tools: string[]; max_steps?: number | null; daily_budget_usd?: number | null }) =>
  post<AgentDetail>("/admin/agents/registry", b);
export const setAgentPermissions = (slug: string, permissions: string[]) =>
  call<AgentDetail>(`/admin/agents/registry/${slug}/permissions`, { method: "PUT", body: { permissions } });
export const agentSessions = () => get<Page<{ id: string; agent_id: string; title: string; summary: string | null; updated_at: string }>>("/admin/agents/sessions", { page_size: 50 });
export const createAgentFollowUp = (b: { agent: string; objective: string; session_id: string }) => post<AgentTask>("/admin/agents/tasks", b);
/** Report PDFs are downloaded straight from the API (session cookie; owner or agents.read only). */
export const agentReportUrl = (taskId: string, reportId: string) => `${config.apiBaseUrl}/admin/agents/tasks/${taskId}/reports/${reportId}`;
export interface MaterialDraft { fields: Record<string, string | number>; notes: string[]; provider: string; model: string; used_pdf: boolean }
/** The Content agent drafts form fields for review; nothing is saved by this call. */
export const assistMaterial = (b: { brief: string; current: Record<string, string>; product_id?: string | null }) =>
  post<MaterialDraft>("/admin/agents/assist/material", b);

// ------------------------------------------------------------------------------------------------ deletes
// Each is refused with 409 IN_USE (message says what still uses the record) when deleting would break history.
export const deleteProduct = (id: string) => del<void>(`/admin/products/${id}`); // never-sold materials only
export const deleteCategory = (id: string) => del<void>(`/admin/categories/${id}`);
export const deleteInstitution = (id: string) => del<void>(`/admin/institutions/${id}`);
export const deleteEmployer = (id: string) => del<void>(`/admin/employers/${id}`);
export const deleteJob = (id: string) => del<void>(`/admin/jobs/${id}`);
export const deleteJobCategory = (id: string) => del<void>(`/admin/job-categories/${id}`);
export const deletePage = (id: string) => del<void>(`/admin/pages/${id}`);
export const deleteDiscount = (id: string) => del<void>(`/admin/discounts/${id}`); // unused codes only
export const deleteResearchSource = (id: string) => del<void>(`/admin/agents/research/sources/${id}`);
export const deleteAgent = (slug: string) => del<void>(`/admin/agents/registry/${slug}`); // custom, never-run agents only

// ------------------------------------------------------------------------------------------------ staff accounts (roles.assign)
export interface StaffCreateInput { email: string; full_name: string; roles: StaffRole[]; temporary_password?: string | null }
export interface StaffCreateResult { user: User; created: boolean; invite_sent: boolean }
export const createStaff = (b: StaffCreateInput) => post<StaffCreateResult>("/admin/staff", b);

// ---------------------------------------------------------------------------------------------- media library
export type MediaKind = "cover" | "pdf" | "preview";
export interface MediaItem {
  id: string;
  kind: MediaKind;
  name: string;
  content_type: string | null;
  size_bytes: number | null;
  page_count: number | null;
  status: string;
  product_id: string;
  product_title: string;
  product_status: string;
  created_at: string;
  url: string | null;
}
export interface MediaPage extends Page<MediaItem> { summary: { covers: number; pdfs: number; previews: number } }
export const listMedia = (q: ListQuery & { kind?: string }) => get<MediaPage>("/admin/media", q); // products.read
/** Server paths come back as /api/v1/...; point them at the configured API base (absolute in dev, same-origin in production). */
export const mediaUrl = (path: string) => path.replace(/^\/api\/v1/, config.apiBaseUrl);

// ---- order actions (complete / grant access / revoke access)
export interface OrderActionResult { outcome?: "verified" | "not_paid" | "manual" | string | null; granted?: number | null; revoked?: number | null; order: Order }
export const completeOrder = (id: string, body: { manual?: boolean; note?: string }) =>
  post<OrderActionResult>(`/admin/orders/${id}/complete`, body);
export const grantOrderAccess = (id: string, note: string) => post<OrderActionResult>(`/admin/orders/${id}/grant-access`, { note });
export const revokeOrderAccess = (id: string, note: string) => post<OrderActionResult>(`/admin/orders/${id}/revoke-access`, { note });
