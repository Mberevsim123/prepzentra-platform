/**
 * Mirror of the backend's role → permission map (backend/app/modules/identity/permissions.py).
 *
 * Used ONLY to decide what to show. The backend authorises every request independently, so a stale or tampered
 * copy here can hide or reveal a button but can never grant access. Keep in sync when roles change.
 */

export const ROLE_PERMISSIONS = {
  customer: ["cart.manage_own", "orders.read_own", "payments.create_own", "payments.read_own", "receipts.read_own", "downloads.redeem", "practice.use", "assistant.use"],
  editor: [
    "admin.access", "products.read", "products.create", "products.update", "jobs.create", "pages.manage", "agents.run",
    "questions.read", "questions.write",
  ],
  publisher: [
    "admin.access", "products.read", "products.update", "products.publish", "jobs.create", "jobs.publish",
    "pages.manage", "pages.publish", "catalogue.manage", "agents.run", "agents.approve",
    "academic.evidence.read", "academic.evidence.submit", "questions.read", "questions.write", "questions.review",
  ],
  finance_officer: [
    "admin.access", "orders.read_all", "orders.manage", "payments.read_all", "payments.reconcile", "refunds.create",
    "refunds.approve", "receipts.read_all", "receipts.manage", "reports.read", "discounts.manage", "entitlements.read",
    "subscriptions.plans.manage",
  ],
  support_officer: [
    "admin.access", "users.read", "orders.read_all", "orders.manage", "receipts.read_all", "support.manage",
    "entitlements.read", "notifications.read",
  ],
  administrator: [
    "admin.access", "products.read", "catalogue.manage", "users.read", "users.manage", "users.security",
    "privacy.manage", "operations.manage", "support.manage", "entitlements.read", "entitlements.manage",
    "notifications.read", "receipts.manage", "reports.read", "ai.use",
    "agents.read", "agents.run", "agents.approve", "agents.manage",
    "academic.evidence.read", "academic.evidence.review",
  ],
  audit_reader: ["admin.access", "audit.read"],
  // Owner account: every permission. Only a super admin can grant it or act on a super admin's account.
  super_admin: [
    "products.read", "products.create", "products.update", "products.publish", "catalogue.manage", "jobs.create",
    "jobs.publish", "pages.manage", "pages.publish", "cart.manage_own", "orders.read_own", "orders.read_all",
    "payments.create_own", "payments.read_own", "payments.read_all", "payments.reconcile", "refunds.create",
    "refunds.approve", "receipts.read_own", "receipts.read_all", "receipts.manage", "orders.manage", "reports.read",
    "discounts.manage", "downloads.redeem", "entitlements.read", "entitlements.manage", "users.read", "users.manage",
    "users.security", "privacy.manage", "notifications.read", "admin.access", "roles.assign", "audit.read",
    "support.manage", "operations.manage", "ai.use", "agents.read", "agents.run", "agents.approve", "agents.manage",
    "practice.use", "assistant.use", "subscriptions.plans.manage", "questions.read", "questions.write", "questions.review",
    "academic.evidence.read", "academic.evidence.submit", "academic.evidence.review",
  ],
} as const;

export type RoleName = keyof typeof ROLE_PERMISSIONS;
export type Permission = (typeof ROLE_PERMISSIONS)[RoleName][number];

export const ROLE_LABELS: Record<RoleName, string> = {
  customer: "Customer",
  editor: "Editor",
  publisher: "Publisher",
  finance_officer: "Finance officer",
  support_officer: "Support officer",
  administrator: "Administrator",
  audit_reader: "Audit reader",
  super_admin: "Super admin",
};

export function permissionsFor(roles: readonly string[]): Set<Permission> {
  const out = new Set<Permission>();
  for (const role of roles) for (const p of ROLE_PERMISSIONS[role as RoleName] ?? []) out.add(p);
  return out;
}
