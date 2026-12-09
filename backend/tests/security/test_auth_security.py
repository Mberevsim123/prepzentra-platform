from __future__ import annotations

import json
import logging

from sqlalchemy import select, text

from app.core.config import settings
from app.core.logging import JsonFormatter, get_logger, redact
from app.modules.identity.models import Session as UserSession
from tests.db import SessionLocal
from tests.helpers import API, PASSWORD, create_user, make_customer


def test_rate_limit_login(client):
    create_user("rl@example.com")
    codes = [client.post(API + "/auth/login", json={"email": "rl@example.com", "password": "bad-password-x"}).status_code
             for _ in range(12)]
    assert 429 in codes
    r = client.post(API + "/auth/login", json={"email": "rl@example.com", "password": "bad-password-x"})
    assert r.status_code == 429 and "retry-after" in r.headers


def test_account_lockout_after_repeated_failures(client, db):
    settings.RATE_LIMIT_ENABLED = False
    try:
        create_user("lock@example.com")
        for _ in range(10):
            client.post(API + "/auth/login", json={"email": "lock@example.com", "password": "bad-password-x"})
        r = client.post(API + "/auth/login", json={"email": "lock@example.com", "password": PASSWORD})
        assert r.status_code == 401 and r.json()["error"]["code"] == "ACCOUNT_LOCKED"
    finally:
        settings.RATE_LIMIT_ENABLED = True


def test_session_token_stored_hashed(client):
    c = make_customer(client)
    with SessionLocal() as db:
        hashes = db.scalars(select(UserSession.token_hash)).all()
    assert c.token not in hashes and all(len(h) == 64 for h in hashes)


def test_cookie_session_requires_csrf_and_origin(client):
    email = "cookie@example.com"
    create_user(email)
    r = client.post(API + "/auth/login", json={"email": email, "password": PASSWORD})
    assert r.status_code == 200
    assert r.json()["access_token"] is None
    set_cookie = r.headers["set-cookie"].lower()
    assert "httponly" in set_cookie and "samesite=lax" in set_cookie
    csrf = r.json()["csrf_token"]
    # GET works with cookie only
    assert client.get(API + "/me").status_code == 200
    # unsafe method without CSRF token is rejected
    r = client.patch(API + "/me", json={"full_name": "X"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "CSRF_FAILED"
    # wrong origin rejected
    r = client.patch(API + "/me", json={"full_name": "X"}, headers={"X-CSRF-Token": csrf, "Origin": "https://evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_REJECTED"
    r = client.patch(API + "/me", json={"full_name": "X"}, headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"})
    assert r.status_code == 200


def test_login_rejects_foreign_origin(client):
    create_user("o@example.com")
    r = client.post(API + "/auth/login", json={"email": "o@example.com", "password": PASSWORD},
                    headers={"Origin": "https://attacker.example"})
    assert r.status_code == 403


def test_security_headers(client):
    r = client.get(API + "/me")
    assert r.status_code == 401
    assert r.headers["x-content-type-options"] == "nosniff"
    assert r.headers["x-frame-options"] == "DENY"
    assert r.headers["cache-control"] == "no-store"
    assert r.json()["error"]["correlation_id"] == r.headers["x-request-id"]


def test_body_too_large(client):
    r = client.post(API + "/auth/login", content=b"x" * (settings.MAX_REQUEST_BYTES + 10),
                    headers={"Content-Type": "application/json"})
    assert r.status_code == 413


def test_log_redaction(capsys):
    assert redact({"password": "p", "nested": {"session_token": "t"}, "ok": 1}) == {
        "password": "[REDACTED]", "nested": {"session_token": "[REDACTED]"}, "ok": 1}
    assert "[REDACTED]" in redact("key sk_live_abcdef123 and card 4084084084084081")
    rec = logging.LogRecord("x", logging.INFO, __file__, 1, "login", None, None)
    rec.fields = {"authorization": "Bearer abc.def", "email": "a@b.c"}
    out = json.loads(JsonFormatter().format(rec))
    assert out["authorization"] == "[REDACTED]" and out["service"] == "prepzendra-backend"
    get_logger("t").info("evt", password="secret")


def test_audit_append_only(client):
    make_customer(client)
    with SessionLocal() as db:
        try:
            db.execute(text("UPDATE audit_events SET outcome='TAMPERED'"))
            db.commit()
            raise AssertionError("update should fail")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "append-only" in str(exc)
        try:
            db.execute(text("DELETE FROM audit_events"))
            db.commit()
            raise AssertionError("delete should fail")
        except Exception as exc:  # noqa: BLE001
            db.rollback()
            assert "append-only" in str(exc)


def test_internal_errors_hidden(client, monkeypatch):
    from app.modules.identity import service

    async def boom(*a, **k):
        raise RuntimeError("database password=hunter2 leaked")

    monkeypatch.setattr(service, "request_password_reset", boom)
    c = client.__class__(client.app, raise_server_exceptions=False)
    r = c.post(API + "/auth/password/reset-request", json={"email": "a@example.com"})
    assert r.status_code == 500
    assert "hunter2" not in r.text and r.json()["error"]["code"] == "INTERNAL_ERROR"


def test_unverified_customer_can_login_but_not_privileged(client):
    c = make_customer(client, verified=False)
    assert c.get("/me").json()["status"] == "PENDING_VERIFICATION"
    assert c.get("/admin/users").status_code == 403


def test_same_origin_docs_page_can_register_but_foreign_origin_cannot(client):
    """Swagger UI opened at the API's own address (any host alias) is same-origin; other sites are rejected."""
    body = {"email": "docs@example.com", "password": PASSWORD, "accept_terms": True}  # region/state optional
    r = client.post(API + "/auth/register", json=body, headers={"Origin": "http://testserver"})
    assert r.status_code == 201, r.text
    r = client.post(API + "/auth/register", json={**body, "email": "x@example.com"},
                    headers={"Origin": "http://testserver.evil.example"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "ORIGIN_REJECTED"
