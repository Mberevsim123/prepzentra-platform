from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import SubjectCombination, SubjectCombinationMember
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_admission_requirements import REQUIREMENTS, setup_requirement

COMBINATIONS = "/admin/academic/subject-combinations"


def setup_combination(author, reviewer):
    requirement = author.post(REQUIREMENTS, setup_requirement(author))
    assert requirement.status_code == 201, requirement.text
    rid = requirement.json()["id"]
    assert reviewer.post(f"{REQUIREMENTS}/{rid}/approve").status_code == 200
    subject_ids = []
    for code in ("ENGLISH", "MATHS", "BIOLOGY", "CHEMISTRY"):
        response = author.post("/admin/academic/subjects", {"code": code, "name": code.title()})
        assert response.status_code == 201, response.text
        subject_ids.append(response.json()["id"])
    return {"requirement_id": rid, "code": "OPTION-A", "required_subject_ids": subject_ids[:2],
            "optional_subject_ids": subject_ids[2:], "optional_count": 1}


def test_lifecycle_and_validation(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    created = author.post(COMBINATIONS, data)
    assert created.status_code == 201, created.text
    result = created.json()
    cid = result["id"]
    assert set(result["required_subject_ids"]) == set(data["required_subject_ids"])
    assert set(result["optional_subject_ids"]) == set(data["optional_subject_ids"])
    assert result["status"] == "DRAFT"
    assert result["created_by"] == str(author.user_id)
    assert author.post(COMBINATIONS, data).status_code == 409
    assert author.post(COMBINATIONS, {**data, "code": "FIXED", "optional_subject_ids": [], "optional_count": 0}).status_code == 201
    assert author.get(COMBINATIONS, params={"requirement_id": data["requirement_id"]}).json()["total"] == 2
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "optional_count": 0}).status_code == 422
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "optional_count": 3}).status_code == 422
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "optional_count": "1"}).status_code == 422
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "optional_subject_ids": data["required_subject_ids"]}).status_code == 422
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "required_subject_ids": [], "optional_subject_ids": [], "optional_count": 0}).status_code == 422
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "required_subject_ids": [str(uuid.uuid4())]}).status_code == 404
    assert author.post(COMBINATIONS, {**data, "code": "BAD", "status": "APPROVED"}).status_code == 422
    assert author.get(COMBINATIONS, params={"page_size": 101}).status_code == 422
    assert author.post(f"{COMBINATIONS}/{cid}/approve").status_code == 403
    assert author.post(f"{COMBINATIONS}/{cid}/archive").status_code == 409
    approved = reviewer.post(f"{COMBINATIONS}/{cid}/approve").json()
    assert approved["status"] == "APPROVED"
    assert approved["reviewed_by"] == str(reviewer.user_id)
    assert author.patch(f"{COMBINATIONS}/{cid}", {"optional_count": 2}).status_code == 404
    assert reviewer.post(f"{COMBINATIONS}/{cid}/archive").json()["status"] == "ARCHIVED"
    assert reviewer.post(f"{COMBINATIONS}/{cid}/approve").status_code == 409
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == cid)))
        assert {"academic.subject_combination.created", "academic.subject_combination.approved",
                "academic.subject_combination.archived"} <= actions
        actors = {action: actor_id for action, actor_id in db.execute(
            select(AuditEvent.action, AuditEvent.actor_id).where(AuditEvent.resource_id == cid)
        )}
        assert actors["academic.subject_combination.created"] == author.user_id
        assert actors["academic.subject_combination.approved"] == reviewer.user_id
        assert actors["academic.subject_combination.archived"] == reviewer.user_id
        db.add(SubjectCombinationMember(combination_id=uuid.UUID(cid), subject_id=uuid.UUID(data["required_subject_ids"][0]), role="OPTIONAL"))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    invalid = {**data, "required_subject_ids": [uuid.UUID(data["required_subject_ids"][0])],
               "optional_subject_ids": [uuid.UUID(data["required_subject_ids"][0])]}
    with pytest.raises(BadRequest):
        run(service.create_subject_combination(None, invalid, author.user_id))


def test_permissions_and_archived_dependencies(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    assert client.get(API + "/academic/subject-combinations").status_code == 404
    assert client.post(API + COMBINATIONS, json=data).status_code == 401
    assert make_customer(client).post(COMBINATIONS, data).status_code == 403
    assert make_staff(client, ["editor"]).post(COMBINATIONS, data).status_code == 403
    create_user("combination-publisher@example.com", roles=["publisher"])
    token = login(client, "combination-publisher@example.com")["access_token"]
    assert client.get(API + COMBINATIONS, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    created = author.post(COMBINATIONS, data).json()
    subject = data["required_subject_ids"][0]
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ARCHIVED"}).status_code == 200
    assert author.post(COMBINATIONS, {**data, "code": "OTHER"}).status_code == 409
    assert reviewer.post(f"{COMBINATIONS}/{created['id']}/approve").status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ACTIVE"}).status_code == 200
    assert reviewer.post(f"{REQUIREMENTS}/{data['requirement_id']}/archive").status_code == 200
    assert reviewer.post(f"{COMBINATIONS}/{created['id']}/approve").status_code == 409
    assert author.post(COMBINATIONS, {**data, "code": "OTHER"}).status_code == 409


def test_concurrency_and_audit_rollback(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: author.post(COMBINATIONS, data), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    cid = next(response.json()["id"] for response in responses if response.status_code == 201)

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        author.post(COMBINATIONS, {**data, "code": "FAIL"})
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{COMBINATIONS}/{cid}/approve")
    with SessionLocal() as db:
        assert db.scalar(select(SubjectCombination.id).where(SubjectCombination.code == "FAIL")) is None
        assert db.get(SubjectCombination, uuid.UUID(cid)).status == "DRAFT"


@pytest.mark.parametrize("parent", ["requirement", "subject"])
def test_creation_and_parent_archive_serialize(client, parent):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    with ThreadPoolExecutor(max_workers=2) as pool:
        create = pool.submit(author.post, COMBINATIONS, data)
        if parent == "requirement":
            archive = pool.submit(reviewer.post, f"{REQUIREMENTS}/{data['requirement_id']}/archive")
        else:
            archive = pool.submit(author.patch, f"/admin/academic/subjects/{data['required_subject_ids'][0]}",
                                  {"status": "ARCHIVED"})
        created, archived = create.result(), archive.result()
    assert archived.status_code == 200 and created.status_code in (201, 409)
    assert author.post(COMBINATIONS, {**data, "code": "AFTER"}).status_code == 409


@pytest.mark.parametrize("parent", ["requirement", "subject"])
def test_approval_and_parent_archive_serialize(client, parent):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    created = author.post(COMBINATIONS, data)
    assert created.status_code == 201
    with ThreadPoolExecutor(max_workers=2) as pool:
        approve = pool.submit(reviewer.post, f"{COMBINATIONS}/{created.json()['id']}/approve")
        if parent == "requirement":
            archive = pool.submit(reviewer.post, f"{REQUIREMENTS}/{data['requirement_id']}/archive")
        else:
            archive = pool.submit(author.patch, f"/admin/academic/subjects/{data['required_subject_ids'][0]}",
                                  {"status": "ARCHIVED"})
        approved, archived = approve.result(), archive.result()
    assert archived.status_code == 200 and approved.status_code in (200, 409)
    if approved.status_code == 409:
        assert reviewer.post(f"{COMBINATIONS}/{created.json()['id']}/approve").status_code == 409


def test_list_query_count_is_constant(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_combination(author, reviewer)
    assert author.post(COMBINATIONS, data).status_code == 201

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(COMBINATIONS, params={"requirement_id": data["requirement_id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200 and all(item["required_subject_ids"] for item in response.json()["items"])
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(1, 10):
        assert author.post(COMBINATIONS, {**data, "code": f"OPTION-{n}"}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
