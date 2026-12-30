from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import delete, event, select, update
from sqlalchemy.exc import DBAPIError

from app.core.database import engine
from app.core.time import utcnow
from app.modules.academic import repository
from app.modules.academic.models import CombinationSnapshot, CombinationSnapshotMember, SubjectCombination
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_subject_combinations import COMBINATIONS, setup_combination


def test_snapshot_preserves_roles_names_and_guards_rows(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    created = author.post(COMBINATIONS, data)
    assert created.status_code == 201
    cid = created.json()["id"]
    path = f"{COMBINATIONS}/{cid}"
    assert author.get(path + "/snapshot").status_code == 404
    assert reviewer.post(path + "/approve").status_code == 200
    header = author.get(path + "/snapshot")
    assert header.status_code == 200 and header.json()["optional_count"] == 1
    original_members = author.get(path + "/snapshot/members").json()
    assert original_members["total"] == 4
    assert {row["subject_id"] for row in original_members["items"] if row["role"] == "REQUIRED"} == set(data["required_subject_ids"])
    assert {row["subject_id"] for row in original_members["items"] if row["role"] == "OPTIONAL"} == set(data["optional_subject_ids"])
    subject_id = data["required_subject_ids"][0]
    assert author.patch(f"/admin/academic/subjects/{subject_id}", {"name": "Renamed", "status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(path + "/archive").status_code == 200
    assert author.get(path + "/snapshot/members").json() == original_members
    combination_id = uuid.UUID(cid)
    for statement in (
        update(CombinationSnapshot).where(CombinationSnapshot.combination_id == combination_id).values(optional_count=0),
        delete(CombinationSnapshot).where(CombinationSnapshot.combination_id == combination_id),
        update(CombinationSnapshotMember).where(CombinationSnapshotMember.combination_id == combination_id).values(name="Tampered"),
        delete(CombinationSnapshotMember).where(CombinationSnapshotMember.combination_id == combination_id),
    ):
        with SessionLocal() as db:
            with pytest.raises(DBAPIError, match="immutable"):
                db.execute(statement)
            db.rollback()
    with SessionLocal() as db:
        db.add(CombinationSnapshotMember(combination_id=combination_id, subject_id=uuid.uuid4(), role="REQUIRED", code="X", name="Extra"))
        with pytest.raises(DBAPIError, match="only be created for a draft"):
            db.flush()
        db.rollback()


def test_access_and_legacy_snapshot_absence(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    created = author.post(COMBINATIONS, data)
    assert created.status_code == 201
    cid = created.json()["id"]
    path = f"{COMBINATIONS}/{cid}"
    assert client.get(API + path + "/snapshot").status_code == 401
    assert make_customer(client).get(path + "/snapshot").status_code == 403
    assert make_staff(client, ["editor"]).get(path + "/snapshot").status_code == 403
    create_user("combo-snapshot-publisher@example.com", roles=["publisher"])
    token = login(client, "combo-snapshot-publisher@example.com")["access_token"]
    assert client.get(API + path + "/snapshot", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.get(API + f"/academic/subject-combinations/{cid}/snapshot").status_code == 404
    with SessionLocal() as db:
        legacy = db.get(SubjectCombination, uuid.UUID(cid))
        legacy.status = "APPROVED"
        legacy.reviewed_by = reviewer.user_id
        legacy.reviewed_at = utcnow()
        db.commit()
    assert author.get(path + "/snapshot").status_code == 404
    assert author.get(path + "/snapshot/members").status_code == 404
    assert author.get(f"{COMBINATIONS}/{uuid.uuid4()}/snapshot").status_code == 404


def test_fixed_only_and_audit_failure_rollback(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    created = author.post(COMBINATIONS, {**data, "optional_subject_ids": [], "optional_count": 0})
    assert created.status_code == 201
    cid = created.json()["id"]
    path = f"{COMBINATIONS}/{cid}"

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    original = repository.audit.record
    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path + "/approve")
    with SessionLocal() as db:
        assert db.get(SubjectCombination, uuid.UUID(cid)).status == "DRAFT"
        assert db.get(CombinationSnapshot, uuid.UUID(cid)) is None
        assert db.scalar(select(CombinationSnapshotMember.subject_id).where(CombinationSnapshotMember.combination_id == uuid.UUID(cid))) is None
    monkeypatch.setattr(repository.audit, "record", original)
    assert reviewer.post(path + "/approve").status_code == 200
    assert author.get(path + "/snapshot").json()["optional_count"] == 0
    members = author.get(path + "/snapshot/members").json()
    assert members["total"] == 2 and {row["role"] for row in members["items"]} == {"REQUIRED"}


def test_concurrent_rename_and_approval(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    cid = author.post(COMBINATIONS, data).json()["id"]
    subject_id = data["required_subject_ids"][0]
    path = f"{COMBINATIONS}/{cid}"
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(reviewer.post, path + "/approve")
        rename = pool.submit(author.patch, f"/admin/academic/subjects/{subject_id}", {"name": "Renamed"})
        approved, renamed = approval.result(), rename.result()
    assert approved.status_code == 200 and renamed.status_code == 200
    item = next(row for row in author.get(path + "/snapshot/members").json()["items"] if row["subject_id"] == subject_id)
    assert item["name"] in {"English", "Renamed"}


def test_batch_capture_and_bounded_listing(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    for n in range(5, 11):
        subject = author.post("/admin/academic/subjects", {"code": f"TEST-{n}", "name": f"Test {n}"})
        assert subject.status_code == 201
        data["required_subject_ids"].append(subject.json()["id"])
    created = author.post(COMBINATIONS, data)
    assert created.status_code == 201
    path = f"{COMBINATIONS}/{created.json()['id']}"
    writes = []

    def record_writes(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("INSERT INTO ACADEMIC_COMBINATION_SNAPSHOT_MEMBERS"):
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
            response = author.get(path + "/snapshot/members", params={"page_size": page_size})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200 and response.json()["total"] == 10
        return len(statements), len(response.json()["items"])

    first_count, first_size = measure(1)
    last_count, last_size = measure(10)
    assert (first_size, last_size) == (1, 10) and first_count == last_count
    assert author.get(path + "/snapshot/members", params={"page_size": 101}).status_code == 422
