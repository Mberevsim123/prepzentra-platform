from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.time import utcnow
from app.modules.academic import repository, service
from app.modules.academic.models import AcademicInstitution, AdmissionRequirement, ProgrammeOffering
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE, make_payload
from tests.integration.test_admission_requirements import REQUIREMENTS, setup_requirement


def create_requirement(author, reviewer, data):
    created = author.post(REQUIREMENTS, data)
    assert created.status_code == 201, created.text
    req = created.json()
    response = reviewer.post(f"{REQUIREMENTS}/{req['id']}/approve")
    assert response.status_code == 200, response.text
    return req


def add_evidence(author, reviewer, req_id, **changes):
    created = author.post(EVIDENCE, {**make_payload(req_id), "territory": "NG", **changes})
    assert created.status_code == 201, created.text
    result = reviewer.post(f"{EVIDENCE}/{created.json()['id']}/attest")
    assert result.status_code == 200, result.text
    return created.json()


def setup_selected_scope(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["administrator"])
    data = setup_requirement(author)
    first = create_requirement(author, reviewer, data)
    return author, reviewer, data, first


def test_selection_lifecycle_and_audit(client):
    author, reviewer, data, first = setup_selected_scope(client)
    path = f"{REQUIREMENTS}/{first['id']}"
    assert first["is_selected"] is False and first["selected_by"] is None
    assert reviewer.post(path + "/select").status_code == 409
    evidence = add_evidence(author, reviewer, first["id"])
    selected = reviewer.post(path + "/select")
    assert selected.status_code == 200, selected.text
    assert selected.json()["is_selected"] is True
    assert selected.json()["selected_by"] == str(reviewer.user_id)
    second = create_requirement(author, reviewer, {**data, "version": "2"})
    add_evidence(author, reviewer, second["id"])
    second_path = f"{REQUIREMENTS}/{second['id']}"
    assert reviewer.post(second_path + "/select").status_code == 409
    assert reviewer.post(path + "/clear-selection").json()["is_selected"] is False
    assert reviewer.post(path + "/clear-selection").status_code == 409
    assert reviewer.post(second_path + "/select").status_code == 200
    archived = reviewer.post(second_path + "/archive")
    assert archived.status_code == 200 and archived.json()["is_selected"] is False
    assert archived.json()["selected_by"] is None
    assert reviewer.post(second_path + "/select").status_code == 409
    with SessionLocal() as db:
        events = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == first["id"])))
        selection_event = db.scalar(
            select(AuditEvent).where(
                AuditEvent.resource_id == first["id"],
                AuditEvent.action == "academic.admission_requirement.selected",
            )
        )
        assert selection_event.actor_id == reviewer.user_id
        assert selection_event.details["evidence_id"] == evidence["id"]
    assert {
        "academic.admission_requirement.selected",
        "academic.admission_requirement.selection_cleared",
    } <= events


def test_exact_scope_evidence_and_parent_status(client):
    author, reviewer, _, first = setup_selected_scope(client)
    path = f"{REQUIREMENTS}/{first['id']}"
    wrong = add_evidence(author, reviewer, first["id"], permitted_use="DISTRIBUTE")
    add_evidence(author, reviewer, first["id"], territory="Ghana")
    assert reviewer.post(path + "/select").status_code == 409
    evidence = add_evidence(author, reviewer, first["id"])
    assert reviewer.post(f"{EVIDENCE}/{evidence['id']}/withdraw").status_code == 200
    assert reviewer.post(path + "/select").status_code == 409
    assert wrong["id"] != evidence["id"]
    active_evidence = add_evidence(author, reviewer, first["id"])
    with SessionLocal() as db:
        req = db.get(AdmissionRequirement, uuid.UUID(first["id"]))
        offering = db.get(ProgrammeOffering, req.offering_id)
        institution = db.get(AcademicInstitution, offering.institution_id)
        parents = (
            ("programme-offerings", str(offering.id)),
            ("institutions", str(institution.id)),
            ("countries", str(institution.country_id)),
            ("programmes", str(offering.programme_id)),
            ("units", str(offering.unit_id)),
        )
    for route, identifier in parents:
        assert (
            author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ARCHIVED"}).status_code == 200
        )
        assert reviewer.post(path + "/select").status_code == 409
        assert author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ACTIVE"}).status_code == 200
    assert reviewer.post(path + "/select").status_code == 200
    assert reviewer.post(f"{EVIDENCE}/{active_evidence['id']}/withdraw").status_code == 200
    assert (
        author.patch(f"/admin/academic/institutions/{parents[1][1]}", {"status": "ARCHIVED"}).status_code
        == 200
    )
    assert reviewer.post(path + "/clear-selection").status_code == 200


def test_expiry_roles_and_author_separation(client, monkeypatch):
    author, reviewer, data, first = setup_selected_scope(client)
    path = f"{REQUIREMENTS}/{first['id']}"
    future = utcnow() + timedelta(days=1)
    add_evidence(
        author,
        reviewer,
        first["id"],
        valid_from=future.isoformat(),
        valid_until=(future + timedelta(days=1)).isoformat(),
    )
    assert reviewer.post(path + "/select").status_code == 409
    add_evidence(author, reviewer, first["id"])
    original_clock = service.utcnow
    monkeypatch.setattr(service, "utcnow", lambda: utcnow() + timedelta(days=90))
    assert reviewer.post(path + "/select").status_code == 409
    monkeypatch.setattr(service, "utcnow", original_clock)
    assert client.post(API + path + "/select").status_code == 401
    assert make_customer(client).post(path + "/select").status_code == 403
    assert author.post(path + "/select").status_code == 403
    create_user("selection-admin@example.com", roles=["administrator"])
    token = login(client, "selection-admin@example.com")["access_token"]
    assert (
        client.post(API + path + "/select", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    )
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("selection-owner@example.com", roles=["super_admin"])
    owner_token = login(client, "selection-owner@example.com")["access_token"]
    assert (
        client.post(API + path + "/select", headers={"Authorization": f"Bearer {owner_token}"}).status_code
        == 403
    )
    both = make_staff(client, ["publisher", "administrator"])
    own = create_requirement(both, reviewer, {**data, "version": "SELF"})
    add_evidence(author, reviewer, own["id"])
    assert both.post(f"{REQUIREMENTS}/{own['id']}/select").status_code == 403
    assert reviewer.post(f"{REQUIREMENTS}/{uuid.uuid4()}/select").status_code == 404


def test_simultaneous_selection_unique_and_rollback(client, monkeypatch):
    author, reviewer, data, first = setup_selected_scope(client)
    second = create_requirement(author, reviewer, {**data, "version": "2"})
    add_evidence(author, reviewer, first["id"])
    add_evidence(author, reviewer, second["id"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda item: reviewer.post(f"{REQUIREMENTS}/{item['id']}/select"), [first, second])
        )
    assert sorted(result.status_code for result in responses) == [200, 409]
    selected_id = next(result.json()["id"] for result in responses if result.status_code == 200)
    with SessionLocal() as db:
        rows = list(
            db.scalars(
                select(AdmissionRequirement).where(
                    AdmissionRequirement.offering_id == uuid.UUID(data["offering_id"])
                )
            )
        )
        assert sum(row.is_selected for row in rows) == 1
        other = next(row for row in rows if str(row.id) != selected_id)
        other.is_selected, other.selected_by, other.selected_at = True, reviewer.user_id, utcnow()
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{REQUIREMENTS}/{selected_id}/clear-selection")
    with SessionLocal() as db:
        assert db.get(AdmissionRequirement, uuid.UUID(selected_id)).is_selected is True


def test_different_cycles_select_independently_and_selection_audit_rolls_back(client, monkeypatch):
    author, reviewer, data, first = setup_selected_scope(client)
    second = create_requirement(author, reviewer, {**data, "cycle": "2027-2028"})
    third = create_requirement(author, reviewer, {**data, "entry_route": "DIRECT"})
    for req in (first, second, third):
        add_evidence(author, reviewer, req["id"])
    original = repository.audit.record

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{REQUIREMENTS}/{first['id']}/select")
    with SessionLocal() as db:
        assert db.get(AdmissionRequirement, uuid.UUID(first["id"])).is_selected is False
    monkeypatch.setattr(repository.audit, "record", original)
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(
            pool.map(lambda req: reviewer.post(f"{REQUIREMENTS}/{req['id']}/select"), [first, second, third])
        )
    assert [response.status_code for response in results] == [200, 200, 200]
