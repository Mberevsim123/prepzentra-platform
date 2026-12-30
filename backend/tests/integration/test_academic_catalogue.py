from __future__ import annotations

import uuid

from sqlalchemy import select

from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff

COUNTRIES = "/admin/academic/countries"
BODIES = "/admin/academic/examination-bodies"


def make_entries(staff):
    country = staff.post(COUNTRIES, {"code": "NG", "name": "Nigeria"})
    body = staff.post(BODIES, {"code": "WAEC", "name": "West African Examinations Council"})
    assert country.status_code == body.status_code == 201
    return country.json(), body.json()


def test_country_body_discovery_archiving_and_audit(client):
    staff = make_staff(client, ["publisher"])
    country, body = make_entries(staff)
    ghana = staff.post(COUNTRIES, {"code": "GH", "name": "Ghana"}).json()
    path = f"{BODIES}/{body['id']}/countries/{country['id']}"
    assert client.get(API + "/academic/examination-bodies").json()["total"] == 0
    assert staff.client.put(API + path, headers=staff.headers(), json={"status": "ACTIVE"}).status_code == 200
    assert staff.client.put(API + f"{BODIES}/{body['id']}/countries/{ghana['id']}", headers=staff.headers(),
                            json={"status": "ACTIVE"}).status_code == 200
    page = client.get(API + "/academic/examination-bodies", params={"country": "NG"}).json()
    assert page["total"] == 1 and page["items"][0]["code"] == "WAEC"
    assert client.get(API + "/academic/examination-bodies", params={"country": "GH"}).json()["total"] == 1
    assert staff.get(f"{BODIES}/{body['id']}/countries").json()["total"] == 2
    assert staff.client.put(API + path, headers=staff.headers(), json={"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + "/academic/examination-bodies", params={"country": "NG"}).json()["total"] == 0
    assert client.get(API + "/academic/examination-bodies", params={"country": "GH"}).json()["total"] == 1
    assert staff.patch(f"{COUNTRIES}/{ghana['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + "/academic/examination-bodies").json()["total"] == 0
    assert staff.get(BODIES).json()["total"] == 1
    assert staff.patch(f"{COUNTRIES}/{ghana['id']}", {"status": "ACTIVE"}).status_code == 200
    assert client.get(API + "/academic/examination-bodies").json()["total"] == 1
    assert staff.patch(f"{BODIES}/{body['id']}", {"status": "ARCHIVED"}).status_code == 200
    assert client.get(API + "/academic/examination-bodies").json()["total"] == 0
    assert staff.patch(f"{BODIES}/{body['id']}", {"status": "ACTIVE"}).status_code == 200
    assert client.get(API + "/academic/examination-bodies").json()["total"] == 1
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.actor_id == staff.user_id)))
    assert {"academic.academic_countries.created", "academic.academic_countries.updated",
            "academic.academic_examination_bodies.created", "academic.body_country.updated"} <= actions


def test_validation_uniqueness_and_pagination(client):
    staff = make_staff(client, ["publisher"])
    country, body = make_entries(staff)
    assert staff.post(COUNTRIES, {"code": "NG", "name": "Duplicate"}).status_code == 409
    assert staff.post(BODIES, {"code": "WAEC", "name": "Duplicate"}).status_code == 409
    assert staff.post(COUNTRIES, {"code": "ng", "name": "Nigeria"}).status_code == 422
    assert staff.post(COUNTRIES, {"code": "XY", "name": "  "}).status_code == 422
    assert staff.post(COUNTRIES, {"code": "GH", "name": "Ghana", "status": "ARCHIVED"}).status_code == 422
    assert staff.patch(f"{COUNTRIES}/{country['id']}", {"name": None}).status_code == 422
    assert staff.patch(f"{BODIES}/{body['id']}", {}).status_code == 422
    assert staff.patch(f"{BODIES}/{uuid.uuid4()}", {"name": "Unknown"}).status_code == 404
    assert staff.client.put(API + f"{BODIES}/{body['id']}/countries/{uuid.uuid4()}", headers=staff.headers(),
                            json={"status": "ACTIVE"}).status_code == 404
    assert staff.post(COUNTRIES, {"code": "GH", "name": "Ghana"}).status_code == 201
    response = client.get(API + "/academic/countries", params={"page_size": 1})
    assert response.status_code == 200 and response.json()["total"] == 2 and len(response.json()["items"]) == 1
    assert client.get(API + "/academic/countries", params={"page_size": 101}).status_code == 422


def test_management_requires_permission_and_mfa(client):
    customer = make_customer(client)
    editor = make_staff(client, ["editor"])
    assert client.post(API + COUNTRIES, json={"code": "NG", "name": "Nigeria"}).status_code == 401
    assert customer.post(COUNTRIES, {"code": "NG", "name": "Nigeria"}).status_code == 403
    assert editor.post(COUNTRIES, {"code": "NG", "name": "Nigeria"}).status_code == 403
    create_user("publisher@example.com", roles=["publisher"])
    token = login(client, "publisher@example.com")["access_token"]
    response = client.post(API + COUNTRIES, headers={"Authorization": f"Bearer {token}"},
                           json={"code": "NG", "name": "Nigeria"})
    assert response.status_code == 403 and response.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"
    assert client.get(API + "/academic/countries").status_code == 200
