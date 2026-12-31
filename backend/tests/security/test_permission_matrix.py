"""Permission matrix (plan §20.6, Sprint 5): deny-by-default verified across every registered route and role."""

from __future__ import annotations

import re
import uuid

import pytest

from app.modules.identity.permissions import ROLES
from tests.helpers import API, make_customer, make_staff

PUBLIC = {
    ("GET", "/health/live"), ("GET", "/health/ready"),
    ("GET", f"{API}/categories"), ("GET", f"{API}/institutions"), ("GET", f"{API}/employers"),
    ("GET", f"{API}/products"), ("GET", f"{API}/products/{{slug}}"),
    ("GET", f"{API}/products/{{slug}}/previews/{{preview_id}}/pages/{{page}}"),  # approved preview pages as images
    ("GET", f"{API}/products/{{slug}}/image"),  # cover image of a PUBLISHED product only
    ("GET", f"{API}/jobs"), ("GET", f"{API}/jobs/{{slug}}"), ("GET", f"{API}/job-categories"),
    ("GET", f"{API}/pages/{{slug}}"), ("GET", f"{API}/search"),
    ("GET", f"{API}/stats"),  # site-wide totals only (no per-user data)
    ("GET", f"{API}/academic/countries"), ("GET", f"{API}/academic/examination-bodies"),
    ("GET", f"{API}/academic/examinations"),
    ("GET", f"{API}/exam-subscription-plans"),  # approved plans and prices only
    ("GET", f"{API}/practice/catalogue"),  # examinations and subjects only: no questions, no counts
    ("GET", f"{API}/academic/subjects"),
    ("GET", f"{API}/academic/topics"), ("GET", f"{API}/academic/subtopics"),
    ("POST", f"{API}/auth/register"), ("POST", f"{API}/auth/login"), ("POST", f"{API}/auth/verify-email"),
    ("POST", f"{API}/auth/verify-email/resend"), ("POST", f"{API}/auth/password/reset-request"),
    ("POST", f"{API}/auth/password/reset"),
}
WEBHOOKS = {("POST", f"{API}/webhooks/paystack"), ("POST", f"{API}/webhooks/email")}


def _routes(app):
    """Enumerate every operation from the generated OpenAPI document (covers all included routers)."""
    for path, item in app.openapi()["paths"].items():
        for method in item:
            yield method.upper(), path


def _concrete(path: str) -> str:
    return re.sub(r"\{[^}]+\}", lambda m: "x" if m.group(0) == "{slug}" else str(uuid.uuid4()), path)


def test_every_route_is_classified_and_protected(client):
    seen = 0
    for method, path in _routes(client.app):
        if (method, path) in PUBLIC or path.startswith(("/docs", "/redoc")) or path.endswith("openapi.json"):
            continue
        seen += 1
        r = client.request(method, _concrete(path), headers={"Idempotency-Key": str(uuid.uuid4())}, json={})
        if (method, path) in WEBHOOKS:
            assert r.status_code == 403, (method, path, r.status_code)  # no/invalid signature
        else:
            assert r.status_code == 401, (method, path, r.status_code, r.text[:200])
    assert seen > 60


def test_customer_denied_on_all_admin_routes(client):
    c = make_customer(client)
    for method, path in _routes(client.app):
        if not path.startswith(f"{API}/admin"):
            continue
        r = client.request(method, _concrete(path), headers=c.headers(str(uuid.uuid4())), json={})
        assert r.status_code == 403, (method, path, r.status_code, r.text[:200])


REPRESENTATIVE = {
    "/admin/users": "users.read", "/admin/customers": "users.read", "/admin/audit": "audit.read",
    "/admin/payments": "payments.read_all", "/admin/refunds": "payments.read_all", "/admin/orders": "orders.read_all",
    "/admin/reconciliation": "payments.reconcile", "/admin/products": "products.read", "/admin/jobs": "jobs.create",
    "/admin/discounts": "discounts.manage", "/admin/reports": "reports.read", "/admin/roles": "roles.assign",
    "/admin/operations/events": "operations.manage", "/admin/support/requests": "support.manage",
    "/admin/pages": "pages.manage", "/admin/categories": "catalogue.manage", "/admin/downloads/events": "audit.read",
}


@pytest.mark.parametrize("role", sorted(r for r in ROLES if r != "customer"))
def test_role_permission_matrix(client, role):
    staff = make_staff(client, [role])
    perms = set(ROLES[role]["permissions"]) | set(ROLES["customer"]["permissions"])
    for path, perm in REPRESENTATIVE.items():
        r = staff.get(path)
        expected = 200 if perm in perms else 403
        assert r.status_code == expected, (role, path, perm, r.status_code)


def test_administrator_has_no_financial_authority(client):
    admin = make_staff(client, ["administrator"])
    for method, path, body in (("POST", "/admin/refunds", {"refund_id": str(uuid.uuid4()), "decision": "APPROVE"}),
                               ("POST", f"/admin/reconciliation/{uuid.uuid4()}/resolve",
                                {"action": "MARK_RESOLVED", "note": "trying"}),
                               ("POST", f"/payments/{uuid.uuid4()}/refunds", {"reason": "trying it"}),
                               ("GET", "/admin/payments", None)):
        r = client.request(method, API + path, headers=admin.headers(str(uuid.uuid4())), json=body)
        assert r.status_code == 403, (path, r.status_code)


def test_authentication_precedes_idempotency_validation(client):
    r = client.post(API + "/checkout", json={})
    assert r.status_code == 401  # not 400: actor authenticated before the key is validated (plan §10.3)
