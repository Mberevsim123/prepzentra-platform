from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import CombinationExamination
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_subjects import EXAMS, put_link
from tests.integration.test_admission_requirements import REQUIREMENTS
from tests.integration.test_subject_combinations import COMBINATIONS, setup_combination

LINKS = "/admin/academic/combination-examinations"


def setup_link(author, reviewer):
    combo_data = setup_combination(author, reviewer)
    combination = author.post(COMBINATIONS, combo_data)
    assert combination.status_code == 201, combination.text
    cid = combination.json()["id"]
    assert reviewer.post(f"{COMBINATIONS}/{cid}/approve").status_code == 200
    body = author.post("/admin/academic/examination-bodies", {"code": "BODY", "name": "Test body"})
    assert body.status_code == 201
    exam = author.post(EXAMS, {"body_id": body.json()["id"], "code": "EXAM", "name": "Exam"})
    assert exam.status_code == 201
    eid = exam.json()["id"]
    for sid in combo_data["required_subject_ids"] + combo_data["optional_subject_ids"]:
        assert put_link(author, eid, sid, "ACTIVE").status_code == 200
    data = {"combination_id": cid, "examination_id": eid, "version": "1",
            "source_reference": "test source", "rights_reference": "test rights"}
    return combo_data, data


def test_lifecycle_validation_and_audit(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo_data, data = setup_link(author, reviewer)
    draft_combination = author.post(COMBINATIONS, {**combo_data, "code": "UNREVIEWED"})
    assert draft_combination.status_code == 201
    assert author.post(LINKS, {**data, "combination_id": draft_combination.json()["id"]}).status_code == 409
    assert author.post(LINKS, {**data, "combination_id": str(uuid.uuid4())}).status_code == 404
    response = author.post(LINKS, data)
    assert response.status_code == 201, response.text
    lid = response.json()["id"]
    assert response.json()["status"] == "DRAFT"
    assert author.post(LINKS, data).status_code == 409
    assert author.post(LINKS, {**data, "version": "2"}).status_code == 201
    assert author.get(LINKS, params={"combination_id": data["combination_id"], "examination_id": data["examination_id"]}).json()["total"] == 2
    assert author.post(LINKS, {**data, "version": " ", "rights_reference": "test"}).status_code == 422
    assert author.post(LINKS, {**data, "version": "3", "rights_reference": " "}).status_code == 422
    assert author.post(LINKS, {**data, "version": "3", "status": "APPROVED"}).status_code == 422
    assert author.post(LINKS, {**data, "version": "3", "examination_id": str(uuid.uuid4())}).status_code == 404
    assert author.post(f"{LINKS}/{lid}/approve").status_code == 403
    assert author.post(f"{LINKS}/{lid}/archive").status_code == 409
    approved = reviewer.post(f"{LINKS}/{lid}/approve")
    assert approved.status_code == 200 and approved.json()["reviewed_by"] == str(reviewer.user_id)
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409
    assert author.patch(f"{LINKS}/{lid}", {"source_reference": "changed"}).status_code == 404
    assert reviewer.post(f"{LINKS}/{lid}/archive").json()["status"] == "ARCHIVED"
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409
    assert author.get(LINKS, params={"page_size": 101}).status_code == 422
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == lid)))
    assert {"academic.combination_examination.created", "academic.combination_examination.approved",
            "academic.combination_examination.archived"} <= actions
    with pytest.raises(BadRequest):
        run(service.create_combination_examination(None, {**data, "status": "APPROVED"}, author.user_id))
    assert reviewer.post(f"{REQUIREMENTS}/{combo_data['requirement_id']}/archive").status_code == 200
    assert author.post(LINKS, {**data, "version": "4"}).status_code == 409


def test_association_and_parent_checks(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo_data, data = setup_link(author, reviewer)
    subject = combo_data["required_subject_ids"][0]
    assert put_link(author, data["examination_id"], subject, "ARCHIVED").status_code == 200
    assert author.post(LINKS, data).status_code == 409
    assert put_link(author, data["examination_id"], subject, "ACTIVE").status_code == 200
    draft = author.post(LINKS, data)
    assert draft.status_code == 201
    lid = draft.json()["id"]
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ACTIVE"}).status_code == 200
    assert put_link(author, data["examination_id"], subject, "ARCHIVED").status_code == 200
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409
    assert put_link(author, data["examination_id"], subject, "ACTIVE").status_code == 200
    assert author.patch(f"{EXAMS}/{data['examination_id']}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409
    assert author.post(LINKS, {**data, "version": "2"}).status_code == 409
    assert author.patch(f"{EXAMS}/{data['examination_id']}", {"status": "ACTIVE"}).status_code == 200
    other = author.post(EXAMS, {"body_id": author.get(EXAMS).json()["items"][0]["body_id"], "code": "OTHER", "name": "Other"})
    assert other.status_code == 201
    assert author.post(LINKS, {**data, "examination_id": other.json()["id"]}).status_code == 409
    assert reviewer.post(f"{COMBINATIONS}/{data['combination_id']}/archive").status_code == 200
    assert reviewer.post(f"{LINKS}/{lid}/approve").status_code == 409


def test_permissions_and_mfa(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, data = setup_link(author, reviewer)
    assert client.get(API + "/academic/combination-examinations").status_code == 404
    assert client.post(API + LINKS, json=data).status_code == 401
    assert make_customer(client).post(LINKS, data).status_code == 403
    assert make_staff(client, ["editor"]).post(LINKS, data).status_code == 403
    create_user("combination-exam-publisher@example.com", roles=["publisher"])
    token = login(client, "combination-exam-publisher@example.com")["access_token"]
    assert client.get(API + LINKS, headers={"Authorization": f"Bearer {token}"}).status_code == 403


@pytest.mark.parametrize("stage", ["create", "approve"])
def test_association_archive_race(client, stage):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    combo_data, data = setup_link(author, reviewer)
    lid = None
    if stage == "approve":
        draft = author.post(LINKS, data)
        assert draft.status_code == 201
        lid = draft.json()["id"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        action = pool.submit(author.post, LINKS, data) if stage == "create" else pool.submit(reviewer.post, f"{LINKS}/{lid}/approve")
        archive = pool.submit(put_link, author, data["examination_id"], combo_data["required_subject_ids"][0], "ARCHIVED")
        response, archived = action.result(), archive.result()
    assert archived.status_code == 200 and response.status_code in ((201, 409) if stage == "create" else (200, 409))
    assert author.post(LINKS, {**data, "version": "AFTER"}).status_code == 409


def test_concurrent_duplicate_audit_rollback_and_list_queries(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    _, data = setup_link(author, reviewer)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: author.post(LINKS, data), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    lid = next(response.json()["id"] for response in responses if response.status_code == 201)

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(LINKS, params={"combination_id": data["combination_id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(2, 11):
        assert author.post(LINKS, {**data, "version": str(n)}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        author.post(LINKS, {**data, "version": "FAIL"})
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{LINKS}/{lid}/approve")
    with SessionLocal() as db:
        assert db.scalar(select(CombinationExamination.id).where(CombinationExamination.version == "FAIL")) is None
        assert db.get(CombinationExamination, uuid.UUID(lid)).status == "DRAFT"
