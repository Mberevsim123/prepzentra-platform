"""Exercise file publication gates through HTTP and real PostgreSQL."""
import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select

from app.core.database import SessionLocal
from app.core.security import hash_token, new_token
from app.modules.identity.models import Role, Session, User, UserRole

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql") or not os.getenv("REDIS_URL"),
    reason="Requires PostgreSQL and Redis",
)
ORIGIN = "http://localhost:3000"


def role_session(role_name):
    token, csrf = new_token(), new_token()
    with SessionLocal.begin() as db:
        role = db.scalar(select(Role).where(Role.name == role_name))
        assert role is not None
        user = User(
            email=f"file-flow-{uuid.uuid4()}@example.com",
            password_hash="unused",
            status="active",
            verified_at=datetime.now(UTC),
        )
        db.add(user)
        db.flush()
        db.add(UserRole(user_id=user.id, role_id=role.id))
        db.add(Session(user_id=user.id, token_hash=hash_token(token), csrf_hash=hash_token(csrf),
                       expires_at=datetime.now(UTC) + timedelta(hours=1), mfa_verified=True))
    return token, csrf


def test_file_intake_retry_scan_and_publication(monkeypatch, tmp_path):
    from app.main import app
    from app.modules.catalogue.files import service

    redis = Redis.from_url(os.environ["REDIS_URL"])
    redis.delete("rate:api:testclient", "rate:auth:testclient")
    editor_token, editor_csrf = role_session("editor")
    publisher_token, publisher_csrf = role_session("publisher")
    editor_headers = {"Origin": ORIGIN, "X-CSRF-Token": editor_csrf}
    publisher_headers = {"Origin": ORIGIN, "X-CSRF-Token": publisher_csrf}
    monkeypatch.setenv("PREPZENTRA_QUARANTINE_DIR", str(tmp_path))
    monkeypatch.delenv("PREPZENTRA_CLAMAV_SOCKET", raising=False)
    suffix = uuid.uuid4().hex
    with TestClient(app) as editor, TestClient(app) as publisher:
        editor.cookies.set("pz_session", editor_token)
        publisher.cookies.set("pz_session", publisher_token)
        category = editor.post("/api/v1/admin/categories", headers=editor_headers,
                               json={"name": "Files", "slug": f"files-{suffix}"})
        assert category.status_code == 201, category.text
        product = editor.post("/api/v1/admin/products", headers=editor_headers,
                              json={"category_id": category.json()["id"], "title": "PDF",
                                    "slug": f"pdf-{suffix}", "price_kobo": 100})
        assert product.status_code == 201, product.text
        product_id = product.json()["id"]
        upload_url = f"/api/v1/admin/files/uploads?product_id={product_id}"
        pdf_headers = {**editor_headers, "Content-Type": "application/pdf"}
        assert editor.post(upload_url, headers=pdf_headers, content=b"bad file").status_code == 422
        assert publisher.post(upload_url, headers={**publisher_headers, "Content-Type": "application/pdf"},
                              content=b"%PDF-test").status_code == 403
        uploaded = editor.post(upload_url, headers=pdf_headers, content=b"%PDF-test")
        assert uploaded.status_code == 202, uploaded.text
        file_id = uploaded.json()["id"]
        assert uploaded.json()["scan_status"] == "pending"
        rights = publisher.post(f"/api/v1/admin/products/{product_id}/rights", headers=publisher_headers,
                                json={"status": "licensed", "evidence_reference": "test-license"})
        assert rights.status_code == 201, rights.text
        assert editor.post(f"/api/v1/admin/products/{product_id}/submit", headers=editor_headers).status_code == 200
        assert editor.post(f"/api/v1/admin/products/{product_id}/publish", headers=editor_headers).status_code == 403
        assert publisher.post(f"/api/v1/admin/products/{product_id}/publish", headers=publisher_headers).status_code == 409
        assert editor.post(f"/api/v1/admin/products/{product_id}/draft", headers=editor_headers).status_code == 200
        with SessionLocal() as db:
            assert service.process_quarantined_file(uuid.UUID(file_id), db) == "failed"
        retry_url = f"/api/v1/admin/files/{file_id}/retry"
        assert editor.post(retry_url, headers={"Origin": ORIGIN}).status_code == 403
        assert editor.post(retry_url, headers=editor_headers).status_code == 202
        monkeypatch.setattr(service.clamav, "scan", lambda *args: "infected")
        with SessionLocal() as db:
            assert service.process_quarantined_file(uuid.UUID(file_id), db) == "infected"
        assert editor.post(retry_url, headers=editor_headers).status_code == 409
        second = editor.post(upload_url, headers=pdf_headers, content=b"%PDF-test-2")
        assert second.status_code == 202, second.text
        monkeypatch.setattr(service.clamav, "scan", lambda *args: "clean")
        monkeypatch.setattr(service.sanitizer, "sanitize", lambda data, *args: b"%PDF-sanitized")
        with SessionLocal() as db:
            assert service.process_quarantined_file(uuid.UUID(second.json()["id"]), db) == "clean"
        assert editor.post(f"/api/v1/admin/products/{product_id}/submit", headers=editor_headers).status_code == 200
        assert publisher.post(f"/api/v1/admin/products/{product_id}/publish", headers=publisher_headers).status_code == 200
        assert editor.get(f"/api/v1/products/pdf-{suffix}").status_code == 200
        revoke = publisher.post(f"/api/v1/admin/products/{product_id}/rights", headers=publisher_headers,
                                json={"status": "revoked", "evidence_reference": "test-revocation"})
        assert revoke.status_code == 201
        assert editor.get(f"/api/v1/products/pdf-{suffix}").status_code == 404
    redis.close()
