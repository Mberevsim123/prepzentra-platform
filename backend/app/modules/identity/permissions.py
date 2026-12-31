"""Roles and granular permissions (plan §7.4, §7.5). Seeded by migration and `app.cli seed`."""

from __future__ import annotations

PERMISSIONS: dict[str, str] = {
    # catalogue
    "products.read": "Read products including drafts",
    "products.create": "Create draft products and upload files",
    "products.update": "Update draft products, prices and files",
    "products.publish": "Approve rights/files and publish products",
    "catalogue.manage": "Manage categories, institutions and employers",
    "academic.evidence.read": "View academic source and rights evidence references",
    "academic.evidence.submit": "Submit academic source and rights evidence for review",
    "academic.evidence.review": "Attest and withdraw academic source and rights evidence",
    "questions.read": "View the question bank, including answers",
    "questions.write": "Add papers, sources, questions and new question versions",
    "questions.review": "Approve sources, check answers, publish and withdraw questions",
    # content
    "jobs.create": "Create and edit draft recruitment posts",
    "jobs.publish": "Publish, schedule and archive recruitment posts",
    "pages.manage": "Create and edit pages",
    "pages.publish": "Publish pages",
    # commerce / finance
    "cart.manage_own": "Manage own cart and checkout",
    "orders.read_own": "Read own orders",
    "orders.read_all": "Read all orders",
    "payments.create_own": "Pay for own orders",
    "payments.read_own": "Read own payments",
    "payments.read_all": "Read all payments",
    "payments.reconcile": "Resolve payment reconciliation cases",
    "refunds.create": "Request refunds",
    "refunds.approve": "Approve or reject refunds",
    "receipts.read_own": "Read own receipts",
    "receipts.read_all": "Read all receipts",
    "receipts.manage": "Regenerate receipt documents",
    "orders.manage": "Cancel unpaid orders on a customer's behalf",
    "subscriptions.plans.manage": "Create and review examination subscription plans",
    "reports.read": "Read financial and operational reports",
    "discounts.manage": "Manage discount codes",
    # fulfilment
    "downloads.redeem": "Create and redeem download grants for own entitlements",
    "entitlements.read": "Read all customer entitlements",
    "entitlements.manage": "Revoke/restore entitlements, grant extra downloads, regenerate files",
    # admin
    "users.read": "Read customer accounts",
    "users.manage": "Suspend/reactivate accounts, revoke sessions, resend verification",
    "users.security": "Unlock accounts, reset MFA and send password resets",
    "privacy.manage": "Fulfil data-subject access and erasure requests",
    "notifications.read": "Read the e-mail delivery log",
    "admin.access": "Open the staff dashboard",
    "roles.assign": "Assign and remove roles",
    "audit.read": "Read audit records",
    "support.manage": "Handle support requests",
    "operations.manage": "Manage outbox, failed events and operations",
    "ai.use": "Use internal AI tooling",
    # agents (docs/agents.md)
    "agents.read": "View agents, all agent tasks, usage and provider status",
    "agents.run": "Start agent tasks and view own tasks",
    "agents.approve": "Approve or reject agent actions awaiting human approval",
    "agents.manage": "Activate agents and operate the agent kill switch",
    "practice.use": "Practise examination questions with a subscription",
    "assistant.use": "Ask the PrepZentra assistant about own orders and the catalogue",
}

CUSTOMER_PERMISSIONS = {
    "cart.manage_own",
    "orders.read_own",
    "payments.create_own",
    "payments.read_own",
    "receipts.read_own",
    "downloads.redeem",
    "practice.use",
    "assistant.use",
}

SUPER_ADMIN = "super_admin"

ROLES: dict[str, dict] = {
    "customer": {
        "description": "Manage personal account and purchases",
        "privileged": False,
        "permissions": sorted(CUSTOMER_PERMISSIONS),
    },
    "editor": {
        "description": "Create and edit draft content",
        "privileged": True,
        "permissions": ["admin.access", "products.read", "products.create", "products.update", "jobs.create",
                        "pages.manage", "agents.run", "questions.read", "questions.write"],
    },
    "publisher": {
        "description": "Approve and publish content",
        "privileged": True,
        "permissions": [
            "admin.access", "products.read", "products.update", "products.publish", "jobs.create", "jobs.publish",
            "pages.manage", "pages.publish", "catalogue.manage", "academic.evidence.read", "academic.evidence.submit", "agents.run", "agents.approve",
            "questions.read", "questions.write", "questions.review",
        ],
    },
    "finance_officer": {
        "description": "Perform authorised financial operations",
        "privileged": True,
        "permissions": [
            "admin.access", "orders.read_all", "orders.manage", "payments.read_all", "payments.reconcile",
            "refunds.create", "refunds.approve", "receipts.read_all", "receipts.manage", "reports.read",
            "discounts.manage", "entitlements.read", "subscriptions.plans.manage",
        ],
    },
    "support_officer": {
        "description": "Perform restricted customer support",
        "privileged": True,
        "permissions": ["admin.access", "users.read", "orders.read_all", "orders.manage", "receipts.read_all",
                        "support.manage", "entitlements.read", "notifications.read"],
    },
    # Administrators manage the system but do NOT automatically receive financial permissions (plan §7.6).
    "administrator": {
        "description": "Manage authorised system operations",
        "privileged": True,
        "permissions": [
            "admin.access", "products.read", "catalogue.manage", "academic.evidence.read", "academic.evidence.review", "users.read", "users.manage", "users.security",
            "privacy.manage", "operations.manage", "support.manage", "entitlements.read",
            "entitlements.manage", "notifications.read", "receipts.manage", "reports.read", "ai.use",
            "agents.read", "agents.run", "agents.approve", "agents.manage",
        ],
    },
    "audit_reader": {
        "description": "Access authorised audit records",
        "privileged": True,
        "permissions": ["admin.access", "audit.read"],
    },
    # Owner account: every permission, and no second person needed for any approval (owner's decisions, 2026-12-30 and
    # 2026-12-31). There is exactly one, created once from the command line. Only they assign roles, and no other
    # staff member can act on this account (identity.service._guard_super_admin).
    SUPER_ADMIN: {
        "description": "Full platform access (owner account)",
        "privileged": True,
        "permissions": sorted(PERMISSIONS),
    },
}
