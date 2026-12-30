from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

from sqlalchemy import func, select

from app.core.config import settings
from app.modules.audit.models import AuditEvent
from app.modules.subscriptions.models import ExamSubscriptionPlan
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.subscriptions import seed_exams

PATH = "/admin/exam-subscription-plans"
PLAN = {"name": "Practice draft", "price_kobo": 120000, "duration_days": 30}


def offered(client) -> list[str]:
    """Plans the public can buy, with the examinations set up so that an empty list means something."""
    seed_exams()
    return [p["id"] for p in client.get(API + "/exam-subscription-plans").json()]


def test_create_and_list_drafts_are_restricted_and_audited(client):
    customer = make_customer(client)
    publisher = make_staff(client, ["publisher"])
    support = make_staff(client, ["support_officer"])
    finance = make_staff(client, ["finance_officer"])
    assert client.post(API + PATH, json=PLAN).status_code == 401
    assert customer.post(PATH, PLAN).status_code == 403
    assert publisher.post(PATH, PLAN).status_code == 403
    assert support.post(PATH, PLAN).status_code == 403
    response = finance.post(PATH, PLAN)
    assert response.status_code == 201, response.text
    item = response.json()
    assert item["status"] == "DRAFT" and item["currency"] == "NGN"
    assert item["created_by"] == str(finance.user_id)
    assert finance.get(PATH).json()["items"][0]["id"] == item["id"]
    assert offered(client) == []  # a draft is never on sale
    with SessionLocal() as db:
        event = db.scalar(select(AuditEvent).where(AuditEvent.resource_id == item["id"]))
        assert event.action == "exam_subscription.plan.created"
        assert event.actor_id == finance.user_id


def test_plan_validation_and_mfa(client, monkeypatch):
    finance = make_staff(client, ["finance_officer"])
    for data in (
        {**PLAN, "name": "  "},
        {**PLAN, "price_kobo": 1.5},
        {**PLAN, "price_kobo": 0},
        {**PLAN, "duration_days": True},
        {**PLAN, "duration_days": 0},
        {**PLAN, "status": "ACTIVE"},
        {**PLAN, "currency": "USD"},
    ):
        assert finance.post(PATH, data).status_code == 422
    create_user("finance-no-mfa@example.com", roles=["finance_officer"])
    token = login(client, "finance-no-mfa@example.com")["access_token"]
    result = client.post(API + PATH, headers={"Authorization": f"Bearer {token}"}, json=PLAN)
    assert result.status_code == 403
    create_user("subscription-owner@example.com", roles=["super_admin"])
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", False)
    owner_token = login(client, "subscription-owner@example.com")["access_token"]
    result = client.post(API + PATH, headers={"Authorization": f"Bearer {owner_token}"}, json=PLAN)
    assert result.status_code == 403  # the owner's exemption is a setting, not a gap
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ExamSubscriptionPlan)) == 0


def test_audit_failure_rolls_back_creation(client, monkeypatch):
    from app.modules.subscriptions import repository

    finance = make_staff(client, ["finance_officer"])

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    import pytest

    with pytest.raises(RuntimeError, match="audit unavailable"):
        finance.post(PATH, PLAN)
    with SessionLocal() as db:
        assert db.scalar(select(func.count()).select_from(ExamSubscriptionPlan)) == 0


def test_independent_plan_review_and_archive(client):
    author = make_staff(client, ["finance_officer"])
    reviewer = make_staff(client, ["finance_officer"])
    item = author.post(PATH, PLAN).json()
    path = f"{PATH}/{item['id']}"
    assert author.post(path + "/approve").status_code == 403
    assert reviewer.post(path + "/archive").status_code == 409
    approved = reviewer.post(path + "/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED"
    assert approved.json()["reviewed_by"] == str(reviewer.user_id)
    assert reviewer.post(path + "/approve").status_code == 409
    assert offered(client) == [item["id"]]
    archived = author.post(path + "/archive")
    assert archived.status_code == 200 and archived.json()["status"] == "ARCHIVED"
    assert offered(client) == []
    assert reviewer.post(path + "/approve").status_code == 409
    with SessionLocal() as db:
        events = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == item["id"])))
    assert {
        "exam_subscription.plan.created",
        "exam_subscription.plan.approved",
        "exam_subscription.plan.archived",
    } <= events


def test_concurrent_review_has_one_winner(client):
    author = make_staff(client, ["finance_officer"])
    first = make_staff(client, ["finance_officer"])
    second = make_staff(client, ["finance_officer"])
    item = author.post(PATH, PLAN).json()
    path = f"{PATH}/{item['id']}/approve"
    with ThreadPoolExecutor(max_workers=2) as executor:
        statuses = list(executor.map(lambda staff: staff.post(path).status_code, (first, second)))
    assert sorted(statuses) == [200, 409]


def test_review_audit_failure_rolls_back_transition(client, monkeypatch):
    import pytest

    from app.modules.subscriptions import repository

    author = make_staff(client, ["finance_officer"])
    reviewer = make_staff(client, ["finance_officer"])
    item = author.post(PATH, PLAN).json()

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{PATH}/{item['id']}/approve")
    with SessionLocal() as db:
        persisted = db.get(ExamSubscriptionPlan, uuid.UUID(item["id"]))
        assert persisted.status == "DRAFT" and persisted.reviewed_by is None


def test_exam_scopes_validate_and_recheck_before_approval(client):
    from tests.integration.test_academic_subjects import setup_catalogue

    publisher = make_staff(client, ["publisher"])
    _, body, exam, _, _ = setup_catalogue(publisher)
    author = make_staff(client, ["finance_officer"])
    reviewer = make_staff(client, ["finance_officer"])
    exam_id = exam["id"]
    for scope in (
        {"scope_kind": "ALL", "examination_ids": [exam_id]},
        {"scope_kind": "SELECTED", "examination_ids": []},
        {"scope_kind": "SELECTED", "examination_ids": [exam_id, exam_id]},
    ):
        assert author.post(PATH, {**PLAN, **scope}).status_code == 422
    missing = author.post(PATH, {**PLAN, "scope_kind": "SELECTED", "examination_ids": [str(uuid.uuid4())]})
    assert missing.status_code == 409
    created = author.post(PATH, {**PLAN, "scope_kind": "SELECTED", "examination_ids": [exam_id]})
    assert created.status_code == 201, created.text
    plan_id = created.json()["id"]
    assert created.json()["scope_kind"] == "SELECTED"
    assert author.get(f"{PATH}/{plan_id}/scope").json() == {
        "plan_id": plan_id,
        "scope_kind": "SELECTED",
        "examination_ids": [exam_id],
    }
    assert publisher.get(f"{PATH}/{plan_id}/scope").status_code == 403
    assert (
        publisher.patch(
            f"/admin/academic/examination-bodies/{body['id']}", {"status": "ARCHIVED"}
        ).status_code
        == 200
    )
    assert reviewer.post(f"{PATH}/{plan_id}/approve").status_code == 409
    assert (
        publisher.patch(f"/admin/academic/examination-bodies/{body['id']}", {"status": "ACTIVE"}).status_code
        == 200
    )
    assert reviewer.post(f"{PATH}/{plan_id}/approve").status_code == 200
    default = author.post(PATH, PLAN)
    assert default.status_code == 201 and default.json()["scope_kind"] == "ALL"
    assert author.get(f"{PATH}/{default.json()['id']}/scope").json()["examination_ids"] == []
