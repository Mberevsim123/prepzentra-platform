from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

from sqlalchemy import event

from app.core.config import settings
from app.core.database import SessionLocal as AsyncSessionLocal
from app.core.database import engine
from app.core.time import utcnow
from app.modules.academic import service
from app.modules.academic.models import (
    AcademicInstitution,
    AdmissionRequirement,
    Examination,
    ProgrammeOffering,
    SubjectCombination,
    SubjectCombinationMember,
)
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE, make_payload
from tests.integration.test_academic_subjects import put_link
from tests.integration.test_admission_requirements import REQUIREMENTS
from tests.integration.test_combination_examinations import LINKS, setup_link
from tests.integration.test_requirement_selection import add_evidence


def setup_check(client):
    author = make_staff(client, ["publisher"])
    approver = make_staff(client, ["publisher"])
    reviewer = make_staff(client, ["administrator"])
    combination, data = setup_link(author, approver)
    result = author.post(LINKS, data)
    assert result.status_code == 201, result.text
    link_id = result.json()["id"]
    assert approver.post(f"{LINKS}/{link_id}/approve").status_code == 200
    req_id = combination["requirement_id"]
    req_evidence = add_evidence(author, reviewer, req_id)
    assert reviewer.post(f"{REQUIREMENTS}/{req_id}/select").status_code == 200
    link_evidence = author.post(
        EVIDENCE, {**make_payload(link_id, key="combination_examination_id"), "territory": "NG"}
    )
    assert link_evidence.status_code == 201, link_evidence.text
    link_evidence = link_evidence.json()
    assert reviewer.post(f"{EVIDENCE}/{link_evidence['id']}/attest").status_code == 200
    with SessionLocal() as db:
        requirement = db.get(AdmissionRequirement, uuid.UUID(req_id))
        offering = db.get(ProgrammeOffering, requirement.offering_id)
        institution = db.get(AcademicInstitution, offering.institution_id)
        exam = db.get(Examination, uuid.UUID(data["examination_id"]))
        country_id, body_id, institution_id = institution.country_id, exam.body_id, institution.id
    assoc = f"/admin/academic/examination-bodies/{body_id}/countries/{country_id}"
    assert author.put(assoc, {"status": "ACTIVE"}).status_code == 200
    return (
        author,
        approver,
        reviewer,
        combination,
        data,
        link_id,
        req_evidence,
        link_evidence,
        assoc,
        institution_id,
    )


def test_current_check_and_dependencies(client, monkeypatch):
    author, approver, reviewer, combo, data, link_id, req_ev, link_ev, assoc, institution_id = setup_check(
        client
    )
    path = f"{LINKS}/{link_id}/current-check"
    result = reviewer.get(path)
    assert result.status_code == 200, result.text
    assert result.json()["requirement_evidence_id"] == req_ev["id"]
    assert result.json()["link_evidence_id"] == link_ev["id"]
    for route, identifier in (("institutions", institution_id), ("examinations", data["examination_id"])):
        assert (
            author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ARCHIVED"}).status_code == 200
        )
        assert reviewer.get(path).status_code == 409
        assert author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ACTIVE"}).status_code == 200
    assert author.put(assoc, {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.get(path).status_code == 409
    assert author.put(assoc, {"status": "ACTIVE"}).status_code == 200
    body_id = assoc.split("/")[-3]
    assert (
        author.patch(f"/admin/academic/examination-bodies/{body_id}", {"status": "ARCHIVED"}).status_code
        == 200
    )
    assert reviewer.get(path).status_code == 409
    assert (
        author.patch(f"/admin/academic/examination-bodies/{body_id}", {"status": "ACTIVE"}).status_code == 200
    )
    subject = combo["required_subject_ids"][0]
    assert put_link(author, data["examination_id"], subject, "ARCHIVED").status_code == 200
    assert reviewer.get(path).status_code == 409
    assert put_link(author, data["examination_id"], subject, "ACTIVE").status_code == 200
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ARCHIVED"}).status_code == 200
    assert reviewer.get(path).status_code == 409
    assert author.patch(f"/admin/academic/subjects/{subject}", {"status": "ACTIVE"}).status_code == 200
    with SessionLocal() as db:
        member = db.get(SubjectCombinationMember, (uuid.UUID(data["combination_id"]), uuid.UUID(subject)))
        member.role = "OPTIONAL"
        db.commit()
    assert reviewer.get(path).status_code == 409
    with SessionLocal() as db:
        db.get(
            SubjectCombinationMember, (uuid.UUID(data["combination_id"]), uuid.UUID(subject))
        ).role = "REQUIRED"
        db.commit()
    assert reviewer.get(path).status_code == 200
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/clear-selection").status_code == 200
    assert reviewer.get(path).status_code == 409
    assert reviewer.post(f"{REQUIREMENTS}/{combo['requirement_id']}/select").status_code == 200
    original = service.utcnow
    now = utcnow()
    times = iter([now] * 6 + [now + timedelta(days=60)])
    monkeypatch.setattr(service, "utcnow", lambda: next(times))
    assert reviewer.get(path).status_code == 409
    monkeypatch.setattr(service, "utcnow", lambda: utcnow() + timedelta(days=60))
    assert reviewer.get(path).status_code == 409
    monkeypatch.setattr(service, "utcnow", original)
    assert reviewer.post(f"{EVIDENCE}/{link_ev['id']}/withdraw").status_code == 200
    assert reviewer.get(path).status_code == 409
    assert approver.post(f"{LINKS}/{link_id}/archive").status_code == 200
    assert reviewer.get(path).status_code == 409


def test_legacy_snapshot_and_draft_link_fail_closed(client):
    author, approver, reviewer, combo, data, _, _, _, _, _ = setup_check(client)
    legacy = author.post("/admin/academic/subject-combinations", {**combo, "code": "LEGACY"})
    assert legacy.status_code == 201, legacy.text
    legacy_id = legacy.json()["id"]
    with SessionLocal() as db:
        row = db.get(SubjectCombination, uuid.UUID(legacy_id))
        row.status, row.reviewed_by, row.reviewed_at = "APPROVED", approver.user_id, utcnow()
        db.commit()
    link = author.post(LINKS, {**data, "combination_id": legacy_id})
    assert link.status_code == 201, link.text
    path = f"{LINKS}/{link.json()['id']}/current-check"
    assert reviewer.get(path).status_code == 409
    assert approver.post(f"{LINKS}/{link.json()['id']}/approve").status_code == 200
    assert reviewer.get(path).status_code == 409


def test_permissions_and_evidence_scope(client, monkeypatch):
    author, _, reviewer, combo, data, link_id, req_ev, link_ev, _, _ = setup_check(client)
    path = f"{LINKS}/{link_id}/current-check"
    assert client.get(API + path).status_code == 401
    assert make_customer(client).get(path).status_code == 403
    assert make_staff(client, ["editor"]).get(path).status_code == 403
    create_user("check-combo-no-mfa@example.com", roles=["administrator"])
    token = login(client, "check-combo-no-mfa@example.com")["access_token"]
    assert client.get(API + path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("check-combo-owner@example.com", roles=["super_admin"])
    token = login(client, "check-combo-owner@example.com")["access_token"]
    assert client.get(API + path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert reviewer.get(f"{LINKS}/{uuid.uuid4()}/current-check").status_code == 404
    assert client.get(API + f"/academic/combination-examinations/{link_id}/current-check").status_code == 404
    assert reviewer.post(f"{EVIDENCE}/{req_ev['id']}/withdraw").status_code == 200
    assert reviewer.get(path).status_code == 409
    add_evidence(author, reviewer, combo["requirement_id"])
    assert reviewer.get(path).status_code == 200
    assert reviewer.post(f"{EVIDENCE}/{link_ev['id']}/withdraw").status_code == 200
    for field in ({"territory": "GH"}, {"territory": "NG", "permitted_use": "DISTRIBUTE"}):
        item = author.post(
            EVIDENCE, {**make_payload(link_id, key="combination_examination_id"), **field}
        ).json()
        assert reviewer.post(f"{EVIDENCE}/{item['id']}/attest").status_code == 200
    future = utcnow() + timedelta(days=1)
    item = author.post(
        EVIDENCE,
        {
            **make_payload(link_id, key="combination_examination_id"),
            "territory": "NG",
            "valid_from": future.isoformat(),
            "valid_until": (future + timedelta(days=1)).isoformat(),
        },
    ).json()
    assert reviewer.post(f"{EVIDENCE}/{item['id']}/attest").status_code == 200
    assert reviewer.get(path).status_code == 409
    statements = []

    def record(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        assert reviewer.get(path).status_code == 409
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    assert len(statements) <= 25


def test_query_count_is_independent_of_subject_count(client):
    author, approver, reviewer, combo, data, first_id, _, _, _, _ = setup_check(client)
    for n in range(6):
        response = author.post("/admin/academic/subjects", {"code": f"EXTRA-{n}", "name": f"Extra {n}"})
        assert response.status_code == 201
        subject = response.json()["id"]
        combo["required_subject_ids"].append(subject)
        assert put_link(author, data["examination_id"], subject, "ACTIVE").status_code == 200
    created = author.post("/admin/academic/subject-combinations", {**combo, "code": "TEN"})
    assert created.status_code == 201, created.text
    cid = created.json()["id"]
    assert approver.post(f"/admin/academic/subject-combinations/{cid}/approve").status_code == 200
    link = author.post(LINKS, {**data, "combination_id": cid})
    assert link.status_code == 201, link.text
    second_id = link.json()["id"]
    assert approver.post(f"{LINKS}/{second_id}/approve").status_code == 200
    evidence = author.post(
        EVIDENCE, {**make_payload(second_id, key="combination_examination_id"), "territory": "NG"}
    )
    assert evidence.status_code == 201
    assert reviewer.post(f"{EVIDENCE}/{evidence.json()['id']}/attest").status_code == 200

    def measure(link_id):
        statements = []

        def record(_conn, _cursor, statement, _parameters, _context, _executemany):
            if statement.lstrip().upper().startswith("SELECT"):
                statements.append(statement)

        event.listen(engine.sync_engine, "before_cursor_execute", record)
        try:
            response = reviewer.get(f"{LINKS}/{link_id}/current-check")
        finally:
            event.remove(engine.sync_engine, "before_cursor_execute", record)
        assert response.status_code == 200, response.text
        return len(statements)

    assert measure(first_id) == measure(second_id)


def test_guard_blocks_concurrent_subject_and_evidence_updates(client):
    author, _, reviewer, combo, data, link_id, _, link_ev, _, _ = setup_check(client)

    async def hold(action):
        started, done = Event(), Event()

        def run_action():
            started.set()
            try:
                return action()
            finally:
                done.set()

        async with AsyncSessionLocal() as db:
            await service.academic_revalidation_service.current_combination(db, uuid.UUID(link_id))
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(run_action)
                assert started.wait(5)
                try:
                    assert not done.wait(0.2)
                finally:
                    await db.rollback()
                assert result.result(timeout=10).status_code == 200

    subject = combo["required_subject_ids"][0]
    asyncio.run(hold(lambda: put_link(author, data["examination_id"], subject, "ARCHIVED")))
    assert put_link(author, data["examination_id"], subject, "ACTIVE").status_code == 200
    asyncio.run(hold(lambda: reviewer.post(f"{EVIDENCE}/{link_ev['id']}/withdraw")))
    assert reviewer.get(f"{LINKS}/{link_id}/current-check").status_code == 409
