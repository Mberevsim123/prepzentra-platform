from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import event, select

from app.core.database import engine
from app.modules.academic import repository
from app.modules.academic.models import AcademicInstitution
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff

ACADEMIC = "/admin/academic/institutions"


def setup_institution(staff):
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()
    market = staff.post("/admin/institutions", {"name": "Test Academy"}).json()
    data = {"country_id": country["id"], "marketplace_institution_id": market["id"], "code": "TEST",
            "name": "Academic Test Academy", "source_reference": "test register"}
    response = staff.post(ACADEMIC, data)
    assert response.status_code == 201, response.text
    return country, market, data, response.json()


def test_marketplace_rename_delete_and_academic_lifecycle(client):
    staff = make_staff(client, ["publisher"])
    country, market, _, profile = setup_institution(staff)
    assert client.get(API + "/academic/institutions").status_code == 404
    assert staff.patch(f"/admin/institutions/{market['id']}", {"name": "Renamed Marketplace School"}).status_code == 200
    page = staff.get(ACADEMIC, params={"country_id": country["id"]}).json()
    assert page["total"] == 1 and page["items"][0]["name"] == "Academic Test Academy"
    assert client.get(API + "/institutions").json()[0]["name"] == "Renamed Marketplace School"
    editor = make_staff(client, ["editor"])
    product = editor.post("/admin/products", {"title": "Test pack", "summary": "Test", "price_kobo": 1000,
                                               "institution_id": market["id"]})
    assert product.status_code == 201
    assert staff.delete(f"/admin/institutions/{market['id']}").status_code == 409
    assert staff.delete(f"/admin/products/{product.json()['id']}").status_code == 204
    assert staff.delete(f"/admin/institutions/{market['id']}").status_code == 204
    persisted = staff.get(ACADEMIC).json()["items"][0]
    assert persisted["id"] == profile["id"] and persisted["marketplace_institution_id"] is None
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"status": "ARCHIVED"}).json()["status"] == "ARCHIVED"
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"status": "ACTIVE"}).json()["status"] == "ACTIVE"
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.institution.created", "academic.institution.updated"} <= actions


def test_validation_uniqueness_links_and_permissions(client):
    staff = make_staff(client, ["publisher"])
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    country, market, data, profile = setup_institution(staff)
    assert client.post(API + ACADEMIC, json=data).status_code == 401
    assert customer.post(ACADEMIC, data).status_code == 403
    assert editor.post(ACADEMIC, data).status_code == 403
    create_user("institution-publisher@example.com", roles=["publisher"])
    token = login(client, "institution-publisher@example.com")["access_token"]
    assert client.get(API + ACADEMIC, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert staff.post(ACADEMIC, data).status_code == 409
    assert staff.post(ACADEMIC, {**data, "code": "OTHER"}).status_code == 409
    other_country = staff.post("/admin/academic/countries", {"code": "GH", "name": "Ghana"}).json()
    assert staff.post(ACADEMIC, {**data, "country_id": other_country["id"], "marketplace_institution_id": None}).status_code == 201
    assert staff.post(ACADEMIC, {**data, "country_id": str(uuid.uuid4()), "code": "OTHER"}).status_code == 404
    assert staff.post(ACADEMIC, {**data, "marketplace_institution_id": str(uuid.uuid4()), "code": "OTHER"}).status_code == 404
    assert staff.post(ACADEMIC, {**data, "code": "OTHER", "source_reference": " "}).status_code == 422
    assert staff.post(ACADEMIC, {**data, "code": "OTHER", "status": "ACTIVE"}).status_code == 422
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"country_id": str(uuid.uuid4())}).status_code == 422
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{ACADEMIC}/{uuid.uuid4()}", {"name": "Missing"}).status_code == 404
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"marketplace_institution_id": None}).json()["marketplace_institution_id"] is None
    assert staff.patch(f"{ACADEMIC}/{profile['id']}", {"marketplace_institution_id": market["id"]}).status_code == 200
    assert staff.patch(f"/admin/academic/countries/{country['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert staff.post(ACADEMIC, {**data, "marketplace_institution_id": None, "code": "NEW"}).status_code == 409
    assert staff.get(ACADEMIC, params={"page_size": 101}).status_code == 422


def test_concurrent_marketplace_link_is_unique(client):
    staff = make_staff(client, ["publisher"])
    country, market, data, first = setup_institution(staff)
    assert staff.patch(f"{ACADEMIC}/{first['id']}", {"marketplace_institution_id": None}).status_code == 200
    second = staff.post(ACADEMIC, {**data, "code": "TWO", "marketplace_institution_id": None}).json()
    with ThreadPoolExecutor(max_workers=2) as pool:
        one = pool.submit(staff.patch, f"{ACADEMIC}/{first['id']}", {"marketplace_institution_id": market["id"]})
        two = pool.submit(staff.patch, f"{ACADEMIC}/{second['id']}", {"marketplace_institution_id": market["id"]})
        assert sorted([one.result().status_code, two.result().status_code]) == [200, 409]
    assert staff.get(ACADEMIC, params={"country_id": country["id"]}).json()["total"] == 2


def test_audit_failure_rolls_back_profile(client, monkeypatch):
    staff = make_staff(client, ["publisher"])
    country = staff.post("/admin/academic/countries", {"code": "NG", "name": "Nigeria"}).json()

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        staff.post(ACADEMIC, {"country_id": country["id"], "code": "FAIL", "name": "Test",
                              "source_reference": "test source"})
    with SessionLocal() as db:
        assert db.scalar(select(AcademicInstitution.id).where(AcademicInstitution.code == "FAIL")) is None


def test_list_queries_do_not_grow_per_result(client):
    staff = make_staff(client, ["publisher"])
    country, _, data, _ = setup_institution(staff)

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = staff.get(ACADEMIC, params={"country_id": country["id"], "page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    first_count, first_total = measure()
    for n in range(1, 10):
        assert staff.post(ACADEMIC, {**data, "code": f"TEST{n}", "marketplace_institution_id": None}).status_code == 201
    last_count, last_total = measure()
    assert (first_total, last_total) == (1, 10) and first_count == last_count
