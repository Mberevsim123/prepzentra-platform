from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from sqlalchemy import event, select

from app.core.config import settings
from app.core.database import engine
from app.core.time import utcnow
from app.modules.academic import repository, service
from app.modules.academic.models import AdmissionRuleSet
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE
from tests.integration.test_admission_requirements import REQUIREMENTS
from tests.integration.test_combination_revalidation import setup_check

RULES = "/admin/academic/admission-rule-sets"


def payload(requirement_id, subject_id):
    return {
        "requirement_id": requirement_id,
        "version": "1",
        "source_reference": "Synthetic source for testing",
        "expression": {
            "kind": "ALL",
            "children": [
                {"kind": "SUBJECT_GRADE", "subject_id": subject_id, "scheme": "EXAMPLE", "grade": "C"},
                {
                    "kind": "AT_LEAST",
                    "count": 1,
                    "children": [
                        {"kind": "QUALIFICATION", "qualification": "EXAMPLE"},
                        {"kind": "MANUAL_REVIEW", "note": "Check a synthetic waiver"},
                    ],
                },
                {"kind": "MAX_SITTINGS", "scheme": "EXAMPLE", "count": 2},
                {"kind": "MIN_SCORE", "scheme": "EXAMPLE", "count": 120},
            ],
        },
    }


def test_rule_lifecycle_review_evidence_and_audit(client):
    author, _, reviewer, combo, _, _, req_ev, _, _, _ = setup_check(client)
    data = payload(combo["requirement_id"], combo["required_subject_ids"][0])
    created = author.post(RULES, data)
    assert created.status_code == 201, created.text
    item = created.json()
    assert item["status"] == "DRAFT" and item["expression"]["kind"] == "ALL"
    assert author.post(RULES, data).status_code == 409
    path = f"{RULES}/{item['id']}"
    assert author.post(path + "/approve").status_code == 403
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/clear-selection").status_code == 200
    assert reviewer.post(path + "/approve").status_code == 409
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/select").status_code == 200
    assert reviewer.post(f"{EVIDENCE}/{req_ev['id']}/withdraw").status_code == 200
    assert reviewer.post(path + "/approve").status_code == 409
    from tests.integration.test_requirement_selection import add_evidence

    evidence = add_evidence(author, reviewer, combo["requirement_id"])
    result = reviewer.post(path + "/approve")
    assert result.status_code == 200, result.text
    assert result.json()["reviewed_by"] == str(reviewer.user_id)
    assert author.patch(
        path, {"expression": {"kind": "QUALIFICATION", "qualification": "CHANGED"}}
    ).status_code in (404, 405)
    listed = author.get(RULES, params={"requirement_id": combo["requirement_id"]})
    assert listed.status_code == 200 and listed.json()["total"] == 1
    assert reviewer.post(path + "/archive").json()["status"] == "ARCHIVED"
    with SessionLocal() as db:
        approval = db.scalar(
            select(AuditEvent).where(
                AuditEvent.resource_id == item["id"],
                AuditEvent.action == "academic.admission_rule_set.approved",
            )
        )
        assert approval.actor_id == reviewer.user_id
        assert approval.details["requirement_evidence_id"] == evidence["id"]


def test_rule_shape_limits_permissions_and_author_separation(client, monkeypatch):
    author, _, reviewer, combo, _, _, _, _, _, _ = setup_check(client)
    data = payload(combo["requirement_id"], combo["required_subject_ids"][0])
    assert client.post(API + RULES, json=data).status_code == 401
    assert make_customer(client).post(RULES, data).status_code == 403
    assert client.get(API + "/academic/admission-rule-sets").status_code == 404
    create_user("rule-no-mfa@example.com", roles=["administrator"])
    token = login(client, "rule-no-mfa@example.com")["access_token"]
    assert client.get(API + RULES, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("rule-owner@example.com", roles=["super_admin"])
    token = login(client, "rule-owner@example.com")["access_token"]
    assert client.get(API + RULES, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    for expr in (
        {"kind": "ANY", "children": []},
        {"kind": "AT_LEAST", "count": 2, "children": [{"kind": "QUALIFICATION", "qualification": "A"}]},
        {"kind": "SUBJECT_GRADE", "subject_id": str(uuid.uuid4()), "scheme": "EXAMPLE"},
        {"kind": "QUALIFICATION", "qualification": "A", "unexpected": True},
        {"kind": "MAX_SITTINGS", "scheme": "EXAMPLE", "count": 0},
        {"kind": "ALL", "children": [{"kind": "QUALIFICATION", "qualification": "A"}] * 21},
    ):
        assert author.post(RULES, {**data, "expression": expr}).status_code == 422
    deep = {"kind": "QUALIFICATION", "qualification": "A"}
    for _ in range(8):
        deep = {"kind": "ALL", "children": [deep]}
    assert author.post(RULES, {**data, "expression": deep}).status_code == 422
    wide = {
        "kind": "ALL",
        "children": [{"kind": "ALL", "children": [{"kind": "QUALIFICATION", "qualification": "A"}] * 20}] * 5,
    }
    assert author.post(RULES, {**data, "expression": wide}).status_code == 422
    missing_subject = payload(combo["requirement_id"], str(uuid.uuid4()))
    assert author.post(RULES, missing_subject).status_code == 404
    both = make_staff(client, ["publisher", "administrator"])
    own = both.post(RULES, {**data, "version": "SELF"})
    assert own.status_code == 201, own.text
    assert both.post(f"{RULES}/{own.json()['id']}/approve").status_code == 403
    assert reviewer.post(f"{RULES}/{uuid.uuid4()}/approve").status_code == 404


def test_review_rechecks_subject_and_evidence_expiry(client, monkeypatch):
    author, _, reviewer, combo, _, _, _, _, _, _ = setup_check(client)
    subject_id = combo["required_subject_ids"][0]
    item = author.post(RULES, payload(combo["requirement_id"], subject_id)).json()
    path = f"{RULES}/{item['id']}/approve"
    assert author.patch(f"/admin/academic/subjects/{subject_id}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.post(path).status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subject_id}", {"status": "ACTIVE"}).status_code == 200
    now = utcnow()
    times = iter([now] * 4 + [now + timedelta(days=60)])
    monkeypatch.setattr(service, "utcnow", lambda: next(times))
    assert reviewer.post(path).status_code == 409


def test_rule_list_query_count_does_not_grow_with_rows(client):
    author, _, reviewer, combo, _, _, _, _, _, _ = setup_check(client)
    data = payload(combo["requirement_id"], combo["required_subject_ids"][0])
    assert author.post(RULES, data).status_code == 201

    def measure():
        statements = []

        def record(_conn, _cursor, statement, _params, _context, _many):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = reviewer.get(RULES, params={"requirement_id": combo["requirement_id"]})
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200
        return len(statements), response.json()["total"]

    small = measure()
    for index in range(2, 7):
        assert author.post(RULES, {**data, "version": str(index)}).status_code == 201
    large = measure()
    assert (small[1], large[1]) == (1, 6)
    assert small[0] == large[0]


def test_concurrent_review_and_audit_failure(client, monkeypatch):
    author, _, reviewer, combo, _, _, _, _, _, _ = setup_check(client)
    item = author.post(RULES, payload(combo["requirement_id"], combo["required_subject_ids"][0])).json()
    path = f"{RULES}/{item['id']}/approve"
    original = repository.audit.record

    def fail(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path)
    with SessionLocal() as db:
        assert db.get(AdmissionRuleSet, uuid.UUID(item["id"])).status == "DRAFT"
    monkeypatch.setattr(repository.audit, "record", original)
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(pool.map(lambda _: reviewer.post(path), range(2)))
    assert sorted(result.status_code for result in results) == [200, 409]
