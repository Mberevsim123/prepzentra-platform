"""Back-office coverage: every material, finance, fulfilment, account and support operation is possible from the
admin API — and only for the roles that should have it."""

from __future__ import annotations

from datetime import timedelta

from sqlalchemy import select, text, update

from app.core.database import SessionLocal
from app.core.time import utcnow
from app.modules.identity.models import User
from tests.factories import make_pdf, publish_product, upload
from tests.finance import checkout, fake, key, pay, start_payment
from tests.helpers import API, PASSWORD, drain, make_customer, make_staff


def _expire_step_up(user) -> None:
    """A fresh MFA login counts as a step-up; age it out to exercise the re-authentication requirement."""
    with SessionLocal() as db:
        db.execute(text("UPDATE sessions SET step_up_at = NULL WHERE user_id = :u"), {"u": user.user_id})
        db.commit()


def _team(client):
    return {r: make_staff(client, [r]) for r in
            ("editor", "publisher", "finance_officer", "support_officer", "administrator")}


# ---------------------------------------------------------------------------------------------- materials
def test_materials_review_workflow(client):
    t = _team(client)
    editor, publisher = t["editor"], t["publisher"]
    product = publish_product(editor, publisher)
    # a new version arrives and lands in the review queue once processed
    r = upload(editor, product["id"], make_pdf(4))
    assert r.status_code == 202
    new_file = r.json()["id"]
    drain()
    queue = editor.get("/admin/review-queue").json()
    assert [f["id"] for f in queue["files_ready_to_publish"]] == [new_file]
    # reviewer opens the sanitised copy (audited), then rejects it
    content = publisher.get(f"/admin/files/{new_file}/content")
    assert content.status_code == 200 and content.content.startswith(b"%PDF")
    assert content.headers["cache-control"] == "private, no-store"
    assert editor.post(f"/admin/files/{new_file}/reject", {"reason": "wrong exam year"}).status_code == 403
    r = publisher.post(f"/admin/files/{new_file}/reject", {"reason": "wrong exam year"})
    assert r.status_code == 200 and r.json()["status"] == "REJECTED"
    assert editor.get("/admin/review-queue").json()["files_ready_to_publish"] == []
    # only processing errors can be re-queued — a reviewer rejection cannot
    assert editor.post(f"/admin/files/{new_file}/rescan").status_code == 409
    # archive → restore → publish again
    assert publisher.post(f"/admin/products/{product['id']}/archive").json()["status"] == "ARCHIVED"
    assert publisher.post(f"/admin/products/{product['id']}/restore").json()["status"] == "DRAFT"
    assert publisher.post(f"/admin/products/{product['id']}/publish").json()["status"] == "PUBLISHED"
    # previews: list and withdraw from the public page
    r = editor.post(f"/admin/products/{product['id']}/previews", {"title": "Sample", "page_from": 1, "page_to": 1})
    assert r.status_code == 201, r.text
    pv = r.json()["id"]
    publisher.post(f"/admin/previews/{pv}/approve")
    assert client.get(API + f"/products/{product['slug']}/previews/{pv}/file").status_code == 200
    assert publisher.post(f"/admin/previews/{pv}/withdraw").json()["status"] == "DRAFT"
    assert client.get(API + f"/products/{product['slug']}/previews/{pv}/file").status_code == 404
    assert [p["id"] for p in editor.get(f"/admin/products/{product['id']}/previews").json()] == [pv]


def test_failed_file_can_be_rescanned(client):
    t = _team(client)
    product = publish_product(t["editor"], t["publisher"])
    file_id = upload(t["editor"], product["id"], make_pdf(2)).json()["id"]
    drain()
    with SessionLocal() as db:  # simulate an operational failure (scanner outage)
        db.execute(text("UPDATE product_files SET status='REJECTED', scan_status='ERROR', clean_object_key=NULL "
                        "WHERE id = :id"), {"id": file_id})
        db.commit()
    assert [f["id"] for f in t["editor"].get("/admin/review-queue").json()["files_failed_processing"]] == [file_id]
    r = t["editor"].post(f"/admin/files/{file_id}/rescan")
    assert r.status_code == 202 and r.json()["status"] == "QUARANTINED"
    drain()
    assert t["editor"].get(f"/admin/files/{file_id}").json()["status"] == "READY"


def test_job_categories_admin(client):
    publisher = make_staff(client, ["publisher"])
    created = publisher.post("/admin/job-categories", {"name": "Banking"}).json()
    r = publisher.patch(f"/admin/job-categories/{created['id']}", {"name": "Banking & Finance"})
    assert r.status_code == 200 and r.json()["slug"] == created["slug"]  # URLs stay stable
    assert any(c["name"] == "Banking & Finance" for c in publisher.get("/admin/job-categories").json())


# ---------------------------------------------------------------------------------------------- finance
def test_lost_webhook_is_resolved_by_manual_verification(client):
    t = _team(client)
    customer = make_customer(client)
    order = checkout(customer, [publish_product(t["editor"], t["publisher"])])
    payment = start_payment(customer, order["id"])
    fake().settle(payment["reference"])  # customer paid, but the webhook never arrives
    assert customer.get(f"/orders/{order['id']}").json()["status"] == "PENDING_PAYMENT"
    finance = t["finance_officer"]
    r = finance.post(f"/admin/payments/{payment['id']}/verify")
    assert r.status_code == 200 and r.json()["outcome"] == "succeeded", r.text
    assert customer.get(f"/orders/{order['id']}").json()["status"] == "PAID"
    detail = finance.get(f"/admin/payments/{payment['id']}").json()
    assert detail["payment"]["status"] == "SUCCEEDED" and detail["refunds"] == []
    # the editor has no financial authority at all
    assert t["editor"].post(f"/admin/payments/{payment['id']}/verify").status_code == 403


def test_webhook_inspection_and_reprocessing(client):
    t = _team(client)
    customer = make_customer(client)
    _, payment = pay(client, customer, [publish_product(t["editor"], t["publisher"])])
    finance = t["finance_officer"]
    events = finance.get(f"/admin/webhooks?reference={payment['reference']}").json()["items"]
    assert len(events) == 1 and events[0]["status"] == "PROCESSED"
    assert "customer" not in events[0]["payload"]["data"]  # minimised at rest
    assert finance.post(f"/admin/webhooks/{events[0]['id']}/reprocess").status_code == 409
    with SessionLocal() as db:
        db.execute(text("UPDATE webhook_events SET status='IGNORED', note='unknown reference'"))
        db.commit()
    r = finance.post(f"/admin/webhooks/{events[0]['id']}/reprocess")
    assert r.status_code == 200 and r.json()["status"] == "PROCESSED"  # idempotent: no double fulfilment
    assert len(customer.get("/me/entitlements").json()["items"]) == 1


def test_admin_cancels_unpaid_order_but_never_a_paid_one(client):
    t = _team(client)
    customer = make_customer(client)
    products = [publish_product(t["editor"], t["publisher"]) for _ in range(2)]
    unpaid = checkout(customer, [products[0]])
    r = t["support_officer"].post(f"/admin/orders/{unpaid['id']}/cancel", {"reason": "customer asked by phone"})
    assert r.status_code == 200 and r.json()["status"] == "CANCELLED"
    paid, _ = pay(client, customer, [products[1]])
    r = t["finance_officer"].post(f"/admin/orders/{paid['id']}/cancel", {"reason": "should use a refund"})
    assert r.status_code == 409 and r.json()["error"]["code"] == "ORDER_NOT_CANCELLABLE"


def test_refund_detail_and_sync_guard(client):
    t = _team(client)
    customer = make_customer(client)
    _, payment = pay(client, customer, [publish_product(t["editor"], t["publisher"], price_kobo=5_000_000)])
    finance = t["finance_officer"]
    finance.step_up()
    refund = finance.post(f"/payments/{payment['id']}/refunds", {"reason": "duplicate purchase"}, idem=key()).json()
    assert finance.get(f"/admin/refunds/{refund['id']}").json()["status"] == "PENDING_APPROVAL"
    r = finance.post(f"/admin/refunds/{refund['id']}/sync")
    assert r.status_code == 409 and r.json()["error"]["code"] == "REFUND_NOT_PROCESSING"


# ---------------------------------------------------------------------------------------------- fulfilment & receipts
def test_download_support_tools(client):
    t = _team(client)
    customer = make_customer(client)
    pay(client, customer, [publish_product(t["editor"], t["publisher"])])
    support, admin = t["support_officer"], t["administrator"]
    ents = support.get(f"/admin/entitlements?user_id={customer.user_id}").json()["items"]
    assert len(ents) == 1 and ents[0]["watermark_status"] == "READY"
    ent = ents[0]
    assert support.post(f"/admin/entitlements/{ent['id']}/extra-downloads",
                        {"additional": 3, "reason": "lost device"}).status_code == 403  # read-only role
    r = admin.post(f"/admin/entitlements/{ent['id']}/extra-downloads", {"additional": 3, "reason": "lost device"})
    assert r.status_code == 200 and r.json()["download_limit"] == ent["download_limit"] + 3
    r = admin.post(f"/admin/entitlements/{ent['id']}/regenerate")
    assert r.status_code == 202 and r.json()["watermark_status"] == "PENDING"
    drain()
    assert support.get(f"/admin/entitlements/{ent['id']}").json()["watermark_status"] == "READY"


def test_receipt_regeneration(client):
    t = _team(client)
    customer = make_customer(client)
    pay(client, customer, [publish_product(t["editor"], t["publisher"])])
    finance = t["finance_officer"]
    receipts = finance.get(f"/admin/receipts?user_id={customer.user_id}").json()["items"]
    assert len(receipts) == 1 and receipts[0]["generation_status"] == "GENERATED"
    r = finance.post(f"/admin/receipts/{receipts[0]['id']}/regenerate")
    assert r.status_code == 202 and r.json()["generation_status"] == "PENDING"
    drain()
    after = finance.get(f"/admin/receipts?user_id={customer.user_id}").json()["items"][0]
    assert after["generation_status"] == "GENERATED" and after["receipt_number"] == receipts[0]["receipt_number"]


# ---------------------------------------------------------------------------------------------- accounts
def test_account_security_operations(client, mail):
    admin = make_staff(client, ["administrator"])
    customer = make_customer(client)
    with SessionLocal() as db:
        db.execute(update(User).where(User.id == customer.user_id)
                   .values(failed_login_count=10, locked_until=utcnow() + timedelta(hours=1)))
        db.commit()
    assert client.post(API + "/auth/login", json={"email": customer.email, "password": PASSWORD,
                                                  "client": "api"}).status_code != 200
    assert admin.post(f"/admin/users/{customer.user_id}/unlock").status_code == 200
    assert client.post(API + "/auth/login", json={"email": customer.email, "password": PASSWORD,
                                                  "client": "api"}).status_code == 200
    # password reset is e-mailed; staff never handle the password
    assert admin.post(f"/admin/users/{customer.user_id}/password-reset").status_code == 202
    drain()
    assert any(m.to == customer.email and "reset" in m.text.lower() for m in mail.outbox)
    # MFA reset needs a fresh step-up and signs the target out everywhere
    staff = make_staff(client, ["editor"])
    _expire_step_up(admin)
    assert admin.post(f"/admin/users/{staff.user_id}/mfa/reset", {"reason": "lost phone"}).status_code == 403
    admin.step_up()
    r = admin.post(f"/admin/users/{staff.user_id}/mfa/reset", {"reason": "lost phone"})
    assert r.status_code == 200 and r.json()["mfa_enabled"] is False
    assert staff.get("/me").status_code == 401
    assert admin.post(f"/admin/users/{admin.user_id}/unlock").status_code == 403  # never on yourself


def test_customer_overview_respects_permissions(client):
    t = _team(client)
    customer = make_customer(client)
    pay(client, customer, [publish_product(t["editor"], t["publisher"])])
    support = t["support_officer"].get(f"/admin/users/{customer.user_id}/overview").json()
    assert support["orders"]["total"] == 1 and support["entitlements"]["total"] == 1
    assert support["payments"] is None  # support staff do not see payment records
    admin = t["administrator"].get(f"/admin/users/{customer.user_id}/overview").json()
    assert admin["orders"] is None and admin["payments"] is None  # administrators hold no financial permissions


def test_erasure_request_is_fulfilled_end_to_end(client):
    t = _team(client)
    customer = make_customer(client)
    pay(client, customer, [publish_product(t["editor"], t["publisher"])])
    req = customer.post("/me/deletion-request", {"confirm": True, "reason": "please delete me"}).json()
    admin = t["administrator"]
    body = {"reason": "verified DSAR", "support_request_id": req["id"], "confirm": True}
    _expire_step_up(admin)
    assert admin.post(f"/admin/users/{customer.user_id}/erase", body).status_code == 403  # step-up first
    admin.step_up()
    export = admin.get(f"/admin/users/{customer.user_id}/data-export")
    assert export.status_code == 200 and export.json()["profile"]["email"] == customer.email
    r = admin.post(f"/admin/users/{customer.user_id}/erase", body)
    assert r.status_code == 200, r.text
    assert "orders" in r.json()["retained"]
    with SessionLocal() as db:
        u = db.get(User, customer.user_id)
        assert u.status == "DELETED" and u.email.endswith("@deleted.invalid") and u.full_name is None
        assert db.execute(text("SELECT count(*) FROM orders WHERE user_id = :u"), {"u": u.id}).scalar() == 1
        from app.modules.notifications.models import Notification
        from app.modules.operations.models import SupportRequest

        assert {n.recipient for n in db.scalars(select(Notification).where(Notification.user_id == u.id))} <= {"erased"}
        tickets = list(db.scalars(select(SupportRequest).where(SupportRequest.user_id == u.id)))
        assert all(s.message == "[erased]" for s in tickets) and tickets[0].status == "RESOLVED"
    assert client.post(API + "/auth/login", json={"email": customer.email, "password": PASSWORD,
                                                  "client": "api"}).status_code != 200
    # staff accounts cannot be erased until their privileged roles are removed
    r = admin.post(f"/admin/users/{t['editor'].user_id}/erase", body)
    assert r.status_code == 409 and r.json()["error"]["code"] == "PRIVILEGED_ACCOUNT"


# ---------------------------------------------------------------------------------------------- support & dashboard
def test_support_desk_tools(client, mail):
    t = _team(client)
    customer = make_customer(client)
    ticket = customer.post("/support/requests", {"category": "download", "subject": "Cannot download",
                                                 "message": "The download button fails every time."}).json()
    support = t["support_officer"]
    assert support.get(f"/admin/support/requests/{ticket['id']}").json()["message"].startswith("The download")
    r = support.post(f"/admin/support/requests/{ticket['id']}/assign", {"assignee_id": str(t["editor"].user_id)})
    assert r.status_code == 409  # editors are not support staff
    r = support.post(f"/admin/support/requests/{ticket['id']}/assign", {"assignee_id": str(support.user_id)})
    assert r.status_code == 200 and r.json()["status"] == "IN_PROGRESS"
    assert support.get(f"/admin/support/requests?category=download&assigned_to={support.user_id}").json()["total"] == 1
    drain()
    log = support.get(f"/admin/notifications?user_id={customer.user_id}")
    assert log.status_code == 200
    assert t["editor"].get("/admin/notifications").status_code == 403


def test_dashboard_is_scoped_to_role(client):
    t = _team(client)
    finance = t["finance_officer"].get("/admin/dashboard").json()
    assert finance["finance"] is not None and finance["materials"] is None and finance["operations"] is None
    editor = t["editor"].get("/admin/dashboard").json()
    assert editor["materials"] is not None and editor["finance"] is None
    assert make_customer(client).get("/admin/dashboard").status_code == 403
