from __future__ import annotations

import uuid

from sqlalchemy import select

from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff

ADMIN = "/admin/academic/examinations"
PUBLIC = "/academic/examinations"


def setup_exam(staff):
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    body = staff.post("/admin/academic/examination-bodies", {"code": "JAMB", "name": "JAMB"}).json()
    exam = staff.post(ADMIN, {"body_id": body["id"], "code": "UTME", "name": "UTME"})
    assert exam.status_code == 201
    return country, body, exam.json()


def test_discovery_parent_archiving_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, body, exam = setup_exam(staff)
    assert client.get(API + PUBLIC).json()["total"] == 0
    link = f"/admin/academic/examination-bodies/{body['id']}/countries/{country['id']}"
    assert staff.client.put(API + link, headers=staff.headers(), json={"status": "ACTIVE"}).status_code == 200
    response = client.get(API + PUBLIC, params={"body_id": body["id"]})
    assert response.json()["total"] == 1 and response.json()["items"][0]["id"] == exam["id"]
    assert client.get(API + PUBLIC, params={"body_id": str(uuid.uuid4())}).json()["total"] == 0
    assert staff.patch(f"{ADMIN}/{exam['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    assert staff.get(ADMIN).json()["total"] == 1
    assert staff.patch(f"{ADMIN}/{exam['id']}", {"status": "ACTIVE"}).status_code == 200
    assert staff.patch(f"/admin/academic/examination-bodies/{body['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    assert staff.patch(f"/admin/academic/examination-bodies/{body['id']}", {"status": "ACTIVE"}).status_code == 200
    assert staff.client.put(API + link, headers=staff.headers(), json={"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    assert staff.client.put(API + link, headers=staff.headers(), json={"status": "ACTIVE"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 1
    assert staff.patch(f"/admin/academic/countries/{country['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.academic_examinations.created", "academic.academic_examinations.updated"} <= actions


def test_validation_and_scoped_uniqueness(client):
    staff = make_staff(client, ["publisher"])
    _, body, exam = setup_exam(staff)
    data = {"body_id": body["id"], "code": "UTME", "name": "Duplicate"}
    assert staff.post(ADMIN, data).status_code == 409
    other = staff.post("/admin/academic/examination-bodies", {"code": "OTHER", "name": "Other"}).json()
    assert staff.post(ADMIN, {**data, "body_id": other["id"]}).status_code == 201
    assert staff.post(ADMIN, {**data, "body_id": str(uuid.uuid4())}).status_code == 404
    assert staff.post(ADMIN, {**data, "code": "bad code"}).status_code == 422
    assert staff.post(ADMIN, {**data, "status": "ACTIVE"}).status_code == 422
    assert staff.patch(f"{ADMIN}/{exam['id']}", {"body_id": other["id"]}).status_code == 422
    assert staff.patch(f"{ADMIN}/{exam['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{ADMIN}/{uuid.uuid4()}", {"name": "Unknown"}).status_code == 404
    assert client.get(API + PUBLIC, params={"page_size": 101}).status_code == 422
    assert staff.get(ADMIN).json()["total"] == 2


def test_management_denies_unprivileged_users(client):
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    data = {"body_id": str(uuid.uuid4()), "code": "UTME", "name": "UTME"}
    assert client.post(API + ADMIN, json=data).status_code == 401
    assert customer.post(ADMIN, data).status_code == 403
    assert editor.post(ADMIN, data).status_code == 403
    create_user("exam-publisher@example.com", roles=["publisher"])
    token = login(client, "exam-publisher@example.com")["access_token"]
    response = client.post(API + ADMIN, headers={"Authorization": f"Bearer {token}"}, json=data)
    assert response.status_code == 403 and response.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"
