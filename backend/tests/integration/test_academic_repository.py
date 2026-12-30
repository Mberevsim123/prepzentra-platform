from __future__ import annotations

import uuid

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.core.exceptions import BadRequest
from app.modules.academic import repository, service
from app.modules.academic.models import Country
from tests.db import SessionLocal, run
from tests.helpers import API, make_staff
from tests.integration.test_academic_subjects import put_link, setup_catalogue


def test_public_pagination_query_count_is_independent_of_result_size(client):
    staff = make_staff(client, ["publisher"])
    _, _, exam, subject, _ = setup_catalogue(staff)
    assert put_link(staff, exam["id"], subject["id"], "ACTIVE").status_code == 200
    assert staff.post("/admin/academic/topics", {"subject_id": subject["id"], "code": "T0", "name": "Topic 0"}).status_code == 201

    def count_queries():
        queries = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                queries.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = client.get(API + "/academic/topics", params={"page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(queries), response.json()

    initial_count, initial_page = count_queries()
    for n in range(1, 10):
        assert staff.post("/admin/academic/topics", {"subject_id": subject["id"], "code": f"T{n}",
                                                     "name": f"Topic {n}"}).status_code == 201
    larger_count, larger_page = count_queries()
    assert initial_page["total"] == 1 and larger_page["total"] == 10
    assert initial_count == larger_count == 2  # count query and bounded page query


def test_service_rejects_internal_mass_assignment():
    actor = uuid.uuid4()
    with pytest.raises(BadRequest):
        run(service.update(None, "country", uuid.uuid4(), {"code": "GH"}, actor))
    with pytest.raises(BadRequest):
        run(service.create(None, "country", {"code": "NG", "name": "Nigeria", "status": "ACTIVE"}, actor))
    with pytest.raises(BadRequest):
        run(service.set_association(None, uuid.uuid4(), uuid.uuid4(), "INVALID", actor))


def test_audit_failure_rolls_back_catalogue_write(client, monkeypatch):
    staff = make_staff(client, ["publisher"])

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("simulated audit failure")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="simulated audit failure"):
        staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"})
    with SessionLocal() as db:
        assert db.scalar(select(Country.id).where(Country.code == "NG")) is None
