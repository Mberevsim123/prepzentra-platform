from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, event, update
from sqlalchemy.exc import DBAPIError

from app.core.database import engine
from app.core.time import utcnow
from app.modules.academic import repository
from app.modules.academic.models import (
    SyllabusSnapshot,
    SyllabusSnapshotSubtopic,
    SyllabusSnapshotTopic,
    SyllabusVersion,
)
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_syllabus_subtopics import setup_mapping


def test_snapshot_preserves_names_and_guards_mutation(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, topic, subtopic, version, path, topic_path, child_path = setup_mapping(author)
    assert author.get(path + "/snapshot").status_code == 404
    assert author.put(topic_path).status_code == 204
    assert author.put(child_path).status_code == 204
    approved = reviewer.post(path + "/approve")
    assert approved.status_code == 200, approved.text
    header = author.get(path + "/snapshot")
    assert header.status_code == 200 and header.json()["schema_version"] == 1
    assert author.patch(f"/admin/academic/topics/{topic['id']}", {"name": "Changed topic", "status": "ARCHIVED"}).status_code == 200
    assert author.patch(f"/admin/academic/subtopics/{subtopic['id']}", {"name": "Changed subtopic", "status": "ARCHIVED"}).status_code == 200
    topic_page = author.get(path + "/snapshot/topics").json()
    sub_page = author.get(path + "/snapshot/subtopics", params={"topic_id": topic["id"]}).json()
    assert topic_page["total"] == 1 and topic_page["items"][0]["name"] == topic["name"]
    assert sub_page["total"] == 1 and sub_page["items"][0]["name"] == subtopic["name"]
    assert reviewer.post(path + "/archive").status_code == 200
    assert author.get(path + "/snapshot/topics").json() == topic_page
    syllabus_id = uuid.UUID(version["id"])
    for statement in (
        update(SyllabusSnapshot).where(SyllabusSnapshot.syllabus_id == syllabus_id).values(schema_version=2),
        delete(SyllabusSnapshot).where(SyllabusSnapshot.syllabus_id == syllabus_id),
        update(SyllabusSnapshotTopic).where(SyllabusSnapshotTopic.syllabus_id == syllabus_id).values(name="Tampered"),
        delete(SyllabusSnapshotTopic).where(SyllabusSnapshotTopic.syllabus_id == syllabus_id),
        update(SyllabusSnapshotSubtopic).where(SyllabusSnapshotSubtopic.syllabus_id == syllabus_id).values(name="Tampered"),
        delete(SyllabusSnapshotSubtopic).where(SyllabusSnapshotSubtopic.syllabus_id == syllabus_id),
    ):
        with SessionLocal() as db:
            with pytest.raises(DBAPIError, match="immutable"):
                db.execute(statement)
            db.rollback()
    with SessionLocal() as db:
        db.add(SyllabusSnapshotTopic(syllabus_id=syllabus_id, topic_id=uuid.uuid4(), code="EXTRA", name="Extra"))
        with pytest.raises(DBAPIError, match="only be created for a draft"):
            db.flush()
        db.rollback()


def test_permissions_legacy_and_topic_only(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    customer = make_customer(client)
    _, _, _, version, path, topic_path, _ = setup_mapping(author)
    assert client.get(API + path + "/snapshot").status_code == 401
    assert customer.get(path + "/snapshot").status_code == 403
    assert make_staff(client, ["editor"]).get(path + "/snapshot").status_code == 403
    create_user("snapshot-publisher@example.com", roles=["publisher"])
    token = login(client, "snapshot-publisher@example.com")["access_token"]
    assert client.get(API + path + "/snapshot", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert author.get(path + "/snapshot/topics").status_code == 404
    assert author.put(topic_path).status_code == 204
    # Simulate a version approved before the snapshot migration, without inventing historical labels.
    with SessionLocal() as db:
        legacy = db.get(SyllabusVersion, uuid.UUID(version["id"]))
        legacy.status = "APPROVED"
        legacy.reviewed_by = reviewer.user_id
        legacy.reviewed_at = utcnow()
        db.commit()
    assert author.get(path + "/snapshot").status_code == 404
    assert author.get(path + "/snapshot/topics").status_code == 404
    assert author.get(path + "/snapshot/subtopics").status_code == 404


def test_topic_only_snapshot_and_audit_failure_rollback(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, _, _, version, path, topic_path, _ = setup_mapping(author)
    assert author.put(topic_path).status_code == 204

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    original = repository.audit.record
    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path + "/approve")
    with SessionLocal() as db:
        assert db.get(SyllabusVersion, uuid.UUID(version["id"])).status == "DRAFT"
        assert db.get(SyllabusSnapshot, uuid.UUID(version["id"])) is None
    monkeypatch.setattr(repository.audit, "record", original)
    approved = reviewer.post(path + "/approve")
    assert approved.status_code == 200, approved.text
    assert author.get(path + "/snapshot/topics").json()["total"] == 1
    assert author.get(path + "/snapshot/subtopics").json()["total"] == 0


def test_concurrent_rename_and_approval(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, topic, _, _, path, topic_path, _ = setup_mapping(author)
    assert author.put(topic_path).status_code == 204
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(reviewer.post, path + "/approve")
        rename = pool.submit(author.patch, f"/admin/academic/topics/{topic['id']}", {"name": "Renamed"})
        approved, renamed = approval.result(), rename.result()
    assert approved.status_code == 200 and renamed.status_code == 200
    captured = author.get(path + "/snapshot/topics").json()["items"][0]["name"]
    assert captured in {topic["name"], "Renamed"}


def test_snapshot_listing_is_bounded_and_query_count_constant(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    subject, topic, _, _, path, topic_path, _ = setup_mapping(author)
    assert author.put(topic_path).status_code == 204
    for n in range(2, 11):
        response = author.post("/admin/academic/topics", {"subject_id": subject["id"], "code": f"T{n}", "name": f"Topic {n}"})
        assert response.status_code == 201
        assert author.put(f"{path}/topics/{response.json()['id']}").status_code == 204
    writes = []

    def record_writes(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("INSERT INTO ACADEMIC_SYLLABUS_SNAPSHOT_TOPICS"):
            writes.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record_writes)
    try:
        assert reviewer.post(path + "/approve").status_code == 200
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record_writes)
    assert len(writes) == 1

    def measure(page_size):
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(path + "/snapshot/topics", params={"page_size": page_size})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200 and response.json()["total"] == 10
        return len(statements), len(response.json()["items"])

    first_count, first_size = measure(1)
    last_count, last_size = measure(10)
    assert (first_size, last_size) == (1, 10) and first_count == last_count
    assert author.get(path + "/snapshot/topics", params={"page_size": 101}).status_code == 422
