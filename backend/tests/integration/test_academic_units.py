from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import AcademicUnit
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff

UNITS = "/admin/academic/units"


def setup_unit(staff):
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    institution = staff.post("/admin/academic/institutions", {"country_id": country["id"], "code": "SCHOOL",
                             "name": "Test school", "source_reference": "test institution register"}).json()
    data = {"institution_id": institution["id"], "code": "FAC-SCI", "name": "Science",
            "unit_type": "Faculty", "source_reference": "test school reference"}
    response = staff.post(UNITS, data)
    assert response.status_code == 201, response.text
    return country, institution, data, response.json()


def test_lifecycle_scope_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, institution, data, unit = setup_unit(staff)
    assert client.get(API + "/academic/units").status_code == 404
    assert staff.get(UNITS, params={"institution_id": institution["id"]}).json()["total"] == 1
    assert staff.get(UNITS, params={"institution_id": str(uuid.uuid4())}).json()["total"] == 0
    assert staff.post(UNITS, data).status_code == 409
    other = staff.post("/admin/academic/institutions", {"country_id": country["id"], "code": "OTHER",
                       "name": "Other school", "source_reference": "test reference"}).json()
    assert staff.post(UNITS, {**data, "institution_id": other["id"]}).status_code == 201
    updated = staff.patch(f"{UNITS}/{unit['id']}", {"unit_type": "School", "name": "School of Science"})
    assert updated.status_code == 200 and updated.json()["unit_type"] == "School"
    assert staff.patch(f"{UNITS}/{unit['id']}", {"status": "ARCHIVED"}).json()["status"] == "ARCHIVED"
    assert staff.patch(f"{UNITS}/{unit['id']}", {"status": "ACTIVE"}).json()["status"] == "ACTIVE"
    assert staff.patch(f"/admin/academic/institutions/{institution['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert staff.post(UNITS, {**data, "code": "NEW"}).status_code == 409
    assert staff.get(UNITS, params={"institution_id": institution["id"]}).json()["total"] == 1
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.unit.created", "academic.unit.updated"} <= actions


def test_validation_and_permissions(client):
    staff = make_staff(client, ["publisher"])
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    _, institution, data, unit = setup_unit(staff)
    assert client.post(API + UNITS, json=data).status_code == 401
    assert customer.post(UNITS, data).status_code == 403
    assert editor.post(UNITS, data).status_code == 403
    create_user("unit-publisher@example.com", roles=["publisher"])
    token = login(client, "unit-publisher@example.com")["access_token"]
    assert client.get(API + UNITS, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert staff.post(UNITS, {**data, "code": "NEW", "unit_type": " "}).status_code == 422
    assert staff.post(UNITS, {**data, "code": "NEW", "source_reference": " "}).status_code == 422
    assert staff.post(UNITS, {**data, "code": "bad code"}).status_code == 422
    assert staff.post(UNITS, {**data, "institution_id": str(uuid.uuid4()), "code": "NEW"}).status_code == 404
    assert staff.post(UNITS, {**data, "code": "NEW", "status": "ACTIVE"}).status_code == 422
    assert staff.patch(f"{UNITS}/{unit['id']}", {"institution_id": institution["id"]}).status_code == 422
    assert staff.patch(f"{UNITS}/{unit['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{UNITS}/{uuid.uuid4()}", {"name": "Missing"}).status_code == 404
    assert staff.get(UNITS, params={"page_size": 101}).status_code == 422
    with pytest.raises(BadRequest):
        run(service.update_academic_unit(None, uuid.uuid4(), {"institution_id": uuid.uuid4()}, staff.user_id))


def test_concurrent_duplicate_creation(client):
    staff = make_staff(client, ["publisher"])
    _, _, data, _ = setup_unit(staff)
    data = {**data, "code": "RACE"}
    with ThreadPoolExecutor(max_workers=2) as pool:
        first = pool.submit(staff.post, UNITS, data)
        second = pool.submit(staff.post, UNITS, data)
        assert sorted([first.result().status_code, second.result().status_code]) == [201, 409]


def test_creation_and_parent_archive_are_serialized(client):
    staff = make_staff(client, ["publisher"])
    _, institution, data, _ = setup_unit(staff)
    with ThreadPoolExecutor(max_workers=2) as pool:
        create = pool.submit(staff.post, UNITS, {**data, "code": "RACE"})
        archive = pool.submit(staff.patch, f"/admin/academic/institutions/{institution['id']}", {"status": "ARCHIVED"})
        created, archived = create.result(), archive.result()
    assert archived.status_code == 200 and created.status_code in (201, 409)
    assert staff.post(UNITS, {**data, "code": "AFTER"}).status_code == 409


def test_audit_failure_rolls_back_unit(client, monkeypatch):
    staff = make_staff(client, ["publisher"])
    _, institution, data, _ = setup_unit(staff)

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        staff.post(UNITS, {**data, "code": "FAIL"})
    with SessionLocal() as db:
        assert db.scalar(select(AcademicUnit.id).where(AcademicUnit.institution_id == uuid.UUID(institution["id"]),
                                                        AcademicUnit.code == "FAIL")) is None


def test_list_query_count_does_not_grow_with_results(client):
    staff = make_staff(client, ["publisher"])
    _, institution, data, _ = setup_unit(staff)

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = staff.get(UNITS, params={"institution_id": institution["id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(1, 10):
        assert staff.post(UNITS, {**data, "code": f"UNIT{n}"}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
