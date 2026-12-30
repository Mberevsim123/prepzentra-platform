from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import ProgrammeOffering
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff

OFFERINGS = "/admin/academic/programme-offerings"


def setup_offering(staff):
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    institution = staff.post("/admin/academic/institutions", {"country_id": country["id"], "code": "INST",
                             "name": "Institution", "source_reference": "register"}).json()
    unit = staff.post("/admin/academic/units", {"institution_id": institution["id"], "code": "SCIENCE",
                      "name": "Science", "unit_type": "Faculty", "source_reference": "register"}).json()
    programme = staff.post("/admin/academic/programmes", {"code": "COMPUTING", "name": "Computing",
                           "source_reference": "register"}).json()
    data = {"institution_id": institution["id"], "programme_id": programme["id"], "unit_id": unit["id"],
            "code": "COMPUTING", "name": "Computing", "source_reference": "institution prospectus"}
    return country, institution, unit, programme, data


def test_lifecycle_integrity_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, institution, unit, programme, data = setup_offering(staff)
    created = staff.post(OFFERINGS, data)
    assert created.status_code == 201, created.text
    offering = created.json()
    assert staff.post(OFFERINGS, data).status_code == 409
    assert staff.post(OFFERINGS, {**data, "code": "ALT", "unit_id": None}).status_code == 201
    assert staff.get(OFFERINGS, params={"institution_id": institution["id"], "programme_id": programme["id"]}).json()["total"] == 2
    assert staff.get(OFFERINGS, params={"programme_id": str(uuid.uuid4())}).json()["total"] == 0
    assert staff.patch(f"{OFFERINGS}/{offering['id']}", {"name": "Applied Computing"}).json()["name"] == "Applied Computing"
    assert staff.patch(f"{OFFERINGS}/{offering['id']}", {"status": "ARCHIVED"}).json()["status"] == "ARCHIVED"
    assert staff.patch(f"{OFFERINGS}/{offering['id']}", {"status": "ACTIVE"}).json()["status"] == "ACTIVE"
    assert staff.patch(f"{OFFERINGS}/{offering['id']}", {"unit_id": None}).status_code == 422
    assert staff.post(OFFERINGS, {**data, "code": "bad code"}).status_code == 422
    assert staff.post(OFFERINGS, {**data, "code": "NEW", "source_reference": " "}).status_code == 422
    assert staff.post(OFFERINGS, {**data, "code": "NEW", "status": "ACTIVE"}).status_code == 422
    assert staff.post(OFFERINGS, {**data, "code": "NEW", "programme_id": str(uuid.uuid4())}).status_code == 404
    assert staff.patch(f"{OFFERINGS}/{uuid.uuid4()}", {"name": "Missing"}).status_code == 404
    assert staff.get(OFFERINGS, params={"page_size": 101}).status_code == 422
    other = staff.post("/admin/academic/institutions", {"country_id": country["id"], "code": "OTHER",
                       "name": "Other", "source_reference": "register"}).json()
    assert staff.post(OFFERINGS, {**data, "institution_id": other["id"], "code": "OTHER"}).status_code == 404
    assert staff.post(OFFERINGS, {**data, "institution_id": other["id"], "unit_id": None}).status_code == 201
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
        assert {"academic.offering.created", "academic.offering.updated"} <= actions
        db.add(ProgrammeOffering(institution_id=uuid.UUID(other["id"]), programme_id=uuid.UUID(programme["id"]),
                                unit_id=uuid.UUID(unit["id"]), code="INVALID", name="Invalid", source_reference="test"))
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    with pytest.raises(BadRequest):
        run(service.update_programme_offering(None, uuid.uuid4(), {"unit_id": None}, staff.user_id))


def test_permissions_and_mfa(client):
    staff = make_staff(client, ["publisher"])
    _, _, _, _, data = setup_offering(staff)
    assert client.get(API + "/academic/programme-offerings").status_code == 404
    assert client.post(API + OFFERINGS, json=data).status_code == 401
    assert make_customer(client).post(OFFERINGS, data).status_code == 403
    assert make_staff(client, ["editor"]).post(OFFERINGS, data).status_code == 403
    create_user("offering-publisher@example.com", roles=["publisher"])
    token = login(client, "offering-publisher@example.com")["access_token"]
    assert client.get(API + OFFERINGS, headers={"Authorization": f"Bearer {token}"}).status_code == 403


@pytest.mark.parametrize("parent", ["institutions", "programmes", "units"])
def test_parent_archive_and_creation_are_serialized(client, parent):
    staff = make_staff(client, ["publisher"])
    _, institution, unit, programme, data = setup_offering(staff)
    parent_id = {"institutions": institution["id"], "programmes": programme["id"], "units": unit["id"]}[parent]
    with ThreadPoolExecutor(max_workers=2) as pool:
        create = pool.submit(staff.post, OFFERINGS, data)
        archive = pool.submit(staff.patch, f"/admin/academic/{parent}/{parent_id}", {"status": "ARCHIVED"})
        created, archived = create.result(), archive.result()
    assert archived.status_code == 200 and created.status_code in (201, 409)
    assert staff.post(OFFERINGS, {**data, "code": "AFTER"}).status_code == 409


def test_concurrent_duplicate_and_audit_rollback(client, monkeypatch):
    staff = make_staff(client, ["publisher"])
    _, _, _, _, data = setup_offering(staff)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda _: staff.post(OFFERINGS, data), range(2)))
    assert sorted(response.status_code for response in responses) == [201, 409]

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        staff.post(OFFERINGS, {**data, "code": "FAIL"})
    with SessionLocal() as db:
        assert db.scalar(select(ProgrammeOffering.id).where(ProgrammeOffering.code == "FAIL")) is None


def test_list_query_count_is_constant(client):
    staff = make_staff(client, ["publisher"])
    _, institution, _, _, data = setup_offering(staff)
    assert staff.post(OFFERINGS, data).status_code == 201

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = staff.get(OFFERINGS, params={"institution_id": institution["id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(1, 10):
        assert staff.post(OFFERINGS, {**data, "code": f"OFFERING{n}"}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
