from __future__ import annotations

import uuid

from sqlalchemy import select

from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff

SUBJECTS = "/admin/academic/subjects"
EXAMS = "/admin/academic/examinations"
PUBLIC = "/academic/subjects"


def setup_catalogue(staff):
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    body = staff.post("/admin/academic/examination-bodies", {"code": "TEST", "name": "Test body"}).json()
    body_link = f"/admin/academic/examination-bodies/{body['id']}/countries/{country['id']}"
    assert staff.client.put(API + body_link, headers=staff.headers(), json={"status": "ACTIVE"}).status_code == 200
    exam = staff.post(EXAMS, {"body_id": body["id"], "code": "EXAM", "name": "Exam"}).json()
    response = staff.post(SUBJECTS, {"code": "MATHEMATICS", "name": "Mathematics"})
    assert response.status_code == 201
    return country, body, exam, response.json(), body_link


def put_link(staff, exam_id, subject_id, status):
    return staff.client.put(API + f"{EXAMS}/{exam_id}/subjects/{subject_id}",
                            headers=staff.headers(), json={"status": status})


def test_subject_discovery_archiving_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, body, exam, subject, body_link = setup_catalogue(staff)
    assert client.get(API + PUBLIC).json()["total"] == 0
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert staff.get(f"{EXAMS}/{exam['id']}/subjects").json()["total"] == 1
    page = client.get(API + PUBLIC, params={"examination_id": exam["id"]}).json()
    assert page["total"] == 1 and page["items"][0]["id"] == subject["id"]
    assert client.get(API + PUBLIC, params={"examination_id": str(uuid.uuid4())}).json()["total"] == 0
    assert put_link(staff, exam["id"], subject["id"], "ARCHIVED").status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    assert staff.get(SUBJECTS, params={"examination_id": exam["id"]}).json()["total"] == 1
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    for path in (f"{SUBJECTS}/{subject['id']}", f"{EXAMS}/{exam['id']}",
                 f"/admin/academic/examination-bodies/{body['id']}",
                 f"/admin/academic/countries/{country['id']}"):
        assert staff.patch(path, {"status": "ARCHIVED"}).status_code == 200
        assert client.get(API + PUBLIC).json()["total"] == 0
        assert staff.patch(path, {"status": "ACTIVE"}).status_code == 200
        assert client.get(API + PUBLIC).json()["total"] == 1
    assert staff.client.put(API + body_link, headers=staff.headers(), json={"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 0
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.academic_subjects.created", "academic.academic_subjects.updated",
            "academic.examination_subject.updated"} <= actions


def test_multiple_exams_validation_and_pagination(client):
    staff = make_staff(client, ["publisher"])
    _, body, exam, subject, _ = setup_catalogue(staff)
    second = staff.post(EXAMS, {"body_id": body["id"], "code": "OTHER", "name": "Other"}).json()
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert put_link(staff, second["id"], subject["id"], "ACTIVE").status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 1
    assert client.get(API + PUBLIC, params={"examination_id": second["id"]}).json()["total"] == 1
    inactive_body = staff.post("/admin/academic/examination-bodies", {"code": "UNLINKED", "name": "Unlinked"}).json()
    hidden_exam = staff.post(EXAMS, {"body_id": inactive_body["id"], "code": "HIDDEN", "name": "Hidden"}).json()
    hidden_subject = staff.post(SUBJECTS, {"code": "HIDDEN", "name": "Hidden"}).json()
    assert put_link(staff, hidden_exam["id"], hidden_subject["id"], "ACTIVE").status_code == 200
    assert client.get(API + PUBLIC).json()["total"] == 1
    assert client.get(API + PUBLIC, params={"examination_id": hidden_exam["id"]}).json()["total"] == 0
    assert staff.post(SUBJECTS, {"code": "MATHEMATICS", "name": "Duplicate"}).status_code == 409
    assert staff.post(SUBJECTS, {"code": "bad code", "name": "Bad"}).status_code == 422
    assert staff.post(SUBJECTS, {"code": "SCIENCE", "name": "Science", "status": "ACTIVE"}).status_code == 422
    second_subject = staff.post(SUBJECTS, {"code": "SCIENCE", "name": "Science"}).json()
    assert put_link(staff, exam["id"], second_subject["id"], "ACTIVE").status_code == 200
    page = client.get(API + PUBLIC, params={"page_size": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    assert staff.patch(f"{SUBJECTS}/{subject['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{SUBJECTS}/{uuid.uuid4()}", {"name": "Unknown"}).status_code == 404
    assert put_link(staff, exam["id"], str(uuid.uuid4()), "ACTIVE").status_code == 404
    assert put_link(staff, str(uuid.uuid4()), subject["id"], "ACTIVE").status_code == 404
    assert client.get(API + PUBLIC, params={"page_size": 101}).status_code == 422
    assert client.get(API + PUBLIC, params={"examination_id": "invalid"}).status_code == 422


def test_subject_management_requires_permission_and_mfa(client):
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    data = {"code": "SCIENCE", "name": "Science"}
    assert client.post(API + SUBJECTS, json=data).status_code == 401
    assert customer.post(SUBJECTS, data).status_code == 403
    assert editor.post(SUBJECTS, data).status_code == 403
    create_user("subject-publisher@example.com", roles=["publisher"])
    token = login(client, "subject-publisher@example.com")["access_token"]
    response = client.post(API + SUBJECTS, headers={"Authorization": f"Bearer {token}"}, json=data)
    assert response.status_code == 403 and response.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"
