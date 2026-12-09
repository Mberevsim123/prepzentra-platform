"""Shared test helpers: user factories, authenticated clients, integration fakes."""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass

import pyotp
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.core.security import decrypt_field
from app.core.time import utcnow
from app.modules.identity import service as identity
from app.modules.identity.models import MfaFactor
from tests.db import SessionLocal, run, run_db

API = "/api/v1"
PASSWORD = "Correct-Horse-42-Battery"  # gitleaks:allow  (fixed password for throwaway test users)


def reset_integrations() -> None:
    """Reset provider fakes between tests (extended by later sprints)."""
    try:
        from app.integrations.payment.provider import FakePaystack, set_payment_provider

        set_payment_provider(FakePaystack())
    except ImportError:  # pragma: no cover - before Sprint 3
        pass
    try:
        from app.integrations.storage.provider import reset_storage

        reset_storage()
    except ImportError:  # pragma: no cover
        pass


@dataclass
class ApiUser:
    client: TestClient
    user_id: uuid.UUID
    email: str
    token: str
    totp_secret: str | None = None

    def headers(self, idem: str | None = None, **extra: str) -> dict[str, str]:
        h = {"Authorization": f"Bearer {self.token}", **extra}
        if idem:
            h["Idempotency-Key"] = idem
        return h

    def get(self, path: str, **kw):
        return self.client.get(API + path, headers={**self.headers(), **kw.pop("headers", {})}, **kw)

    def post(self, path: str, json=None, idem: str | None = None, **kw):
        return self.client.post(API + path, json=json, headers={**self.headers(idem), **kw.pop("headers", {})}, **kw)

    def patch(self, path: str, json=None, **kw):
        return self.client.patch(API + path, json=json, headers=self.headers(), **kw)

    def put(self, path: str, json=None, **kw):
        return self.client.put(API + path, json=json, headers=self.headers(), **kw)

    def delete(self, path: str, **kw):
        return self.client.delete(API + path, headers=self.headers(), **kw)

    def totp(self) -> str:
        assert self.totp_secret
        return pyotp.TOTP(self.totp_secret).now()

    def step_up(self) -> None:
        # Avoid TOTP replay protection by clearing last step for test determinism.
        with SessionLocal() as db:
            f = db.scalar(select(MfaFactor).where(MfaFactor.user_id == self.user_id))
            f.last_used_step = None
            db.commit()
        r = self.post("/auth/mfa/step-up", {"code": self.totp()})
        assert r.status_code == 200, r.text


def create_user(email: str | None = None, roles: list[str] | None = None, verified: bool = True,
                password: str = PASSWORD, full_name: str = "Test User") -> uuid.UUID:
    email = email or f"user-{uuid.uuid4().hex[:8]}@example.com"
    u = run_db(lambda db: identity.create_user_with_roles(db, email=email, password=password, roles=roles or [],
                                                          verified=verified, full_name=full_name))
    return u.id


def login(client: TestClient, email: str, password: str = PASSWORD) -> dict:
    r = client.post(API + "/auth/login", json={"email": email, "password": password, "client": "api"})
    assert r.status_code == 200, r.text
    return r.json()


def make_customer(client: TestClient, email: str | None = None, verified: bool = True) -> ApiUser:
    email = email or f"cust-{uuid.uuid4().hex[:8]}@example.com"
    uid = create_user(email, verified=verified)
    data = login(client, email)
    return ApiUser(client=client, user_id=uid, email=email, token=data["access_token"])


def make_staff(client: TestClient, roles: list[str], email: str | None = None) -> ApiUser:
    """Privileged user with confirmed TOTP MFA and an MFA-verified, stepped-up session."""
    email = email or f"staff-{uuid.uuid4().hex[:8]}@example.com"
    uid = create_user(email, roles=roles)
    secret = pyotp.random_base32()
    with SessionLocal() as db:  # EncryptedString encrypts the secret transparently on flush
        db.add(MfaFactor(user_id=uid, totp_secret=secret, confirmed_at=utcnow()))
        db.commit()
    data = login(client, email)
    assert data["mfa_required"] is True
    token = data["access_token"]
    r = client.post(API + "/auth/mfa/verify", json={"code": pyotp.TOTP(secret).now()},
                    headers={"Authorization": f"Bearer {token}"})
    assert r.status_code == 200, r.text
    return ApiUser(client=client, user_id=uid, email=email, token=r.json()["access_token"], totp_secret=secret)


def token_from_mail(mail, template_hint: str) -> str:
    for m in reversed(mail.outbox):
        if template_hint in m.text:
            found = re.search(r"token=([A-Za-z0-9_\-]+)", m.text)
            if found:
                return found.group(1)
    raise AssertionError(f"no email containing {template_hint!r}")


def drain() -> int:
    from app.events.outbox import drain as _drain

    return run(_drain())


__all__ = ["API", "PASSWORD", "ApiUser", "create_user", "login", "make_customer", "make_staff", "drain",
           "token_from_mail", "decrypt_field", "run", "run_db"]
