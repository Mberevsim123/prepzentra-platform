from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import AdmissionRequirement
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_programme_offerings import OFFERINGS, setup_offering

REQUIREMENTS = "/admin/academic/admission-requirements"


def setup_requirement(staff):
    _, _, _, _, offering_data = setup_offering(staff)
    offering = staff.post(OFFERINGS, offering_data)
    assert offering.status_code == 201, offering.text
    return {"offering_id": offering.json()["id"], "cycle": "2026-2027", "entry_route": "UTME",
            "version": "1", "summary": "Original test summary", "source_reference": "test prospectus",
            "rights_reference": "test evidence"}


def test_lifecycle_scoping_validation_and_audit(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_requirement(author)
    created = author.post(REQUIREMENTS, data)
    assert created.status_code == 201, created.text
    requirement = created.json()
    rid = requirement["id"]
    assert requirement["status"] == "DRAFT" and requirement["reviewed_by"] is None
    assert author.post(REQUIREMENTS, data).status_code == 409
    assert author.post(REQUIREMENTS, {**data, "cycle": "2027-2028"}).status_code == 201
    assert author.post(REQUIREMENTS, {**data, "entry_route": "DIRECT"}).status_code == 201
    assert author.get(REQUIREMENTS, params={"offering_id": data["offering_id"]}).json()["total"] == 3
    assert author.post(f"{REQUIREMENTS}/{rid}/approve").status_code == 403
    assert author.post(f"{REQUIREMENTS}/{rid}/archive").status_code == 409
    approved = reviewer.post(f"{REQUIREMENTS}/{rid}/approve")
    assert approved.status_code == 200 and approved.json()["reviewed_by"] == str(reviewer.user_id)
    assert reviewer.post(f"{REQUIREMENTS}/{rid}/approve").status_code == 409
    assert author.patch(f"{REQUIREMENTS}/{rid}", {"summary": "Changed"}).status_code == 404
    assert reviewer.post(f"{REQUIREMENTS}/{rid}/archive").json()["status"] == "ARCHIVED"
    assert reviewer.post(f"{REQUIREMENTS}/{rid}/approve").status_code == 409
    assert author.post(REQUIREMENTS, {**data, "version": "2", "summary": " "}).status_code == 422
    assert author.post(REQUIREMENTS, {**data, "version": "2", "rights_reference": " "}).status_code == 422
    assert author.post(REQUIREMENTS, {**data, "version": "2", "status": "APPROVED"}).status_code == 422
    assert author.post(REQUIREMENTS, {**data, "offering_id": str(uuid.uuid4())}).status_code == 404
    assert reviewer.post(f"{REQUIREMENTS}/{uuid.uuid4()}/approve").status_code == 404
    assert author.get(REQUIREMENTS, params={"page_size": 101}).status_code == 422
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == rid)))
    assert {"academic.admission_requirement.created", "academic.admission_requirement.approved",
            "academic.admission_requirement.archived"} <= actions
    with pytest.raises(BadRequest):
        run(service.create_admission_requirement(None, {**data, "created_by": author.user_id}, author.user_id))


def test_permissions_and_mfa(client):
    author = make_staff(client, ["publisher"])
    data = setup_requirement(author)
    assert client.get(API + "/academic/admission-requirements").status_code == 404
    assert client.post(API + REQUIREMENTS, json=data).status_code == 401
    assert make_customer(client).post(REQUIREMENTS, data).status_code == 403
    assert make_staff(client, ["editor"]).post(REQUIREMENTS, data).status_code == 403
    create_user("admission-publisher@example.com", roles=["publisher"])
    token = login(client, "admission-publisher@example.com")["access_token"]
    assert client.get(API + REQUIREMENTS, headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_concurrency_and_offering_archive(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_requirement(author)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: author.post(REQUIREMENTS, data), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]
    rid = next(response.json()["id"] for response in responses if response.status_code == 201)
    with ThreadPoolExecutor(max_workers=2) as pool:
        approval = pool.submit(reviewer.post, f"{REQUIREMENTS}/{rid}/approve")
        archive = pool.submit(author.patch, f"{OFFERINGS}/{data['offering_id']}", {"status": "ARCHIVED"})
        approved, archived = approval.result(), archive.result()
    assert archived.status_code == 200 and approved.status_code in (200, 409)
    assert author.post(REQUIREMENTS, {**data, "version": "2"}).status_code == 409
    if approved.status_code == 409:
        assert reviewer.post(f"{REQUIREMENTS}/{rid}/approve").status_code == 409


def test_audit_rollback_and_query_count(client, monkeypatch):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["publisher"])
    data = setup_requirement(author)
    created = author.post(REQUIREMENTS, data)
    assert created.status_code == 201
    rid = created.json()["id"]

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = author.get(REQUIREMENTS, params={"offering_id": data["offering_id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(2, 11):
        assert author.post(REQUIREMENTS, {**data, "version": str(n)}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        author.post(REQUIREMENTS, {**data, "version": "FAIL"})
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{REQUIREMENTS}/{rid}/approve")
    with SessionLocal() as db:
        assert db.scalar(select(AdmissionRequirement.id).where(AdmissionRequirement.version == "FAIL")) is None
        assert db.get(AdmissionRequirement, uuid.UUID(rid)).status == "DRAFT"
