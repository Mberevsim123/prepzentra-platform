from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.modules.academic import repository
from app.modules.academic.models import SyllabusVersion
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_subjects import put_link, setup_catalogue

VERSIONS = "/admin/academic/syllabus-versions"


def setup_version(staff):
    _, _, exam, subject, _ = setup_catalogue(staff)
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    topic = staff.post("/admin/academic/topics", {"subject_id": subject["id"], "code": "T1", "name": "Topic"}).json()
    data = {"examination_id": exam["id"], "subject_id": subject["id"], "version": "2026-test",
            "source_reference": "test source", "rights_reference": "test rights record"}
    response = staff.post(VERSIONS, data)
    assert response.status_code == 201, response.text
    return exam, subject, topic, data, response.json()


def test_version_review_immutability_and_audit(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    exam, subject, topic, data, version = setup_version(author)
    path = f"{VERSIONS}/{version['id']}"
    topic_path = f"{path}/topics/{topic['id']}"
    assert version["status"] == "DRAFT" and version["reviewed_by"] is None
    assert author.post(VERSIONS, data).status_code == 409
    assert reviewer.post(path + "/approve").status_code == 409
    assert author.post(path + "/approve").status_code == 403
    assert reviewer.put(topic_path).status_code == 403
    assert author.put(topic_path).status_code == 204
    assert author.put(topic_path).status_code == 204
    assert author.get(path + "/topics").json()["total"] == 1
    assert author.delete(topic_path).status_code == 204
    assert author.get(path + "/topics").json()["total"] == 0
    assert author.put(topic_path).status_code == 204
    approved = reviewer.post(path + "/approve")
    assert approved.status_code == 200, approved.text
    assert approved.json()["status"] == "APPROVED" and approved.json()["reviewed_by"] == str(reviewer.user_id)
    assert author.put(topic_path).status_code == 409
    assert author.delete(topic_path).status_code == 409
    assert reviewer.post(path + "/approve").status_code == 409
    assert reviewer.post(path + "/archive").json()["status"] == "ARCHIVED"
    assert reviewer.post(path + "/archive").status_code == 409
    assert author.get(VERSIONS, params={"examination_id": exam["id"], "subject_id": subject["id"]}).json()["total"] == 1
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action)))
    assert {"academic.syllabus.created", "academic.syllabus.topic_added", "academic.syllabus.topic_removed",
            "academic.syllabus.approved", "academic.syllabus.archived"} <= actions


def test_validation_access_and_review_gates(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    customer = make_customer(client)
    exam, subject, topic, data, version = setup_version(author)
    path = f"{VERSIONS}/{version['id']}"
    assert client.get(API + VERSIONS).status_code == 401
    assert customer.get(VERSIONS).status_code == 403
    create_user("syllabus-publisher@example.com", roles=["publisher"])
    token = login(client, "syllabus-publisher@example.com")["access_token"]
    assert client.get(API + VERSIONS, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.get(API + "/academic/syllabus-versions").status_code == 404
    assert author.post(VERSIONS, {**data, "status": "APPROVED"}).status_code == 422
    assert author.post(VERSIONS, {**data, "rights_reference": " "}).status_code == 422
    assert author.post(VERSIONS, {**data, "subject_id": str(uuid.uuid4())}).status_code == 404
    assert reviewer.post(path + "/archive").status_code == 409
    other = author.post("/admin/academic/subjects", {"code": "OTHER", "name": "Other"}).json()
    other_topic = author.post("/admin/academic/topics", {"subject_id": other["id"], "code": "OTHER", "name": "Other"}).json()
    assert author.put(f"{path}/topics/{other_topic['id']}").status_code == 404
    assert author.put(f"{path}/topics/{topic['id']}").status_code == 204
    assert author.patch(f"/admin/academic/topics/{topic['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(path + "/approve").status_code == 409
    assert author.patch(f"/admin/academic/topics/{topic['id']}", {"status": "ACTIVE"}).status_code == 200
    assert put_link(author, exam["id"], subject["id"], "ARCHIVED").status_code == 200
    assert reviewer.post(path + "/approve").status_code == 409
    assert author.post(VERSIONS, {**data, "version": "other"}).status_code == 409
    assert author.get(VERSIONS, params={"page_size": 101}).status_code == 422


def test_concurrent_approval_and_mapping_are_serialized(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, subject, first, _, version = setup_version(author)
    second = author.post("/admin/academic/topics", {"subject_id": subject["id"], "code": "T2", "name": "Second"}).json()
    path = f"{VERSIONS}/{version['id']}"
    assert author.put(f"{path}/topics/{first['id']}").status_code == 204
    with ThreadPoolExecutor(max_workers=2) as pool:
        add = pool.submit(author.put, f"{path}/topics/{second['id']}")
        approve = pool.submit(reviewer.post, path + "/approve")
        added, reviewed = add.result(), approve.result()
    assert reviewed.status_code == 200
    assert added.status_code in (204, 409)
    ids = {item["topic_id"] for item in author.get(path + "/topics").json()["items"]}
    assert first["id"] in ids and (second["id"] in ids) == (added.status_code == 204)


def test_failed_audit_rolls_back_approval(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, _, topic, _, version = setup_version(author)
    path = f"{VERSIONS}/{version['id']}"
    assert author.put(f"{path}/topics/{topic['id']}").status_code == 204

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path + "/approve")
    with SessionLocal() as db:
        stored = db.get(SyllabusVersion, uuid.UUID(version["id"]))
        assert stored.status == "DRAFT" and stored.reviewed_by is None and stored.reviewed_at is None
