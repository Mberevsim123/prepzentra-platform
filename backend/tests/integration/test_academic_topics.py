from __future__ import annotations

import uuid

from sqlalchemy import select

from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_subjects import put_link, setup_catalogue

TOPICS = "/admin/academic/topics"
SUBTOPICS = "/admin/academic/subtopics"


def make_topic(staff, subject_id):
    response = staff.post(TOPICS, {"subject_id": subject_id, "code": "TOPIC", "name": "Topic"})
    assert response.status_code == 201
    topic = response.json()
    response = staff.post(SUBTOPICS, {"topic_id": topic["id"], "code": "SUBTOPIC", "name": "Subtopic"})
    assert response.status_code == 201
    return topic, response.json()


def test_visibility_archive_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, body, exam, subject, body_link = setup_catalogue(staff)
    topic, subtopic = make_topic(staff, subject["id"])
    assert client.get(API + "/academic/topics").json()["total"] == 0
    assert client.get(API + "/academic/subtopics").json()["total"] == 0
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert client.get(API + "/academic/topics", params={"subject_id": subject["id"]}).json()["total"] == 1
    assert client.get(API + "/academic/subtopics", params={"topic_id": topic["id"]}).json()["total"] == 1
    assert client.get(API + "/academic/topics", params={"subject_id": str(uuid.uuid4())}).json()["total"] == 0
    for path in (f"{TOPICS}/{topic['id']}", f"/admin/academic/subjects/{subject['id']}",
                 f"/admin/academic/examinations/{exam['id']}",
                 f"/admin/academic/examination-bodies/{body['id']}", f"/admin/academic/countries/{country['id']}"):
        assert staff.patch(path, {"status": "ARCHIVED"}).status_code == 200
        assert client.get(API + "/academic/topics").json()["total"] == 0
        assert client.get(API + "/academic/subtopics").json()["total"] == 0
        assert staff.patch(path, {"status": "ACTIVE"}).status_code == 200
    assert staff.patch(f"{SUBTOPICS}/{subtopic['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + "/academic/topics").json()["total"] == 1
    assert client.get(API + "/academic/subtopics").json()["total"] == 0
    assert staff.get(SUBTOPICS).json()["total"] == 1
    assert staff.patch(f"{SUBTOPICS}/{subtopic['id']}", {"status": "ACTIVE"}).status_code == 200
    assert put_link(staff, exam["id"], subject["id"], "ARCHIVED").status_code == 200
    assert client.get(API + "/academic/topics").json()["total"] == 0
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert staff.client.put(API + body_link, headers=staff.headers(), json={"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + "/academic/topics").json()["total"] == 0
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.academic_topics.created", "academic.academic_topics.updated",
            "academic.academic_subtopics.created", "academic.academic_subtopics.updated"} <= actions


def test_scoping_validation_and_pagination(client):
    staff = make_staff(client, ["publisher"])
    _, _, exam, subject, _ = setup_catalogue(staff)
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    topic, subtopic = make_topic(staff, subject["id"])
    assert staff.post(TOPICS, {"subject_id": subject["id"], "code": "TOPIC", "name": "Duplicate"}).status_code == 409
    assert staff.post(SUBTOPICS, {"topic_id": topic["id"], "code": "SUBTOPIC", "name": "Duplicate"}).status_code == 409
    assert staff.post(TOPICS, {"subject_id": str(uuid.uuid4()), "code": "X", "name": "Missing"}).status_code == 404
    assert staff.post(SUBTOPICS, {"topic_id": str(uuid.uuid4()), "code": "X", "name": "Missing"}).status_code == 404
    assert staff.post(TOPICS, {"subject_id": subject["id"], "code": "bad code", "name": "Invalid"}).status_code == 422
    assert staff.patch(f"{TOPICS}/{topic['id']}", {"subject_id": str(uuid.uuid4())}).status_code == 422
    assert staff.patch(f"{SUBTOPICS}/{subtopic['id']}", {"name": None}).status_code == 422
    other_topic = staff.post(TOPICS, {"subject_id": subject["id"], "code": "OTHER", "name": "Other"})
    assert other_topic.status_code == 201
    assert staff.post(SUBTOPICS, {"topic_id": other_topic.json()["id"], "code": "SUBTOPIC", "name": "Other"}).status_code == 201
    page = client.get(API + "/academic/topics", params={"page_size": 1}).json()
    assert page["total"] == 2 and len(page["items"]) == 1
    assert client.get(API + "/academic/subtopics", params={"page_size": 101}).status_code == 422
    hidden_subject = staff.post("/admin/academic/subjects", {"code": "HIDDEN", "name": "Hidden"}).json()
    hidden_topic, _ = make_topic(staff, hidden_subject["id"])
    assert client.get(API + "/academic/topics", params={"subject_id": hidden_subject["id"]}).json()["total"] == 0
    assert client.get(API + "/academic/subtopics", params={"topic_id": hidden_topic["id"]}).json()["total"] == 0


def test_management_requires_permission_and_mfa(client):
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    data = {"subject_id": str(uuid.uuid4()), "code": "X", "name": "Test"}
    assert client.post(API + TOPICS, json=data).status_code == 401
    assert customer.post(TOPICS, data).status_code == 403
    assert editor.post(TOPICS, data).status_code == 403
    create_user("topic-publisher@example.com", roles=["publisher"])
    token = login(client, "topic-publisher@example.com")["access_token"]
    response = client.post(API + TOPICS, headers={"Authorization": f"Bearer {token}"}, json=data)
    assert response.status_code == 403 and response.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"
