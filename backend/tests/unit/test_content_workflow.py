"""Exercise publication decisions independently of the persistence adapter."""

import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import pytest

from app.modules.content import service
from app.modules.content.models import Job
from app.modules.identity.errors import IdentityError
from app.modules.identity.service import RequestContext


def job(**overrides):
    values = dict(
        id=uuid.uuid4(),
        category_id=uuid.uuid4(),
        employer_id=uuid.uuid4(),
        slug="test-job",
        title="Nurse",
        location="Lagos",
        eligibility="Registered nurse",
        application_url="https://example.com/apply",
        deadline=datetime.now(UTC) + timedelta(days=2),
        publish_at=None,
        status="review",
        created_at=datetime.now(UTC),
    )
    values.update(overrides)
    return Job(**values)


def test_editor_cannot_publish_even_after_submission(monkeypatch):
    item = job(status="review")

    def authorize(db, context, permission):
        if permission != "content.edit":
            raise IdentityError(403, "Forbidden")
        return SimpleNamespace(id=uuid.uuid4())

    monkeypatch.setattr(service, "authorize", authorize)
    with pytest.raises(IdentityError) as error:
        service.transition(None, RequestContext("test"), Job, item.id, "publish")
    assert error.value.status_code == 403
    assert item.status == "review"


def test_scheduled_jobs_require_review_and_publisher(monkeypatch):
    item = job(publish_at=datetime.now(UTC) + timedelta(hours=1))
    monkeypatch.setattr(service, "authorize", lambda *args: SimpleNamespace(id=uuid.uuid4()))
    monkeypatch.setattr(service.repo, "by_id", lambda *args, **kwargs: item)
    monkeypatch.setattr(service, "revision", lambda *args: None)
    monkeypatch.setattr(service, "audit", lambda *args, **kwargs: None)
    monkeypatch.setattr(service, "persist", lambda *args: None)
    result = service.transition(None, RequestContext("test"), Job, item.id, "publish")
    assert result["status"] == "scheduled"
    with pytest.raises(IdentityError) as error:
        service.transition(None, RequestContext("test"), Job, item.id, "publish")
    assert error.value.status_code == 409


def test_expired_job_cannot_publish(monkeypatch):
    item = job(deadline=datetime.now(UTC) - timedelta(seconds=1))
    monkeypatch.setattr(service, "authorize", lambda *args: SimpleNamespace(id=uuid.uuid4()))
    monkeypatch.setattr(service.repo, "by_id", lambda *args, **kwargs: item)
    with pytest.raises(IdentityError) as error:
        service.transition(None, RequestContext("test"), Job, item.id, "publish")
    assert error.value.status_code == 409
    assert item.status == "review"


def test_scheduler_archives_expired_and_publishes_due(monkeypatch):
    due = job(status="scheduled", publish_at=datetime.now(UTC) - timedelta(minutes=2))
    expired = job(
        status="scheduled",
        publish_at=datetime.now(UTC) - timedelta(days=2),
        deadline=datetime.now(UTC) - timedelta(days=1),
    )
    records = []
    monkeypatch.setattr(service.repo, "due_jobs", lambda *args: [due, expired])
    monkeypatch.setattr(service, "revision", lambda db, obj, actor, action: records.append(action))
    monkeypatch.setattr(service, "persist", lambda *args: None)
    assert service.publish_due_jobs(None) == 2
    assert (due.status, expired.status) == ("published", "archived")
    assert records == ["scheduled_publish", "expired"]
