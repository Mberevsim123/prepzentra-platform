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
from app.modules.academic.models import CombinationExamination
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE, make_payload
from tests.integration.test_admission_requirements import REQUIREMENTS
from tests.integration.test_combination_examinations import LINKS
from tests.integration.test_combination_revalidation import setup_check


def next_version(author, approver, reviewer, data, version="2"):
    result = author.post(LINKS, {**data, "version": version})
    assert result.status_code == 201, result.text
    link_id = result.json()["id"]
    assert approver.post(f"{LINKS}/{link_id}/approve").status_code == 200
    evidence = author.post(
        EVIDENCE, {**make_payload(link_id, key="combination_examination_id"), "territory": "NG"}
    )
    assert evidence.status_code == 201, evidence.text
    evidence = evidence.json()
    assert reviewer.post(f"{EVIDENCE}/{evidence['id']}/attest").status_code == 200
    return link_id, evidence


def test_selection_lifecycle_and_audit(client):
    author, approver, reviewer, _, data, first, req_ev, link_ev, _, _ = setup_check(client)
    path = f"{LINKS}/{first}"
    assert reviewer.post(path + "/select").status_code == 200
    selected = reviewer.get(LINKS, params={"combination_id": data["combination_id"]}).json()["items"][0]
    assert selected["is_selected"] and selected["selected_by"] == str(reviewer.user_id)
    second, _ = next_version(author, approver, reviewer, data)
    assert reviewer.post(f"{LINKS}/{second}/select").status_code == 409
    assert reviewer.post(path + "/clear-selection").json()["is_selected"] is False
    assert reviewer.post(path + "/clear-selection").status_code == 409
    assert reviewer.post(f"{LINKS}/{second}/select").status_code == 200
    archived = approver.post(f"{LINKS}/{second}/archive")
    assert archived.status_code == 200 and not archived.json()["is_selected"]
    assert archived.json()["selected_by"] is None and archived.json()["selected_at"] is None
    with SessionLocal() as db:
        audit = db.scalar(
            select(AuditEvent).where(
                AuditEvent.resource_id == first,
                AuditEvent.action == "academic.combination_examination.selected",
            )
        )
        assert audit.actor_id == reviewer.user_id
        assert audit.details == {"requirement_evidence_id": req_ev["id"], "link_evidence_id": link_ev["id"]}


def test_permissions_and_stale_dependency(client, monkeypatch):
    author, approver, reviewer, combo, data, first, _, link_ev, _, institution_id = setup_check(client)
    path = f"{LINKS}/{first}"
    assert client.post(API + path + "/select").status_code == 401
    assert make_customer(client).post(path + "/select").status_code == 403
    assert author.post(path + "/select").status_code == 403
    create_user("link-select-no-mfa@example.com", roles=["administrator"])
    token = login(client, "link-select-no-mfa@example.com")["access_token"]
    assert (
        client.post(API + path + "/select", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    )
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("link-select-owner@example.com", roles=["super_admin"])
    token = login(client, "link-select-owner@example.com")["access_token"]
    assert (
        client.post(API + path + "/select", headers={"Authorization": f"Bearer {token}"}).status_code == 403
    )
    assert reviewer.post(f"{LINKS}/{uuid.uuid4()}/select").status_code == 404
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/clear-selection").status_code == 200
    assert reviewer.post(path + "/select").status_code == 409
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/select").status_code == 200
    original = service.utcnow
    monkeypatch.setattr(service, "utcnow", lambda: utcnow() + timedelta(days=60))
    assert reviewer.post(path + "/select").status_code == 409
    monkeypatch.setattr(service, "utcnow", original)
    assert reviewer.post(path + "/select").status_code == 200
    assert reviewer.post(f"{EVIDENCE}/{link_ev['id']}/withdraw").status_code == 200
    assert (
        author.patch(f"/admin/academic/institutions/{institution_id}", {"status": "ARCHIVED"}).status_code
        == 200
    )
    assert reviewer.post(path + "/clear-selection").status_code == 200
    assert reviewer.post(path + "/select").status_code == 409
    both = make_staff(client, ["publisher", "administrator"])
    own_id, _ = next_version(both, approver, reviewer, data, version="SELF")
    assert both.post(f"{LINKS}/{own_id}/select").status_code == 403


def test_concurrent_selection_unique_and_audit_rollback(client, monkeypatch):
    author, approver, reviewer, _, data, first, _, _, _, _ = setup_check(client)
    second, _ = next_version(author, approver, reviewer, data)

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    original = repository.audit.record
    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{LINKS}/{first}/select")
    with SessionLocal() as db:
        assert not db.get(CombinationExamination, uuid.UUID(first)).is_selected
        row = db.get(CombinationExamination, uuid.UUID(first))
        row.is_selected, row.selected_by, row.selected_at = True, row.created_by, utcnow()
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    monkeypatch.setattr(repository.audit, "record", original)
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(
            pool.map(lambda link_id: reviewer.post(f"{LINKS}/{link_id}/select"), (first, second))
        )
    assert sorted(response.status_code for response in responses) == [200, 409]
    selected = next(response.json()["id"] for response in responses if response.status_code == 200)
    with SessionLocal() as db:
        other = db.get(CombinationExamination, uuid.UUID(second if selected == first else first))
        other.is_selected, other.selected_by, other.selected_at = True, reviewer.user_id, utcnow()
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()
    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{LINKS}/{selected}/clear-selection")
    with SessionLocal() as db:
        assert db.get(CombinationExamination, uuid.UUID(selected)).is_selected


def test_different_combination_scopes_can_be_selected(client):
    author, approver, reviewer, combo, data, first, _, _, _, _ = setup_check(client)
    other = author.post("/admin/academic/subject-combinations", {**combo, "code": "ALTERNATIVE"})
    assert other.status_code == 201, other.text
    cid = other.json()["id"]
    assert approver.post(f"/admin/academic/subject-combinations/{cid}/approve").status_code == 200
    second, _ = next_version(author, approver, reviewer, {**data, "combination_id": cid}, version="1")
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda link_id: reviewer.post(f"{LINKS}/{link_id}/select"), (first, second)))
    assert [result.status_code for result in results] == [200, 200]
