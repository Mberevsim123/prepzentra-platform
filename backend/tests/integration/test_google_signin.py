from __future__ import annotations

import json
import time
from urllib.parse import parse_qs, urlparse

import httpx
import jwt
import pyotp
import pytest
from cryptography.hazmat.primitives.asymmetric import rsa
from sqlalchemy import select

from app.core.config import settings
from app.modules.identity import google
from app.modules.identity.models import User
from tests.db import SessionLocal, run
from tests.helpers import API, create_user, make_staff


@pytest.fixture
def google_config(monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_SIGNIN_CLIENT_ID", "test-client")
    monkeypatch.setattr(settings, "GOOGLE_SIGNIN_CLIENT_SECRET", "test-secret")
    monkeypatch.setattr(settings, "GOOGLE_SIGNIN_REDIRECT_URI", "http://testserver/api/v1/auth/google/callback")
    monkeypatch.setattr(settings, "FRONTEND_BASE_URL", "http://testserver")


def begin(client, next_path="/account"):
    response = client.get(API + "/auth/google/start", params={"next": next_path}, follow_redirects=False)
    assert response.status_code == 302
    params = parse_qs(urlparse(response.headers["location"]).query)
    assert params["code_challenge_method"] == ["S256"]
    return params["state"][0]


def test_google_signin_creates_verified_account_and_single_use_session(client, google_config, monkeypatch):
    async def claims(code, verifier, nonce):
        assert code == "valid-code" and verifier and nonce
        return {"sub": "google-user-1", "email": "student@example.com", "name": "Student One"}

    monkeypatch.setattr(google, "_google_claims", claims)
    state = begin(client, "/materials")
    response = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid-code"}, follow_redirects=False)
    assert response.status_code == 303 and response.headers["location"] == "http://testserver/materials"
    me = client.get(API + "/me")
    assert me.status_code == 200 and me.json()["email"] == "student@example.com" and me.json()["verified_at"]
    # Even with the original cookie restored, a consumed state cannot be used twice.
    client.cookies.set(google.COOKIE, state)
    replay = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid-code"}, follow_redirects=False)
    assert "google_error=invalid" in replay.headers["location"]
    next_state = begin(client, "//evil.example")
    again = client.get(API + "/auth/google/callback", params={"state": next_state, "code": "valid-code"}, follow_redirects=False)
    assert again.headers["location"] == "http://testserver/account"
    assert client.get(API + "/me").json()["id"] == me.json()["id"]


def test_google_signin_does_not_link_an_existing_email(client, google_config, monkeypatch):
    create_user("existing@example.com")

    async def claims(code, verifier, nonce):
        return {"sub": "different-google-id", "email": "existing@example.com"}

    monkeypatch.setattr(google, "_google_claims", claims)
    state = begin(client)
    response = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid"}, follow_redirects=False)
    assert "google_error=existing" in response.headers["location"]
    assert client.get(API + "/me").status_code == 401


def test_google_signin_links_verified_gmail_without_creating_a_duplicate(client, google_config, monkeypatch):
    existing = create_user("existing@gmail.com")

    async def claims(code, verifier, nonce):
        return {"sub": "verified-gmail-subject", "email": "existing@gmail.com"}

    monkeypatch.setattr(google, "_google_claims", claims)
    state = begin(client)
    response = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid"}, follow_redirects=False)
    assert response.headers["location"] == "http://testserver/account"
    assert client.get(API + "/me").json()["id"] == str(existing)


def test_google_signin_preserves_staff_mfa(client, google_config, monkeypatch):
    staff = make_staff(client, ["publisher"], email="staff@gmail.com")

    async def claims(code, verifier, nonce):
        return {"sub": "verified-staff-subject", "email": "staff@gmail.com"}

    monkeypatch.setattr(google, "_google_claims", claims)
    state = begin(client)
    response = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid"}, follow_redirects=False)
    assert "google_mfa=1" in response.headers["location"]
    assert client.get(API + "/me").status_code == 401
    csrf = client.get(API + "/auth/csrf").json()["csrf_token"]
    # The helper already used the current TOTP; use the next allowed step to avoid replaying it.
    verified = client.post(API + "/auth/mfa/verify", json={"code": pyotp.TOTP(staff.totp_secret).at(int(time.time()) + 30)},
                           headers={"X-CSRF-Token": csrf, "Origin": "http://testserver"})
    assert verified.status_code == 200
    assert client.get(API + "/me").json()["id"] == str(staff.user_id)


def test_google_signin_rejects_state_mismatch(client, google_config, monkeypatch):
    state = begin(client)
    response = client.get(API + "/auth/google/callback", params={"state": state + "wrong", "code": "valid"}, follow_redirects=False)
    assert "google_error=invalid" in response.headers["location"]
    assert client.get(API + "/me").status_code == 401


def test_google_signin_cannot_bypass_account_suspension(client, google_config, monkeypatch):
    async def claims(code, verifier, nonce):
        return {"sub": "google-suspended", "email": "suspended@example.com"}

    monkeypatch.setattr(google, "_google_claims", claims)
    state = begin(client)
    client.get(API + "/auth/google/callback", params={"state": state, "code": "valid"}, follow_redirects=False)
    with SessionLocal() as db:
        user = db.scalar(select(User).where(User.email == "suspended@example.com"))
        user.status = "SUSPENDED"
        db.commit()
    state = begin(client)
    response = client.get(API + "/auth/google/callback", params={"state": state, "code": "valid"}, follow_redirects=False)
    assert "google_error=failed" in response.headers["location"]
    assert client.get(API + "/me").status_code == 401


def test_google_token_signature_audience_nonce_and_verified_email(google_config, monkeypatch):
    private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    jwk = json.loads(jwt.algorithms.RSAAlgorithm.to_jwk(private_key.public_key()))
    jwk.update({"kid": "test-key", "alg": "RS256", "use": "sig"})
    claims = {"iss": "https://accounts.google.com", "aud": "test-client", "sub": "google-subject",
              "iat": int(time.time()), "exp": int(time.time()) + 300, "nonce": "expected-nonce",
              "email": "student@example.com", "email_verified": True}
    original_client = httpx.AsyncClient

    def run_claims(payload, expected_nonce="expected-nonce"):
        token = jwt.encode(payload, private_key, algorithm="RS256", headers={"kid": "test-key"})

        def handle(request):
            return httpx.Response(200, json={"id_token": token} if request.url.path == "/token" else {"keys": [jwk]})

        monkeypatch.setattr(google.httpx, "AsyncClient", lambda **kwargs: original_client(transport=httpx.MockTransport(handle), **kwargs))
        return run(google._google_claims("code", "verifier", expected_nonce))

    assert run_claims(claims)["sub"] == "google-subject"
    with pytest.raises(jwt.PyJWTError):
        run_claims({**claims, "aud": "wrong-client"})
    with pytest.raises(jwt.PyJWTError):
        run_claims({**claims, "iss": "https://not-google.example"})
    with pytest.raises(jwt.PyJWTError):
        run_claims({**claims, "exp": int(time.time()) - 1})
    with pytest.raises(ValueError):
        run_claims(claims, "wrong-nonce")
    with pytest.raises(ValueError):
        run_claims({**claims, "email_verified": False})
