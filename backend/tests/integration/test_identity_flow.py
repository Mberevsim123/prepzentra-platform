import os
import uuid
from datetime import UTC, datetime, timedelta

import pyotp
import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select

from app.core.database import SessionLocal
from app.modules.identity.models import ResetToken, User, VerificationToken

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql") or not os.getenv("REDIS_URL"),
    reason="Requires PostgreSQL and Redis",
)
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture
def client(monkeypatch):
    from app.main import app
    from app.modules.identity import service

    sent = []
    monkeypatch.setattr(
        service,
        "send_token",
        lambda address, purpose, token: sent.append((address, purpose, token)),
    )
    redis = Redis.from_url(os.environ["REDIS_URL"])
    redis.delete("rate:auth:testclient", "rate:api:testclient")
    with TestClient(app) as c:
        yield c, sent
    redis.close()


def signup(c, sent):
    email = f"{uuid.uuid4()}@example.com"
    r = c.post(
        "/api/v1/auth/register",
        headers=ORIGIN,
        json={"email": email, "password": "safe-password-123", "region": "South West"},
    )
    assert r.status_code == 202
    token = sent[-1][2]
    assert (
        c.post("/api/v1/auth/verify-email", headers=ORIGIN, json={"token": token}).status_code
        == 200
    )
    assert (
        c.post("/api/v1/auth/verify-email", headers=ORIGIN, json={"token": token}).status_code
        == 400
    )
    return email


def login(c, email, password="safe-password-123", otp=None):
    return c.post(
        "/api/v1/auth/login",
        headers=ORIGIN,
        json={"email": email, "password": password, "otp": otp},
    )


def csrf(c):
    return {**ORIGIN, "X-CSRF-Token": c.cookies.get("pz_csrf")}


def test_account_lifecycle_and_csrf(client):
    c, sent = client
    email = signup(c, sent)
    assert login(c, email).status_code == 200
    assert c.get("/api/v1/me").json()["email"] == email
    assert c.patch("/api/v1/me", headers=ORIGIN, json={"region": "North"}).status_code == 403
    assert (
        c.patch("/api/v1/me", headers=csrf(c), json={"phone_number": "+2348012345678"}).status_code
        == 200
    )
    assert c.get("/api/v1/me").json()["phone_number"] == "+2348012345678"
    assert c.post("/api/v1/auth/logout", headers=csrf(c)).status_code == 200
    assert c.get("/api/v1/me").status_code == 401
    assert (
        c.post(
            "/api/v1/auth/password/reset-request", headers=ORIGIN, json={"email": email}
        ).status_code
        == 202
    )
    token = sent[-1][2]
    assert (
        c.post(
            "/api/v1/auth/password/reset",
            headers=ORIGIN,
            json={"token": token, "password": "new-password-123"},
        ).status_code
        == 200
    )
    assert (
        c.post(
            "/api/v1/auth/password/reset",
            headers=ORIGIN,
            json={"token": token, "password": "new-password-123"},
        ).status_code
        == 400
    )
    assert login(c, email, "new-password-123").status_code == 200


def test_expired_token_rejected_and_cross_account_isolation(client):
    c, sent = client
    first = f"{uuid.uuid4()}@example.com"
    assert (
        c.post(
            "/api/v1/auth/register",
            headers=ORIGIN,
            json={"email": first, "password": "safe-password-123"},
        ).status_code
        == 202
    )
    token = sent[-1][2]
    with SessionLocal.begin() as db:
        from app.core.security import hash_token

        row = db.scalar(
            select(VerificationToken).where(VerificationToken.token_hash == hash_token(token))
        )
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert (
        c.post("/api/v1/auth/verify-email", headers=ORIGIN, json={"token": token}).status_code
        == 400
    )
    second = signup(c, sent)
    assert login(c, second).status_code == 200
    with SessionLocal() as db:
        first_id = db.scalar(select(User.id).where(User.email == first))
    assert (
        c.post(
            f"/api/v1/admin/users/{first_id}/roles", headers=csrf(c), json={"role": "administrator"}
        ).status_code
        == 403
    )
    assert c.get("/api/v1/me").json()["email"] == second


def test_mfa_and_origin(client):
    c, sent = client
    email = signup(c, sent)
    assert (
        c.post(
            "/api/v1/auth/login", json={"email": email, "password": "safe-password-123"}
        ).status_code
        == 403
    )
    assert login(c, email).status_code == 200
    response = c.post("/api/v1/auth/mfa/enroll", headers=csrf(c))
    assert response.status_code == 200
    secret = response.json()["secret"]
    assert (
        c.post(
            "/api/v1/auth/mfa/confirm", headers=csrf(c), json={"otp": pyotp.TOTP(secret).now()}
        ).status_code
        == 200
    )
    assert c.post("/api/v1/auth/logout", headers=csrf(c)).status_code == 200
    assert login(c, email).status_code == 401


def test_reset_revokes_all_sessions_and_expired_reset_is_rejected(client):
    c, sent = client
    email = signup(c, sent)
    assert login(c, email).status_code == 200
    assert (
        c.post(
            "/api/v1/auth/password/reset-request", headers=ORIGIN, json={"email": email}
        ).status_code
        == 202
    )
    token = sent[-1][2]
    with SessionLocal.begin() as db:
        from app.core.security import hash_token

        row = db.scalar(select(ResetToken).where(ResetToken.token_hash == hash_token(token)))
        row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert (
        c.post(
            "/api/v1/auth/password/reset",
            headers=ORIGIN,
            json={"token": token, "password": "new-password-123"},
        ).status_code
        == 400
    )
    assert (
        c.post(
            "/api/v1/auth/password/reset-request", headers=ORIGIN, json={"email": email}
        ).status_code
        == 202
    )
    token = sent[-1][2]
    assert (
        c.post(
            "/api/v1/auth/password/reset",
            headers=ORIGIN,
            json={"token": token, "password": "new-password-123"},
        ).status_code
        == 200
    )
    assert c.get("/api/v1/me").status_code == 401


def test_rate_limit_is_enforced(client):
    c, _ = client
    for _ in range(20):
        assert (
            c.post(
                "/api/v1/auth/password/reset-request",
                headers=ORIGIN,
                json={"email": "nobody@example.com"},
            ).status_code
            == 202
        )
    response = c.post(
        "/api/v1/auth/password/reset-request", headers=ORIGIN, json={"email": "nobody@example.com"}
    )
    assert response.status_code == 429
    assert response.headers["retry-after"] == "60"


def test_privileged_role_requires_permission_and_enrolled_mfa(client):
    from app.modules.identity.models import MFASecret, Permission, Role, RolePermission, UserRole

    c, sent = client
    actor = signup(c, sent)
    assert login(c, actor).status_code == 200
    enrollment = c.post("/api/v1/auth/mfa/enroll", headers=csrf(c)).json()
    assert (
        c.post(
            "/api/v1/auth/mfa/confirm",
            headers=csrf(c),
            json={"otp": pyotp.TOTP(enrollment["secret"]).now()},
        ).status_code
        == 200
    )
    with SessionLocal.begin() as db:
        actor_id = db.scalar(select(User.id).where(User.email == actor))
        actor_role = Role(name=f"test-admin-{uuid.uuid4()}")
        target_role = Role(name=f"test-editor-{uuid.uuid4()}")
        permission = db.scalar(select(Permission).where(Permission.name == "identity.manage_roles"))
        if permission is None:
            permission = Permission(name="identity.manage_roles")
            db.add(permission)
        db.add_all([actor_role, target_role])
        db.flush()
        db.add_all(
            [
                UserRole(user_id=actor_id, role_id=actor_role.id),
                RolePermission(role_id=actor_role.id, permission_id=permission.id),
            ]
        )
        target = User(email=f"{uuid.uuid4()}@example.com", password_hash="unused", status="active")
        db.add(target)
        db.flush()
        target_id = target.id
        target_role_name = target_role.name
    response = c.post(
        f"/api/v1/admin/users/{target_id}/roles", headers=csrf(c), json={"role": target_role_name}
    )
    assert response.status_code == 409
    with SessionLocal.begin() as db:
        db.add(
            MFASecret(user_id=target_id, encrypted_secret="test-only", enabled_at=datetime.now(UTC))
        )
    response = c.post(
        f"/api/v1/admin/users/{target_id}/roles", headers=csrf(c), json={"role": target_role_name}
    )
    assert response.status_code == 200
    response = c.delete(
        f"/api/v1/admin/users/{target_id}/roles/{target_role_name}", headers=csrf(c)
    )
    assert response.status_code == 200


def test_login_rotates_prior_session_and_expiration_is_enforced(client):
    from app.core.security import hash_token
    from app.modules.identity.models import Session

    c, sent = client
    email = signup(c, sent)
    assert login(c, email).status_code == 200
    old_token = c.cookies.get("pz_session")
    assert login(c, email).status_code == 200
    new_token = c.cookies.get("pz_session")
    assert old_token != new_token
    with SessionLocal.begin() as db:
        old = db.scalar(select(Session).where(Session.token_hash == hash_token(old_token)))
        assert old.revoked_at is not None
        current = db.scalar(select(Session).where(Session.token_hash == hash_token(new_token)))
        current.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    assert c.get("/api/v1/me").status_code == 401


def test_validation_does_not_echo_sensitive_input(client):
    c, _ = client
    response = c.post(
        "/api/v1/auth/register", headers=ORIGIN, json={"email": "invalid", "password": "secret-123"}
    )
    assert response.status_code == 422
    assert "secret-123" not in response.text


def test_login_and_password_reset_are_serialized(client, monkeypatch):
    from concurrent.futures import ThreadPoolExecutor, TimeoutError
    from threading import Event

    from app.main import app
    from app.modules.identity import service

    c, sent = client
    email = signup(c, sent)
    assert (
        c.post(
            "/api/v1/auth/password/reset-request", headers=ORIGIN, json={"email": email}
        ).status_code
        == 202
    )
    token = sent[-1][2]
    entered, release = Event(), Event()
    original_verify = service.verify_password

    def blocked_verify(password, encoded):
        entered.set()
        assert release.wait(10)
        return original_verify(password, encoded)

    monkeypatch.setattr(service, "verify_password", blocked_verify)
    with (
        TestClient(app) as login_client,
        TestClient(app) as reset_client,
        ThreadPoolExecutor(max_workers=2) as pool,
    ):
        login_future = pool.submit(login, login_client, email)
        try:
            assert entered.wait(5)
            reset_future = pool.submit(
                reset_client.post,
                "/api/v1/auth/password/reset",
                headers=ORIGIN,
                json={"token": token, "password": "new-password-123"},
            )
            with pytest.raises(TimeoutError):
                reset_future.result(timeout=0.5)
        finally:
            release.set()
        assert login_future.result(timeout=10).status_code == 200
        assert reset_future.result(timeout=10).status_code == 200
        assert login_client.get("/api/v1/me").status_code == 401
