"""Roles and granular permissions (plan §7.4, §7.5). Seeded by migration and `app.cli seed`."""

from __future__ import annotations

PERMISSIONS: dict[str, str] = {
    # catalogue
    "products.read": "Read products including drafts",
    "products.create": "Create draft products and upload files",
    "products.update": "Update draft products, prices and files",
    "products.publish": "Approve rights/files and publish products",
    "catalogue.manage": "Manage categories, institutions and employers",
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
    "reports.read": "Read financial and operational reports",
    "discounts.manage": "Manage discount codes",
    # fulfilment
    "downloads.redeem": "Create and redeem download grants for own entitlements",
    "entitlements.manage": "Revoke or restore entitlements",
    # admin
    "users.read": "Read customer accounts",
    "users.manage": "Suspend/reactivate accounts and revoke sessions",
    "roles.assign": "Assign and remove roles",
    "audit.read": "Read audit records",
    "support.manage": "Handle support requests",
    "operations.manage": "Manage outbox, failed events and operations",
    "ai.use": "Use internal AI tooling",
}

CUSTOMER_PERMISSIONS = {
    "cart.manage_own",
    "orders.read_own",
    "payments.create_own",
    "payments.read_own",
    "receipts.read_own",
    "downloads.redeem",
}

ROLES: dict[str, dict] = {
    "customer": {
        "description": "Manage personal account and purchases",
        "privileged": False,
        "permissions": sorted(CUSTOMER_PERMISSIONS),
    },
    "editor": {
        "description": "Create and edit draft content",
        "privileged": True,
        "permissions": ["products.read", "products.create", "products.update", "jobs.create", "pages.manage"],
    },
    "publisher": {
        "description": "Approve and publish content",
        "privileged": True,
        "permissions": [
            "products.read", "products.update", "products.publish", "jobs.create", "jobs.publish",
            "pages.manage", "pages.publish", "catalogue.manage",
        ],
    },
    "finance_officer": {
        "description": "Perform authorised financial operations",
        "privileged": True,
        "permissions": [
            "orders.read_all", "payments.read_all", "payments.reconcile", "refunds.create", "refunds.approve",
            "receipts.read_all", "reports.read", "discounts.manage",
        ],
    },
    "support_officer": {
        "description": "Perform restricted customer support",
        "privileged": True,
        "permissions": ["users.read", "orders.read_all", "receipts.read_all", "support.manage"],
    },
    # Administrators manage the system but do NOT automatically receive financial permissions (plan §7.6).
    "administrator": {
        "description": "Manage authorised system operations",
        "privileged": True,
        "permissions": [
            "products.read", "catalogue.manage", "users.read", "users.manage", "roles.assign",
            "operations.manage", "support.manage", "entitlements.manage", "reports.read", "ai.use",
        ],
    },
    "audit_reader": {
        "description": "Access authorised audit records",
        "privileged": True,
        "permissions": ["audit.read"],
    },
}
