from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from sqlalchemy import event, select
from sqlalchemy.exc import IntegrityError

from app.core.config import settings
from app.core.database import SessionLocal as AsyncSessionLocal
from app.core.database import engine
from app.core.exceptions import BadRequest, Conflict
from app.core.time import utcnow
from app.modules.academic import repository, service
from app.modules.academic.models import AcademicEvidence
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal, run_db
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_syllabus import setup_version
from tests.integration.test_admission_requirements import REQUIREMENTS, setup_requirement
from tests.integration.test_combination_examinations import LINKS, setup_link

EVIDENCE = "/admin/academic/evidence"


def make_payload(target_id, *, key="requirement_id"):
    now = utcnow()
    return {
        key: target_id,
        "permitted_use": "REFERENCE",
        "rights_holder": "Example rights holder",
        "source_reference": "Public source identifier",
        "evidence_reference": "Restricted registry record 123",
        "territory": "Nigeria",
        "valid_from": (now - timedelta(days=1)).isoformat(),
        "valid_until": (now + timedelta(days=30)).isoformat(),
    }


def setup_evidence(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["administrator"])
    requirement = author.post(REQUIREMENTS, setup_requirement(author))
    assert requirement.status_code == 201
    return author, reviewer, make_payload(requirement.json()["id"])


def test_lifecycle_separation_and_audit(client):
    author, reviewer, data = setup_evidence(client)
    created = author.post(EVIDENCE, data)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["status"] == "DRAFT" and item["created_by"] == str(author.user_id)
    path = f"{EVIDENCE}/{item['id']}"
    assert author.post(path + "/attest").status_code == 403
    assert reviewer.post(EVIDENCE, data).status_code == 403
    result = reviewer.post(path + "/attest")
    assert result.status_code == 200 and result.json()["reviewed_by"] == str(reviewer.user_id)
    assert result.json()["status"] == "ATTESTED"
    assert author.patch(path, {"rights_holder": "Other"}).status_code in (404, 405)
    assert reviewer.post(path + "/attest").status_code == 409
    withdrawn = reviewer.post(path + "/withdraw")
    assert withdrawn.status_code == 200 and withdrawn.json()["status"] == "WITHDRAWN"
    assert reviewer.post(path + "/withdraw").status_code == 409
    assert reviewer.post(path + "/attest").status_code == 409
    assert author.get(EVIDENCE).json()["total"] == 1
    with SessionLocal() as db:
        actions = {
            event.action: event.actor_id
            for event in db.scalars(select(AuditEvent).where(AuditEvent.resource_id == item["id"]))
        }
    assert actions == {
        "academic.evidence.created": author.user_id,
        "academic.evidence.attested": reviewer.user_id,
        "academic.evidence.withdrawn": reviewer.user_id,
    }


def test_validation_target_expiry_and_self_review(client):
    author, reviewer, data = setup_evidence(client)
    for invalid in (
        {**data, "requirement_id": None},
        {**data, "syllabus_id": str(uuid.uuid4())},
        {**data, "permitted_use": "ALL"},
        {**data, "territory": " "},
        {**data, "valid_from": "2026-01-01T00:00:00"},
        {**data, "valid_until": data["valid_from"]},
        {**data, "status": "ATTESTED"},
    ):
        assert author.post(EVIDENCE, invalid).status_code == 422
    assert author.post(EVIDENCE, {**data, "requirement_id": str(uuid.uuid4())}).status_code == 404
    now = utcnow()
    expired = author.post(
        EVIDENCE,
        {
            **data,
            "valid_from": (now - timedelta(days=3)).isoformat(),
            "valid_until": (now - timedelta(days=1)).isoformat(),
        },
    )
    assert expired.status_code == 201
    assert reviewer.post(f"{EVIDENCE}/{expired.json()['id']}/attest").status_code == 409
    both = make_staff(client, ["publisher", "administrator"])
    own = both.post(EVIDENCE, data)
    assert own.status_code == 201
    assert both.post(f"{EVIDENCE}/{own.json()['id']}/attest").status_code == 403
    with SessionLocal() as db:
        row = db.get(AcademicEvidence, uuid.UUID(own.json()["id"]))
        row.permitted_use = "ALL"
        with pytest.raises(IntegrityError):
            db.flush()
        db.rollback()


def test_permissions_and_other_target(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["administrator"])
    *_, version = setup_version(author)
    data = make_payload(version["id"], key="syllabus_id")
    assert client.get(API + EVIDENCE).status_code == 401
    assert make_customer(client).get(EVIDENCE).status_code == 403
    assert make_staff(client, ["editor"]).get(EVIDENCE).status_code == 403
    create_user("evidence-publisher@example.com", roles=["publisher"])
    token = login(client, "evidence-publisher@example.com")["access_token"]
    assert client.get(API + EVIDENCE, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert client.get(API + "/academic/evidence").status_code == 404
    assert author.post(EVIDENCE, data).status_code == 201
    assert reviewer.get(EVIDENCE).status_code == 200
    assert reviewer.get(EVIDENCE, params={"page_size": 101}).status_code == 422
    assert reviewer.post(f"{EVIDENCE}/{uuid.uuid4()}/attest").status_code == 404


def test_super_admin_exemption_does_not_bypass_evidence_mfa(client, monkeypatch):
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("evidence-owner@example.com", roles=["super_admin"])
    issued = login(client, "evidence-owner@example.com")
    assert issued["mfa_required"] is False
    response = client.get(API + EVIDENCE, headers={"Authorization": f"Bearer {issued['access_token']}"})
    assert response.status_code == 403
    assert response.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"


def test_combination_link_target(client):
    author = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["administrator"])
    # Combination approval uses the existing catalogue workflow, which is also available to administrators.
    _, data = setup_link(author, reviewer)
    link = author.post(LINKS, data)
    assert link.status_code == 201
    payload = make_payload(link.json()["id"], key="combination_examination_id")
    evidence = author.post(EVIDENCE, payload)
    assert evidence.status_code == 201
    assert reviewer.post(f"{EVIDENCE}/{evidence.json()['id']}/attest").status_code == 200


def test_review_race_audit_rollback_and_queries(client, monkeypatch):
    author, reviewer, data = setup_evidence(client)
    second_reviewer = make_staff(client, ["administrator"])
    item = author.post(EVIDENCE, data).json()
    path = f"{EVIDENCE}/{item['id']}/attest"
    with ThreadPoolExecutor(max_workers=2) as pool:
        responses = list(pool.map(lambda staff: staff.post(path), [reviewer, second_reviewer]))
    assert sorted(response.status_code for response in responses) == [200, 409]

    def measure():
        queries = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                queries.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = reviewer.get(EVIDENCE, params={"page_size": 20})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(queries), response.json()["total"]

    first = measure()
    for _ in range(9):
        assert author.post(EVIDENCE, data).status_code == 201
    last = measure()
    assert first[1] == 1 and last[1] == 10 and first[0] == last[0]

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(f"{EVIDENCE}/{item['id']}/withdraw")
    with SessionLocal() as db:
        assert db.get(AcademicEvidence, uuid.UUID(item["id"])).status == "ATTESTED"


def test_attest_and_withdraw_race_and_audit_failure(client, monkeypatch):
    author, reviewer, data = setup_evidence(client)
    draft = author.post(EVIDENCE, data).json()
    path = f"{EVIDENCE}/{draft['id']}"
    original = repository.audit.record

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        author.post(EVIDENCE, data)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path + "/attest")
    with SessionLocal() as db:
        assert db.get(AcademicEvidence, uuid.UUID(draft["id"])).status == "DRAFT"
        assert len(list(db.scalars(select(AcademicEvidence.id)))) == 1
    monkeypatch.setattr(repository.audit, "record", original)
    with ThreadPoolExecutor(max_workers=2) as pool:
        attest = pool.submit(reviewer.post, path + "/attest")
        withdraw = pool.submit(reviewer.post, path + "/withdraw")
        attested, withdrawn = attest.result(), withdraw.result()
    assert attested.status_code == 200 and withdrawn.status_code in (200, 409)
    with SessionLocal() as db:
        item = db.get(AcademicEvidence, uuid.UUID(draft["id"]))
        assert item.status == ("WITHDRAWN" if withdrawn.status_code == 200 else "ATTESTED")


def test_scope_check_fails_closed_and_serializes_withdrawal(client):
    author, reviewer, data = setup_evidence(client)
    item = author.post(EVIDENCE, data).json()
    path = f"{EVIDENCE}/{item['id']}"
    scope = {
        "target_kind": "REQUIREMENT",
        "target_id": data["requirement_id"],
        "permitted_use": "REFERENCE",
        "territory": "Nigeria",
    }

    def check(value):
        return run_db(lambda db: service.lock_current_evidence(db, value))

    with pytest.raises(Conflict, match="No current attested evidence"):
        check(scope)
    assert reviewer.post(path + "/attest").status_code == 200
    assert str(check(scope).id) == item["id"]
    for change in (
        {"target_kind": "SYLLABUS"},
        {"target_id": str(uuid.uuid4())},
        {"permitted_use": "DISTRIBUTE"},
        {"territory": "Ghana"},
    ):
        with pytest.raises(Conflict, match="No current attested evidence"):
            check({**scope, **change})
    with pytest.raises(BadRequest):
        check({**scope, "target_kind": "UNKNOWN"})
    started, finished = Event(), Event()

    def withdraw():
        started.set()
        try:
            return reviewer.post(path + "/withdraw")
        finally:
            finished.set()

    async def hold_scope_lock():
        async with AsyncSessionLocal() as db:
            await service.lock_current_evidence(db, scope)
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(withdraw)
                assert started.wait(5)
                try:
                    assert not finished.wait(0.2)
                finally:
                    await db.commit()
                assert result.result(timeout=10).status_code == 200

    asyncio.run(hold_scope_lock())
    with pytest.raises(Conflict, match="No current attested evidence"):
        check(scope)


def test_scope_check_rejects_future_and_expired_attestations(client, monkeypatch):
    author, reviewer, data = setup_evidence(client)
    now = utcnow()
    future = author.post(
        EVIDENCE,
        {
            **data,
            "valid_from": (now + timedelta(days=1)).isoformat(),
            "valid_until": (now + timedelta(days=2)).isoformat(),
        },
    ).json()
    assert reviewer.post(f"{EVIDENCE}/{future['id']}/attest").status_code == 200
    scope = {
        "target_kind": "REQUIREMENT",
        "target_id": data["requirement_id"],
        "permitted_use": "REFERENCE",
        "territory": "Nigeria",
    }
    with pytest.raises(Conflict):
        run_db(lambda db: service.lock_current_evidence(db, scope))
    current = author.post(EVIDENCE, data).json()
    assert reviewer.post(f"{EVIDENCE}/{current['id']}/attest").status_code == 200
    monkeypatch.setattr(service, "utcnow", lambda: now + timedelta(days=60))
    with pytest.raises(Conflict):
        run_db(lambda db: service.lock_current_evidence(db, scope))


def test_scope_check_rechecks_expiry_after_row_lock(client, monkeypatch):
    author, reviewer, data = setup_evidence(client)
    item = author.post(EVIDENCE, data).json()
    assert reviewer.post(f"{EVIDENCE}/{item['id']}/attest").status_code == 200
    scope = {
        "target_kind": "REQUIREMENT",
        "target_id": data["requirement_id"],
        "permitted_use": "REFERENCE",
        "territory": "Nigeria",
    }
    now = utcnow()
    times = iter((now, now + timedelta(days=60)))
    monkeypatch.setattr(service, "utcnow", lambda: next(times))
    with pytest.raises(Conflict):
        run_db(lambda db: service.lock_current_evidence(db, scope))
