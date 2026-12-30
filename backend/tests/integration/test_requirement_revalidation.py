from __future__ import annotations

import asyncio
import uuid
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from threading import Event

import pytest
from sqlalchemy import event

from app.core.config import settings
from app.core.database import SessionLocal as AsyncSessionLocal
from app.core.database import engine
from app.core.exceptions import Conflict
from app.core.time import utcnow
from app.modules.academic import service
from app.modules.academic.models import AcademicInstitution, AdmissionRequirement, ProgrammeOffering
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE
from tests.integration.test_admission_requirements import REQUIREMENTS
from tests.integration.test_requirement_selection import add_evidence, setup_selected_scope


def test_current_check_revalidates_evidence_and_parents(client, monkeypatch):
    author, reviewer, _, requirement = setup_selected_scope(client)
    path = f"{REQUIREMENTS}/{requirement['id']}"
    assert reviewer.get(path + "/selection-check").status_code == 409
    evidence = add_evidence(author, reviewer, requirement["id"])
    assert reviewer.post(path + "/select").status_code == 200
    result = reviewer.get(path + "/selection-check")
    assert result.status_code == 200, result.text
    assert result.json()["requirement_id"] == requirement["id"]
    assert result.json()["evidence_id"] == evidence["id"]
    with SessionLocal() as db:
        row = db.get(AdmissionRequirement, uuid.UUID(requirement["id"]))
        offering = db.get(ProgrammeOffering, row.offering_id)
        institution = db.get(AcademicInstitution, offering.institution_id)
        parents = (
            ("programme-offerings", offering.id),
            ("institutions", institution.id),
            ("countries", institution.country_id),
            ("programmes", offering.programme_id),
            ("units", offering.unit_id),
        )
    for route, identifier in parents:
        assert (
            author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ARCHIVED"}).status_code == 200
        )
        assert reviewer.get(path + "/selection-check").status_code == 409
        assert author.patch(f"/admin/academic/{route}/{identifier}", {"status": "ACTIVE"}).status_code == 200
    with SessionLocal() as db:
        offering = db.get(ProgrammeOffering, parents[0][1])
        offering.unit_id = None
        db.commit()
    assert reviewer.get(path + "/selection-check").status_code == 200
    original_clock = service.utcnow
    monkeypatch.setattr(service, "utcnow", lambda: utcnow() + timedelta(days=60))
    assert reviewer.get(path + "/selection-check").status_code == 409
    monkeypatch.setattr(service, "utcnow", original_clock)
    assert reviewer.post(f"{EVIDENCE}/{evidence['id']}/withdraw").status_code == 200
    add_evidence(author, reviewer, requirement["id"], permitted_use="DISTRIBUTE")
    add_evidence(author, reviewer, requirement["id"], territory="GH")
    future = utcnow() + timedelta(days=1)
    add_evidence(
        author,
        reviewer,
        requirement["id"],
        valid_from=future.isoformat(),
        valid_until=(future + timedelta(days=1)).isoformat(),
    )
    assert reviewer.get(path + "/selection-check").status_code == 409
    assert reviewer.post(path + "/clear-selection").status_code == 200
    assert reviewer.get(path + "/selection-check").status_code == 409


def test_check_access_and_query_count(client, monkeypatch):
    author, reviewer, _, requirement = setup_selected_scope(client)
    add_evidence(author, reviewer, requirement["id"])
    assert reviewer.post(f"{REQUIREMENTS}/{requirement['id']}/select").status_code == 200
    path = f"{REQUIREMENTS}/{requirement['id']}/selection-check"
    assert client.get(API + path).status_code == 401
    assert make_customer(client).get(path).status_code == 403
    assert make_staff(client, ["editor"]).get(path).status_code == 403
    create_user("check-no-mfa@example.com", roles=["administrator"])
    token = login(client, "check-no-mfa@example.com")["access_token"]
    assert client.get(API + path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("check-owner@example.com", roles=["super_admin"])
    token = login(client, "check-owner@example.com")["access_token"]
    assert client.get(API + path, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    assert reviewer.get(f"{REQUIREMENTS}/{uuid.uuid4()}/selection-check").status_code == 404
    assert (
        client.get(API + f"/academic/admission-requirements/{requirement['id']}/selection-check").status_code
        == 404
    )
    statements = []

    def record(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        assert author.get(path).status_code == 200
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    assert len(statements) <= 12


def test_guard_locks_evidence_and_parent_until_transaction_ends(client):
    author, reviewer, _, requirement = setup_selected_scope(client)
    evidence = add_evidence(author, reviewer, requirement["id"])
    assert reviewer.post(f"{REQUIREMENTS}/{requirement['id']}/select").status_code == 200
    with SessionLocal() as db:
        row = db.get(AdmissionRequirement, uuid.UUID(requirement["id"]))
        offering = db.get(ProgrammeOffering, row.offering_id)
        institution_id = offering.institution_id

    async def hold_lock(action):
        started, finished = Event(), Event()

        def run_action():
            started.set()
            try:
                return action()
            finally:
                finished.set()

        async with AsyncSessionLocal() as db:
            await service.academic_revalidation_service.selected_requirement(db, uuid.UUID(requirement["id"]))
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(run_action)
                assert started.wait(5)
                try:
                    assert not finished.wait(0.2)
                finally:
                    await db.rollback()
                assert result.result(timeout=10).status_code == 200

    asyncio.run(
        hold_lock(
            lambda: author.patch(f"/admin/academic/institutions/{institution_id}", {"status": "ARCHIVED"})
        )
    )
    assert (
        author.patch(f"/admin/academic/institutions/{institution_id}", {"status": "ACTIVE"}).status_code
        == 200
    )
    asyncio.run(hold_lock(lambda: reviewer.post(f"{EVIDENCE}/{evidence['id']}/withdraw")))
    assert reviewer.get(f"{REQUIREMENTS}/{requirement['id']}/selection-check").status_code == 409


def test_guard_refreshes_cached_parent_and_rechecks_clock(client, monkeypatch):
    author, reviewer, _, requirement = setup_selected_scope(client)
    add_evidence(author, reviewer, requirement["id"])
    assert reviewer.post(f"{REQUIREMENTS}/{requirement['id']}/select").status_code == 200
    with SessionLocal() as db:
        row = db.get(AdmissionRequirement, uuid.UUID(requirement["id"]))
        institution_id = db.get(ProgrammeOffering, row.offering_id).institution_id

    async def cached_parent():
        async with AsyncSessionLocal() as db:
            assert (await db.get(AcademicInstitution, institution_id)).status == "ACTIVE"
            with SessionLocal() as writer:
                writer.get(AcademicInstitution, institution_id).status = "ARCHIVED"
                writer.commit()
            with pytest.raises(Conflict):
                await service.academic_revalidation_service.selected_requirement(
                    db, uuid.UUID(requirement["id"])
                )

    asyncio.run(cached_parent())
    assert (
        author.patch(f"/admin/academic/institutions/{institution_id}", {"status": "ACTIVE"}).status_code
        == 200
    )
    now = utcnow()
    times = iter((now, now, now, now + timedelta(days=60)))
    monkeypatch.setattr(service, "utcnow", lambda: next(times))
    assert reviewer.get(f"{REQUIREMENTS}/{requirement['id']}/selection-check").status_code == 409
