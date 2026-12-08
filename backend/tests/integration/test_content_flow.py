"""Content authorization and public visibility against PostgreSQL and Redis."""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_token
from app.modules.catalogue.models import Category, Employer
from app.modules.content.models import Job
from app.modules.content.service import publish_due_jobs
from app.modules.identity.models import Permission, Role, RolePermission, Session, User, UserRole

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql") or not os.getenv("REDIS_URL"),
    reason="Requires PostgreSQL and Redis",
)
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture
def content_clients():
    from app.main import app

    token_data = []
    with SessionLocal.begin() as db:
        category = Category(name="Nursing", slug=f"nursing-{uuid.uuid4()}")
        employer = Employer(name="Hospital", slug=f"hospital-{uuid.uuid4()}", description="")
        db.add_all([category, employer])
        db.flush()
        category_id, employer_id = category.id, employer.id
        for granted in (("content.edit",), ("content.publish",)):
            user = User(
                email=f"{uuid.uuid4()}@example.com",
                password_hash="unused",
                status="active",
                verified_at=datetime.now(UTC),
            )
            role = Role(name=f"test-content-{uuid.uuid4()}")
            db.add_all([user, role])
            db.flush()
            db.add(UserRole(user_id=user.id, role_id=role.id))
            for name in granted:
                permission = db.scalar(select(Permission).where(Permission.name == name))
                if not permission:
                    permission = Permission(name=name)
                    db.add(permission)
                    db.flush()
                db.add(RolePermission(role_id=role.id, permission_id=permission.id))
            token, csrf = str(uuid.uuid4()), str(uuid.uuid4())
            db.add(
                Session(
                    user_id=user.id,
                    token_hash=hash_token(token),
                    csrf_hash=hash_token(csrf),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                    mfa_verified=True,
                )
            )
            token_data.append((token, csrf))
    redis = Redis.from_url(os.environ["REDIS_URL"])
    redis.delete("rate:api:testclient")
    with TestClient(app) as editor, TestClient(app) as publisher, TestClient(app) as public:
        for client, (token, _) in zip((editor, publisher), token_data, strict=True):
            client.cookies.set("pz_session", token)
        yield (
            editor,
            publisher,
            public,
            token_data[0][1],
            token_data[1][1],
            category_id,
            employer_id,
        )
    redis.close()


def test_content_publishing_visibility_and_deadlines(content_clients):
    editor, publisher, public, editor_csrf, publisher_csrf, category_id, employer_id = (
        content_clients
    )
    editor_headers = {**ORIGIN, "X-CSRF-Token": editor_csrf}
    publisher_headers = {**ORIGIN, "X-CSRF-Token": publisher_csrf}
    unique = uuid.uuid4().hex
    word = f"nurse{unique}"
    job_data = {
        "category_id": str(category_id),
        "employer_id": str(employer_id),
        "slug": f"job-{unique}",
        "title": f"{word} Job",
        "location": "Lagos",
        "eligibility": "Licensed nurse",
        "application_url": "https://example.com/apply",
        "deadline": (datetime.now(UTC) + timedelta(days=2)).isoformat(),
        "publish_at": (datetime.now(UTC) + timedelta(hours=1)).isoformat(),
    }
    response = editor.post("/api/v1/admin/jobs", headers=editor_headers, json=job_data)
    assert response.status_code == 201, response.text
    job_id = response.json()["id"]
    assert publisher.get(f"/api/v1/admin/jobs/{job_id}").status_code == 200
    assert publisher.get("/api/v1/admin/jobs").status_code == 200
    assert (
        publisher.put(
            f"/api/v1/admin/jobs/{job_id}", headers=publisher_headers, json=job_data
        ).status_code
        == 403
    )
    page_data = {"slug": f"page-{unique}", "title": f"{word} Page", "body": "Information"}
    response = editor.post("/api/v1/admin/pages", headers=editor_headers, json=page_data)
    assert response.status_code == 201, response.text
    page_id = response.json()["id"]
    assert publisher.get(f"/api/v1/admin/pages/{page_id}").status_code == 200
    assert publisher.get("/api/v1/admin/pages").status_code == 200
    assert (
        publisher.put(
            f"/api/v1/admin/pages/{page_id}", headers=publisher_headers, json=page_data
        ).status_code
        == 403
    )
    assert public.get(f"/api/v1/jobs/{job_data['slug']}").status_code == 404
    assert public.get(f"/api/v1/pages/{page_data['slug']}").status_code == 404
    assert public.get("/api/v1/search", params={"q": word}).json()["items"] == []
    for kind, item_id in (("jobs", job_id), ("pages", page_id)):
        url = f"/api/v1/admin/{kind}/{item_id}/workflow"
        assert (
            editor.post(url, headers=editor_headers, json={"action": "submit"}).status_code == 200
        )
        assert (
            editor.post(url, headers=editor_headers, json={"action": "publish"}).status_code == 403
        )
        response = publisher.post(url, headers=publisher_headers, json={"action": "publish"})
        assert response.status_code == 200, response.text
    assert public.get(f"/api/v1/pages/{page_data['slug']}").status_code == 200
    assert public.get(f"/api/v1/jobs/{job_data['slug']}").status_code == 404
    items = public.get("/api/v1/search", params={"q": word}).json()["items"]
    assert {x["type"] for x in items} == {"page"}
    with SessionLocal.begin() as db:
        db.get(Job, uuid.UUID(job_id)).publish_at = datetime.now(UTC) - timedelta(minutes=1)
    with SessionLocal() as db:
        assert publish_due_jobs(db) >= 1
    assert public.get(f"/api/v1/jobs/{job_data['slug']}").status_code == 200
    items = public.get("/api/v1/search", params={"q": word}).json()["items"]
    assert {x["type"] for x in items} == {"page", "job"}
    with SessionLocal.begin() as db:
        db.get(Job, uuid.UUID(job_id)).deadline = datetime.now(UTC) - timedelta(seconds=1)
    assert public.get(f"/api/v1/jobs/{job_data['slug']}").status_code == 404
    assert all(
        x["type"] != "job" for x in public.get("/api/v1/search", params={"q": word}).json()["items"]
    )
    assert public.get("/api/v1/admin/jobs").status_code == 401
