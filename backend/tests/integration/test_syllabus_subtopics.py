from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.core.database import engine
from app.modules.academic import repository
from app.modules.academic.models import SyllabusSubtopic
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_syllabus import VERSIONS, setup_version


def setup_mapping(author):
    _, subject, topic, _, version = setup_version(author)
    subtopic = author.post("/admin/academic/subtopics", {"topic_id": topic["id"], "code": "S1", "name": "Subtopic"})
    assert subtopic.status_code == 201
    path = f"{VERSIONS}/{version['id']}"
    topic_path = f"{path}/topics/{topic['id']}"
    child_path = f"{topic_path}/subtopics/{subtopic.json()['id']}"
    return subject, topic, subtopic.json(), version, path, topic_path, child_path


def test_mapping_lifecycle_integrity_and_audit(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    subject, topic, subtopic, version, path, topic_path, child_path = setup_mapping(author)
    assert author.put(child_path).status_code == 404
    assert author.put(topic_path).status_code == 204
    assert reviewer.put(child_path).status_code == 403
    assert author.put(child_path).status_code == 204
    assert author.put(child_path).status_code == 204
    page = author.get(path + "/subtopics", params={"topic_id": topic["id"]}).json()
    assert page["total"] == 1 and page["items"][0]["subtopic_id"] == subtopic["id"]
    assert author.delete(topic_path).status_code == 409
    assert author.delete(child_path).status_code == 204
    assert author.delete(child_path).status_code == 204
    assert author.put(child_path).status_code == 204
    other = author.post("/admin/academic/topics", {"subject_id": subject["id"], "code": "T2", "name": "Other"}).json()
    other_subtopic = author.post("/admin/academic/subtopics", {"topic_id": other["id"], "code": "S2", "name": "Other"}).json()
    assert author.put(f"{topic_path}/subtopics/{other_subtopic['id']}").status_code == 404
    with SessionLocal() as db:
        db.add(SyllabusSubtopic(syllabus_id=uuid.UUID(version["id"]), topic_id=uuid.UUID(topic["id"]),
                               subtopic_id=uuid.UUID(other_subtopic["id"])))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    assert author.post(path + "/approve").status_code == 403
    assert reviewer.post(path + "/approve").status_code == 200
    assert author.delete(child_path).status_code == 409
    assert author.put(child_path).status_code == 409
    assert reviewer.post(path + "/archive").status_code == 200
    assert author.delete(child_path).status_code == 409
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == version["id"])))
    assert {"academic.syllabus.subtopic_added", "academic.syllabus.subtopic_removed"} <= actions


def test_permissions_archived_and_missing(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    customer = make_customer(client)
    _, _, subtopic, version, path, topic_path, child_path = setup_mapping(author)
    assert client.get(API + path + "/subtopics").status_code == 401
    assert customer.get(path + "/subtopics").status_code == 403
    assert make_staff(client, ["editor"]).put(child_path).status_code == 403
    create_user("syllabus-child-publisher@example.com", roles=["publisher"])
    token = login(client, "syllabus-child-publisher@example.com")["access_token"]
    assert client.get(API + path + "/subtopics", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert author.get(f"{VERSIONS}/{uuid.uuid4()}/subtopics").status_code == 404
    assert author.get(path + "/subtopics", params={"page_size": 101}).status_code == 422
    assert author.put(topic_path).status_code == 204
    assert author.patch(f"/admin/academic/subtopics/{subtopic['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert author.put(child_path).status_code == 409
    assert author.patch(f"/admin/academic/subtopics/{subtopic['id']}", {"status": "ACTIVE"}).status_code == 200
    assert author.put(child_path).status_code == 204
    assert author.patch(f"/admin/academic/subtopics/{subtopic['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(path + "/approve").status_code == 409
    assert author.delete(child_path).status_code == 204
    assert reviewer.post(path + "/approve").status_code == 200


@pytest.mark.parametrize("archived_kind", ["topic", "subtopic"])
def test_approval_serializes_with_archive(client, archived_kind):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, topic, subtopic, _, path, topic_path, child_path = setup_mapping(author)
    assert author.put(topic_path).status_code == 204
    assert author.put(child_path).status_code == 204
    target = f"/admin/academic/{'topics' if archived_kind == 'topic' else 'subtopics'}/{topic['id'] if archived_kind == 'topic' else subtopic['id']}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(reviewer.post, path + "/approve")
        archive = pool.submit(author.patch, target, {"status": "ARCHIVED"})
        approved, archived = approval.result(), archive.result()
    assert archived.status_code == 200 and approved.status_code in (200, 409)
    if approved.status_code == 409:
        assert reviewer.post(path + "/approve").status_code == 409


def test_approval_serializes_with_mapping_change(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, _, _, _, path, topic_path, child_path = setup_mapping(author)
    assert author.put(topic_path).status_code == 204
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(reviewer.post, path + "/approve")
        add = pool.submit(author.put, child_path)
        approved, added = approval.result(), add.result()
    assert approved.status_code == 200 and added.status_code in (204, 409)
    assert author.get(path + "/subtopics").json()["total"] == (1 if added.status_code == 204 else 0)


def test_audit_rollback_and_constant_list_queries(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    _, topic, _, version, path, topic_path, child_path = setup_mapping(author)
    assert author.put(topic_path).status_code == 204
    assert author.put(child_path).status_code == 204

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(path + "/subtopics", params={"topic_id": topic["id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(2, 11):
        sub = author.post("/admin/academic/subtopics", {"topic_id": topic["id"], "code": f"S{n}", "name": f"Subtopic {n}"})
        assert sub.status_code == 201
        assert author.put(f"{topic_path}/subtopics/{sub.json()['id']}").status_code == 204
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
    extra = author.post("/admin/academic/subtopics", {"topic_id": topic["id"], "code": "FAIL", "name": "Failure"}).json()

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        author.put(f"{topic_path}/subtopics/{extra['id']}")
    with SessionLocal() as db:
        assert db.get(SyllabusSubtopic, (uuid.UUID(version["id"]), uuid.UUID(extra["id"]))) is None
