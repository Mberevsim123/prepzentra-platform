from __future__ import annotations

import asyncio
import uuid
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from app.core.exceptions import BadRequest, Conflict, Forbidden
from app.core.time import utcnow
from app.modules.academic import service as academic_service_module
from app.modules.academic.service import (
    AcademicEvidenceService,
    AcademicRevalidationService,
    AdmissionRequirementService,
    AdmissionRuleSetService,
)


def test_evidence_service_refuses_self_review_without_saving():
    actor_id = uuid.uuid4()
    item = SimpleNamespace(status="DRAFT", created_by=actor_id, valid_until=utcnow() + timedelta(days=1))
    repo = SimpleNamespace(lock=AsyncMock(return_value=item), save_review=AsyncMock())
    service = AcademicEvidenceService(repo)
    db = object()

    with pytest.raises(Forbidden):
        asyncio.run(service.transition(db, uuid.uuid4(), actor_id, withdraw=False))

    repo.lock.assert_awaited_once()
    repo.save_review.assert_not_awaited()
    assert item.status == "DRAFT"


def test_rule_review_refuses_self_review_before_locking_dependencies():
    actor_id = uuid.uuid4()
    item = SimpleNamespace(status="DRAFT", created_by=actor_id)
    repo = SimpleNamespace(
        lock=AsyncMock(return_value=item),
        lock_subjects=AsyncMock(),
        save_review=AsyncMock(),
    )
    revalidation = SimpleNamespace(selected_requirement=AsyncMock())
    service = AdmissionRuleSetService(repo, revalidation)

    with pytest.raises(Forbidden):
        asyncio.run(service.transition(object(), uuid.uuid4(), actor_id, archive=False))

    revalidation.selected_requirement.assert_not_awaited()
    repo.lock_subjects.assert_not_awaited()
    repo.save_review.assert_not_awaited()
    assert item.status == "DRAFT"


def test_evidence_is_rechecked_after_waiting_for_its_lock(monkeypatch):
    now = utcnow()
    target_id = uuid.uuid4()
    evidence = SimpleNamespace(
        status="ATTESTED",
        requirement_id=target_id,
        permitted_use="REFERENCE",
        territory="NG",
        valid_from=now - timedelta(days=1),
        valid_until=now + timedelta(seconds=1),
    )
    repo = SimpleNamespace(current_evidence=AsyncMock(return_value=evidence))
    service = AcademicRevalidationService(repo)
    times = iter((now, now + timedelta(seconds=2)))
    monkeypatch.setattr(academic_service_module, "utcnow", lambda: next(times))

    with pytest.raises(Conflict):
        asyncio.run(
            service.current_evidence(
                object(),
                target_kind="REQUIREMENT",
                target_id=target_id,
                permitted_use="REFERENCE",
                territory="NG",
            )
        )

    repo.current_evidence.assert_awaited_once()


def test_invalid_evidence_scope_fails_before_database_access():
    repo = SimpleNamespace(current_evidence=AsyncMock())
    service = AcademicRevalidationService(repo)

    with pytest.raises(BadRequest):
        asyncio.run(
            service.current_evidence(
                object(),
                target_kind="INVALID",
                target_id=uuid.uuid4(),
                permitted_use="REFERENCE",
                territory="NG",
            )
        )

    repo.current_evidence.assert_not_awaited()


def test_requirement_review_refuses_self_review_before_locking_offering():
    actor_id = uuid.uuid4()
    item = SimpleNamespace(status="DRAFT", created_by=actor_id)
    repo = SimpleNamespace(
        lock=AsyncMock(return_value=item), lock_offering=AsyncMock(), save_review=AsyncMock()
    )
    service = AdmissionRequirementService(repo)

    with pytest.raises(Forbidden):
        asyncio.run(service.transition(object(), uuid.uuid4(), actor_id, archive=False))

    repo.lock_offering.assert_not_awaited()
    repo.save_review.assert_not_awaited()
    assert item.status == "DRAFT"
