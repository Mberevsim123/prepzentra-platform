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
from app.modules.academic.models import AdmissionRequirement
from tests.db import SessionLocal
from tests.helpers import API, create_user, login, make_customer, make_staff
from tests.integration.test_academic_evidence import EVIDENCE
from tests.integration.test_combination_examinations import LINKS
from tests.integration.test_combination_revalidation import setup_check


def prepare(client):
    author, _, reviewer, combo, data, link_id, _, link_ev, _, _ = setup_check(client)
    with SessionLocal() as db:
        req = db.get(AdmissionRequirement, uuid.UUID(combo["requirement_id"]))
        scope = {
            "offering_id": str(req.offering_id),
            "cycle": req.cycle,
            "entry_route": req.entry_route,
            "examination_id": data["examination_id"],
        }
    return author, reviewer, link_id, link_ev, scope


def test_exact_scope_and_stale_data(client, monkeypatch):
    author, reviewer, link_id, link_ev, scope = prepare(client)
    path = f"{LINKS}/{link_id}/selected-scope-check"
    assert reviewer.get(path, params=scope).status_code == 409
    assert reviewer.post(f"{LINKS}/{link_id}/select").status_code == 200
    result = reviewer.get(path, params=scope)
    assert result.status_code == 200, result.text
    assert result.json()["link_id"] == link_id
    for field, value in (
        ("offering_id", str(uuid.uuid4())),
        ("cycle", "2027-2028"),
        ("entry_route", "DIRECT"),
        ("examination_id", str(uuid.uuid4())),
    ):
        assert reviewer.get(path, params={**scope, field: value}).status_code == 409
    assert reviewer.get(path, params={**scope, "cycle": ""}).status_code == 422
    original = service.utcnow
    now = utcnow()
    times = iter([now] * 7 + [now + timedelta(days=60)])
    monkeypatch.setattr(service, "utcnow", lambda: next(times))
    assert reviewer.get(path, params=scope).status_code == 409
    monkeypatch.setattr(service, "utcnow", lambda: utcnow() + timedelta(days=60))
    assert reviewer.get(path, params=scope).status_code == 409
    monkeypatch.setattr(service, "utcnow", original)
    assert reviewer.post(f"{EVIDENCE}/{link_ev['id']}/withdraw").status_code == 200
    assert reviewer.get(path, params=scope).status_code == 409
    assert reviewer.post(f"{LINKS}/{link_id}/clear-selection").status_code == 200
    assert reviewer.get(path, params=scope).status_code == 409


def test_scope_check_access_and_query_bound(client, monkeypatch):
    author, reviewer, link_id, _, scope = prepare(client)
    assert reviewer.post(f"{LINKS}/{link_id}/select").status_code == 200
    path = f"{LINKS}/{link_id}/selected-scope-check"
    assert client.get(API + path, params=scope).status_code == 401
    assert make_customer(client).get(path, params=scope).status_code == 403
    assert make_staff(client, ["editor"]).get(path, params=scope).status_code == 403
    create_user("scope-check-no-mfa@example.com", roles=["administrator"])
    token = login(client, "scope-check-no-mfa@example.com")["access_token"]
    assert (
        client.get(API + path, params=scope, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    )
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", True)
    create_user("scope-check-owner@example.com", roles=["super_admin"])
    token = login(client, "scope-check-owner@example.com")["access_token"]
    assert (
        client.get(API + path, params=scope, headers={"Authorization": f"Bearer {token}"}).status_code == 403
    )
    assert reviewer.get(f"{LINKS}/{uuid.uuid4()}/selected-scope-check", params=scope).status_code == 404
    statements = []

    def record(_conn, _cursor, statement, _parameters, _context, _executemany):
        if statement.lstrip().upper().startswith("SELECT"):
            statements.append(statement)

    event.listen(engine.sync_engine, "before_cursor_execute", record)
    try:
        assert author.get(path, params=scope).status_code == 200
    finally:
        event.remove(engine.sync_engine, "before_cursor_execute", record)
    assert len(statements) <= 30


def test_scope_guard_holds_link_lock_until_caller_finishes(client):
    _, reviewer, link_id, _, scope = prepare(client)
    assert reviewer.post(f"{LINKS}/{link_id}/select").status_code == 200

    async def hold_lock():
        started, finished = Event(), Event()

        def clear():
            started.set()
            try:
                return reviewer.post(f"{LINKS}/{link_id}/clear-selection")
            finally:
                finished.set()

        async with AsyncSessionLocal() as db:
            await service.academic_revalidation_service.selected_combination(
                db,
                uuid.UUID(link_id),
                offering_id=uuid.UUID(scope["offering_id"]),
                cycle=scope["cycle"],
                entry_route=scope["entry_route"],
                examination_id=uuid.UUID(scope["examination_id"]),
            )
            with ThreadPoolExecutor(max_workers=1) as pool:
                result = pool.submit(clear)
                assert started.wait(5)
                try:
                    assert not finished.wait(0.2)
                finally:
                    await db.rollback()
                assert result.result(timeout=10).status_code == 200

    asyncio.run(hold_lock())
    assert reviewer.get(f"{LINKS}/{link_id}/selected-scope-check", params=scope).status_code == 409
