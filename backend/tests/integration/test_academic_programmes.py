from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import AcademicProgramme
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff

PROGRAMMES = "/admin/academic/programmes"
DATA = {"code": "COMPUTER-SCIENCE", "name": "Computer Science", "source_reference": "test register"}


def test_lifecycle_validation_and_audit(client):
    staff = make_staff(client, ["publisher"])
    response = staff.post(PROGRAMMES, DATA)
    assert response.status_code == 201
    programme = response.json()
    assert programme["status"] == "ACTIVE"
    assert staff.post(PROGRAMMES, DATA).status_code == 409
    assert staff.get(PROGRAMMES).json()["total"] == 1
    assert staff.patch(f"{PROGRAMMES}/{programme['id']}", {"name": "Computing"}).json()["name"] == "Computing"
    assert staff.patch(f"{PROGRAMMES}/{programme['id']}", {"status": "ARCHIVED"}).json()["status"] == "ARCHIVED"
    assert staff.patch(f"{PROGRAMMES}/{programme['id']}", {"status": "ACTIVE"}).json()["status"] == "ACTIVE"
    assert staff.patch(f"{PROGRAMMES}/{programme['id']}", {"code": "OTHER"}).status_code == 422
    assert staff.patch(f"{PROGRAMMES}/{programme['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{PROGRAMMES}/{uuid.uuid4()}", {"name": "Missing"}).status_code == 404
    assert staff.post(PROGRAMMES, {**DATA, "code": "bad code"}).status_code == 422
    assert staff.post(PROGRAMMES, {**DATA, "code": "OTHER", "source_reference": " "}).status_code == 422
    assert staff.post(PROGRAMMES, {**DATA, "code": "OTHER", "status": "ACTIVE"}).status_code == 422
    assert staff.get(PROGRAMMES, params={"page_size": 101}).status_code == 422
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.programme.created", "academic.programme.updated"} <= actions
    with pytest.raises(BadRequest):
        run(service.update_academic_programme(None, uuid.uuid4(), {"code": "OTHER"}, staff.user_id))


def test_permissions_and_mfa(client):
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    assert client.get(API + "/academic/programmes").status_code == 404
    assert client.post(API + PROGRAMMES, json=DATA).status_code == 401
    assert customer.post(PROGRAMMES, DATA).status_code == 403
    assert editor.post(PROGRAMMES, DATA).status_code == 403
    create_user("programme-publisher@example.com", roles=["publisher"])
    token = login(client, "programme-publisher@example.com")["access_token"]
    assert client.get(API + PROGRAMMES, headers={"Authorization": f"Bearer {token}"}).status_code == 403


def test_concurrent_duplicate_and_audit_rollback(client, monkeypatch):
    staff = make_staff(client, ["publisher"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: staff.post(PROGRAMMES, DATA), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        staff.post(PROGRAMMES, {**DATA, "code": "FAIL"})
    with SessionLocal() as db:
        assert db.scalar(select(AcademicProgramme.id).where(AcademicProgramme.code == "FAIL")) is None


def test_list_query_count_is_constant(client):
    staff = make_staff(client, ["publisher"])
    assert staff.post(PROGRAMMES, DATA).status_code == 201

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = staff.get(PROGRAMMES, params={"page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(1, 10):
        assert staff.post(PROGRAMMES, {**DATA, "code": f"PROGRAMME{n}"}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
