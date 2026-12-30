from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select, update
from sqlalchemy.exc import DataError, IntegrityError

from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import Examination
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_examinations import ADMIN, PUBLIC, setup_exam


def test_level_lifecycle_and_public_contract(client):
    staff = make_staff(client, ["publisher"])
    country, body, exam = setup_exam(staff)
    assert exam["level_code"] is None
    path = f"{ADMIN}/{exam['id']}"
    assert staff.patch(path, {"level_code": "SENIOR-SECONDARY"}).json()["level_code"] == "SENIOR-SECONDARY"
    assert staff.get(ADMIN).json()["items"][0]["level_code"] == "SENIOR-SECONDARY"
    link = f"/admin/academic/examination-bodies/{body['id']}/countries/{country['id']}"
    assert staff.client.put(API + link, headers=staff.headers(), json={"status": "ACTIVE"}).status_code == 200
    assert "level_code" not in client.get(API + PUBLIC).json()["items"][0]
    created = staff.post(
        ADMIN, {"body_id": body["id"], "code": "OTHER", "name": "Other", "level_code": "ENTRY"}
    )
    assert created.status_code == 201 and created.json()["level_code"] == "ENTRY"
    assert staff.patch(path, {"level_code": None}).json()["level_code"] is None
    with SessionLocal() as db:
        events = list(
            db.scalars(
                select(AuditEvent).where(
                    AuditEvent.resource_id == exam["id"],
                    AuditEvent.action == "academic.academic_examinations.updated",
                )
            )
        )
        assert len(events) == 2 and all(event.actor_id == staff.user_id for event in events)
        assert all("level_code" in event.details["fields"] for event in events)


def test_level_validation_and_database_constraint(client):
    staff = make_staff(client, ["publisher"])
    _, body, exam = setup_exam(staff)
    path = f"{ADMIN}/{exam['id']}"
    for invalid in ("", " ", "lower", "A--B", "-A", "A-", "A" * 41, 123):
        assert staff.patch(path, {"level_code": invalid}).status_code == 422
        assert (
            staff.post(
                ADMIN, {"body_id": body["id"], "code": "NEW", "name": "New", "level_code": invalid}
            ).status_code
            == 422
        )
        with pytest.raises(BadRequest):
            run(
                service.update(
                    None, "examination", uuid.UUID(exam["id"]), {"level_code": invalid}, staff.user_id
                )
            )
    assert staff.patch(path, {"name": None}).status_code == 422
    assert (
        staff.patch(f"/admin/academic/examination-bodies/{body['id']}", {"level_code": "ENTRY"}).status_code
        == 422
    )
    with pytest.raises(BadRequest):
        run(service.update(None, "body", uuid.UUID(body["id"]), {"level_code": "ENTRY"}, staff.user_id))
    for invalid in ("bad-code", "A" * 41):
        with SessionLocal() as db, pytest.raises((IntegrityError, DataError)):
            db.execute(
                update(Examination).where(Examination.id == uuid.UUID(exam["id"])).values(level_code=invalid)
            )
            db.flush()


def test_level_write_authorization_and_audit_rollback(client, monkeypatch):
    staff = make_staff(client, ["publisher"])
    _, _, exam = setup_exam(staff)
    path = f"{ADMIN}/{exam['id']}"
    assert client.patch(API + path, json={"level_code": "ENTRY"}).status_code == 401
    assert make_customer(client).patch(path, {"level_code": "ENTRY"}).status_code == 403
    assert make_staff(client, ["editor"]).patch(path, {"level_code": "ENTRY"}).status_code == 403
    create_user("level-publisher@example.com", roles=["publisher"])
    token = login(client, "level-publisher@example.com")["access_token"]
    assert (
        client.patch(
            API + path, headers={"Authorization": f"Bearer {token}"}, json={"level_code": "ENTRY"}
        ).status_code
        == 403
    )

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        staff.patch(path, {"level_code": "ENTRY"})
    with SessionLocal() as db:
        assert db.get(Examination, uuid.UUID(exam["id"])).level_code is None
