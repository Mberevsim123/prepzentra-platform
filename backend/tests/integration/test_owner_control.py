"""Owner control (decision of 2026-12-30): the super admin alone assigns roles, may approve their own plans, syllabuses
and evidence, and needs no second factor. Everyone else keeps MFA and independent review."""

from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, text
from sqlalchemy.exc import IntegrityError

from app.modules.academic.models import AcademicEvidence, SyllabusVersion
from app.modules.audit.models import AuditEvent
from app.modules.subscriptions.models import ExamSubscriptionPlan
from tests.db import SessionLocal
from tests.helpers import ApiUser, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE, make_payload
from tests.integration.test_academic_syllabus import VERSIONS, setup_version
from tests.integration.test_exam_subscription_plans import PATH, PLAN

STAFF_ROLES = ["editor", "publisher", "finance_officer", "support_officer", "administrator", "audit_reader"]


def owner_without_mfa(client) -> ApiUser:
    email = "owner-control@example.com"
    uid = create_user(email, roles=["super_admin"])
    data = login(client, email)
    assert data["mfa_required"] is False
    return ApiUser(client=client, user_id=uid, email=email, token=data["access_token"])


def approval_details(item_id: str, action: str):
    with SessionLocal() as db:
        return db.scalar(select(AuditEvent.details).where(AuditEvent.resource_id == item_id, AuditEvent.action == action))


@pytest.mark.parametrize("role", STAFF_ROLES)
def test_no_staff_role_can_assign_roles_or_create_staff(client, role):
    staff = make_staff(client, [role])
    target = make_customer(client)
    for action in ("assign", "remove"):
        body = {"role": "editor", "action": action}
        assert staff.post(f"/admin/users/{target.user_id}/roles", body).status_code == 403
    new = {"email": "new-staff@example.com", "full_name": "New Staff", "roles": ["editor"]}
    assert staff.post("/admin/staff", new).status_code == 403
    assert staff.get("/admin/roles").status_code == 403


def test_a_stray_permission_grant_does_not_allow_role_assignment(client):
    grant = ("INSERT INTO role_permissions (role_id, permission_id) SELECT r.id, p.id FROM roles r, permissions p "
             "WHERE r.name = 'administrator' AND p.code = 'roles.assign'")
    undo = ("DELETE FROM role_permissions WHERE role_id = (SELECT id FROM roles WHERE name = 'administrator') "
            "AND permission_id = (SELECT id FROM permissions WHERE code = 'roles.assign')")
    with SessionLocal() as db:
        db.execute(text(grant))
        db.commit()
    try:
        admin = make_staff(client, ["administrator"])
        target = make_customer(client)
        new = {"email": "new-staff@example.com", "full_name": "New Staff", "roles": ["editor"]}
        for path, body in ((f"/admin/users/{target.user_id}/roles", {"role": "editor"}), ("/admin/staff", new)):
            r = admin.post(path, body)
            assert r.status_code == 403 and r.json()["error"]["code"] == "SUPER_ADMIN_REQUIRED", path
    finally:
        with SessionLocal() as db:  # roles and permissions survive between tests
            db.execute(text(undo))
            db.commit()


def test_owner_approves_own_records_without_mfa_and_it_is_recorded(client):
    owner = owner_without_mfa(client)

    plan = owner.post(PATH, PLAN)
    assert plan.status_code == 201, plan.text
    approved = owner.post(f"{PATH}/{plan.json()['id']}/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED" and approved.json()["owner_approved"] is True
    assert approval_details(plan.json()["id"], "exam_subscription.plan.approved") == {"owner_approved": True}

    _, _, topic, _, version = setup_version(owner)
    path = f"{VERSIONS}/{version['id']}"
    assert owner.post(path + "/approve").status_code == 409  # approval rules other than independence still apply
    assert owner.put(f"{path}/topics/{topic['id']}").status_code == 204
    approved = owner.post(path + "/approve")
    assert approved.status_code == 200 and approved.json()["owner_approved"] is True
    assert approval_details(version["id"], "academic.syllabus.approved") == {"owner_approved": True}

    evidence = owner.post(EVIDENCE, make_payload(version["id"]))
    assert evidence.status_code == 201, evidence.text
    attested = owner.post(f"{EVIDENCE}/{evidence.json()['id']}/attest")
    assert attested.status_code == 200 and attested.json()["owner_approved"] is True
    assert approval_details(evidence.json()["id"], "academic.evidence.attested") == {"owner_approved": True}
    withdrawn = owner.post(f"{EVIDENCE}/{evidence.json()['id']}/withdraw")
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "WITHDRAWN"


def test_owner_review_of_someone_elses_plan_is_an_ordinary_approval(client):
    owner = owner_without_mfa(client)
    author = make_staff(client, ["finance_officer"])
    plan = author.post(PATH, PLAN).json()
    assert author.post(f"{PATH}/{plan['id']}/approve").status_code == 403
    approved = owner.post(f"{PATH}/{plan['id']}/approve")
    assert approved.status_code == 200 and approved.json()["owner_approved"] is False


def test_database_refuses_an_unmarked_self_approval(client):
    author = make_staff(client, ["super_admin"])
    plan = author.post(PATH, PLAN).json()
    *_, version = setup_version(author)
    evidence = author.post(EVIDENCE, make_payload(version["id"])).json()
    for model, item, status in ((ExamSubscriptionPlan, plan, "APPROVED"), (SyllabusVersion, version, "APPROVED"),
                                (AcademicEvidence, evidence, "ATTESTED")):
        with SessionLocal() as db:
            row = db.get(model, uuid.UUID(item["id"]))
            row.status, row.reviewed_by, row.reviewed_at = status, author.user_id, row.created_at
            with pytest.raises(IntegrityError):
                db.flush()
            db.rollback()
