from __future__ import annotations

import uuid
from concurrent.futures import ThreadPoolExecutor

import pytest
from sqlalchemy import select

from app.core.config import settings
from app.modules.academic import repository
from app.modules.academic.models import AdmissionRuleSet
from app.modules.audit.models import AuditEvent
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE
from tests.integration.test_admission_rule_sets import RULES, payload
from tests.integration.test_combination_revalidation import setup_check


def prepare(client):
    author, _, reviewer, combo, _, _, evidence, _, _, _ = setup_check(client)
    data = payload(combo["requirement_id"], combo["required_subject_ids"][0])
    first = author.post(RULES, data)
    second = author.post(RULES, {**data, "version": "2"})
    assert first.status_code == second.status_code == 201
    for item in (first, second):
        assert reviewer.post(f"{RULES}/{item.json()['id']}/approve").status_code == 200
    return author, reviewer, first.json()["id"], second.json()["id"], evidence


def test_selection_revalidation_and_archive(client):
    author, reviewer, first, second, evidence = prepare(client)
    path = f"{RULES}/{first}"
    assert client.post(API + path + "/select").status_code == 401
    assert make_customer(client).post(path + "/select").status_code == 403
    assert author.post(path + "/select").status_code == 403
    assert reviewer.get(path + "/selected-check").status_code == 409
    selected = reviewer.post(path + "/select")
    assert selected.status_code == 200, selected.text
    assert selected.json()["is_selected"] is True
    assert reviewer.post(f"{RULES}/{second}/select").status_code == 409
    checked = reviewer.get(path + "/selected-check")
    assert checked.status_code == 200, checked.text
    assert checked.json()["evidence_id"] == evidence["id"]
    assert reviewer.post(f"{EVIDENCE}/{evidence['id']}/withdraw").status_code == 200
    assert reviewer.get(path + "/selected-check").status_code == 409
    assert reviewer.post(path + "/clear-selection").status_code == 200
    assert reviewer.post(path + "/clear-selection").status_code == 409
    assert reviewer.post(path + "/archive").json()["is_selected"] is False
    with SessionLocal() as db:
        actions = set(db.scalars(select(AuditEvent.action).where(AuditEvent.resource_id == first)))
    assert {
        "academic.admission_rule_set.selected",
        "academic.admission_rule_set.selection_cleared",
    } <= actions


def test_competing_selections_have_one_winner(client):
    _, reviewer, first, second, _ = prepare(client)
    other = make_staff(client, ["administrator"])
    with ThreadPoolExecutor(max_workers=2) as pool:
        results = list(
            pool.map(
                lambda pair: pair[0].post(f"{RULES}/{pair[1]}/select"), [(reviewer, first), (other, second)]
            )
        )
    assert sorted(result.status_code for result in results) == [200, 409]


def test_selection_requires_independent_selector(client):
    author, reviewer, _, _, _ = prepare(client)
    both = make_staff(client, ["publisher", "administrator"])
    existing = author.get(RULES).json()["items"][0]
    data = {
        "requirement_id": existing["requirement_id"],
        "version": "SELF",
        "source_reference": "Synthetic",
        "expression": {"kind": "QUALIFICATION", "qualification": "EXAMPLE"},
    }
    own = both.post(RULES, data)
    assert own.status_code == 201
    path = f"{RULES}/{own.json()['id']}"
    assert reviewer.post(path + "/approve").status_code == 200
    assert both.post(path + "/select").status_code == 403
    assert reviewer.get(f"{RULES}/{uuid.uuid4()}/selected-check").status_code == 404


def test_stale_subject_and_failed_audit_do_not_grant_selection(client, monkeypatch):
    author, reviewer, first, _, _ = prepare(client)
    item = author.get(RULES).json()["items"]
    subject_id = next(row for row in item if row["id"] == first)["expression"]["children"][0]["subject_id"]
    assert author.patch(f"/admin/academic/subjects/{subject_id}", {"status": "ARCHIVED"}).status_code == 200
    path = f"{RULES}/{first}"
    assert reviewer.post(path + "/select").status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subject_id}", {"status": "ACTIVE"}).status_code == 200

    def fail_audit(*_args, **_kwargs):
        raise RuntimeError("audit unavailable")

    monkeypatch.setattr(repository.audit, "record", fail_audit)
    with pytest.raises(RuntimeError, match="audit unavailable"):
        reviewer.post(path + "/select")
    with SessionLocal() as db:
        assert db.get(AdmissionRuleSet, uuid.UUID(first)).is_selected is False


def test_selection_endpoints_require_mfa_even_for_exempt_super_admin(client, monkeypatch):
    _, _, first, _, _ = prepare(client)
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("rule-selection-owner@example.com", roles=["super_admin"])
    issued = login(client, "rule-selection-owner@example.com")
    headers = {"Authorization": f"Bearer {issued['access_token']}"}
    path = API + f"{RULES}/{first}"
    assert client.get(path + "/selected-check", headers=headers).status_code == 403
    assert client.post(path + "/select", headers=headers).status_code == 403
    assert client.post(path + "/clear-selection", headers=headers).status_code == 403
