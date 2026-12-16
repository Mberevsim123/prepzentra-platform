from __future__ import annotations

from datetime import timedelta

import pyotp
from sqlalchemy import select

from app.core.security import hash_token
from app.core.time import utcnow
from app.modules.identity.models import Session as UserSession
from app.modules.identity.models import User
from tests.db import SessionLocal
from tests.helpers import API, PASSWORD, create_user, drain, login, make_customer, make_staff, token_from_mail


def test_health_endpoints(client):
    assert client.get("/health/live").json() == {"status": "alive"}
    r = client.get("/health/ready")
    assert r.status_code == 200 and r.json()["checks"] == {"database": "ok", "redis": "ok"}
    assert "x-request-id" in r.headers


def test_register_verify_login_flow(client, mail):
    r = client.post(API + "/auth/register", json={"email": "Ada@Example.com", "password": PASSWORD,
                                                  "full_name": "Ada", "accept_terms": True})
    assert r.status_code == 201
    with SessionLocal() as db:
        u = db.scalar(select(User).where(User.email == "ada@example.com"))
        assert u.status == "PENDING_VERIFICATION" and u.password_hash.startswith("$argon2id$")
    drain()
    token = token_from_mail(mail, "verify-email")
    assert client.post(API + "/auth/verify-email", json={"token": token}).status_code == 200
    # token is single-use
    assert client.post(API + "/auth/verify-email", json={"token": token}).status_code == 400
    data = login(client, "ada@example.com")
    assert data["user"]["status"] == "ACTIVE" and data["user"]["roles"] == ["customer"]
    me = client.get(API + "/me", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert me.status_code == 200 and me.json()["email"] == "ada@example.com"


def test_register_duplicate_is_indistinguishable(client, mail):
    create_user("dup@example.com")
    body = {"email": "dup@example.com", "password": PASSWORD, "accept_terms": True}
    r = client.post(API + "/auth/register", json=body)
    assert r.status_code == 201
    drain()
    assert any("Security notice" in m.subject or "Security" in m.subject for m in mail.outbox)


def test_register_rejects_weak_password_and_requires_terms(client):
    r = client.post(API + "/auth/register", json={"email": "w@example.com", "password": "password123", "accept_terms": True})
    assert r.status_code == 422 and r.json()["error"]["code"] == "WEAK_PASSWORD"
    r = client.post(API + "/auth/register", json={"email": "w@example.com", "password": PASSWORD, "accept_terms": False})
    assert r.status_code == 400


def test_register_rejects_unknown_fields(client):
    r = client.post(API + "/auth/register", json={"email": "x@example.com", "password": PASSWORD, "accept_terms": True,
                                                  "status": "ACTIVE"})
    assert r.status_code == 422


def test_login_invalid_credentials_generic(client):
    create_user("known@example.com")
    a = client.post(API + "/auth/login", json={"email": "known@example.com", "password": "wrong-password-1"})
    b = client.post(API + "/auth/login", json={"email": "unknown@example.com", "password": "wrong-password-1"})
    assert a.status_code == b.status_code == 401
    assert a.json()["error"]["code"] == b.json()["error"]["code"] == "INVALID_CREDENTIALS"


def test_logout_revokes_session(client):
    c = make_customer(client)
    assert c.post("/auth/logout").status_code == 204
    assert c.get("/me").status_code == 401


def test_session_idle_and_absolute_expiry(client):
    c = make_customer(client)
    with SessionLocal() as db:
        s = db.scalar(select(UserSession).where(UserSession.user_id == c.user_id))
        assert s.expires_at - s.created_at == timedelta(days=31)
        s.last_seen_at = utcnow() - timedelta(days=30)
        db.commit()
    assert c.get("/me").status_code == 200
    with SessionLocal() as db:
        s = db.scalar(select(UserSession).where(UserSession.user_id == c.user_id))
        s.last_seen_at = utcnow() - timedelta(days=32)
        db.commit()
    assert c.get("/me").status_code == 401
    c2 = make_customer(client)
    with SessionLocal() as db:
        s = db.scalar(select(UserSession).where(UserSession.user_id == c2.user_id))
        s.expires_at = utcnow() - timedelta(seconds=1)
        db.commit()
    assert c2.get("/me").status_code == 401


def test_browser_session_is_persistent_and_token_is_hashed(client):
    user_id = create_user("browser@example.com")
    response = client.post(API + "/auth/login", json={"email": "browser@example.com", "password": PASSWORD,
                                                       "client": "browser"})
    assert response.status_code == 200
    cookie = response.headers["set-cookie"]
    assert "Max-Age=2678400" in cookie and "HttpOnly" in cookie and "SameSite=lax" in cookie
    assert response.json()["access_token"] is None
    token = client.cookies.get("pz_session")
    assert token
    with SessionLocal() as db:
        session = db.scalar(select(UserSession).where(UserSession.user_id == user_id))
        assert session.token_hash == hash_token(token) and session.token_hash != token
    assert client.get(API + "/me").status_code == 200


def test_password_reset_revokes_sessions(client, mail):
    c = make_customer(client)
    assert client.post(API + "/auth/password/reset-request", json={"email": c.email}).status_code == 202
    drain()
    token = token_from_mail(mail, "reset-password")
    new_pw = "Brand-New-Passphrase-77"
    r = client.post(API + "/auth/password/reset", json={"token": token, "new_password": new_pw})
    assert r.status_code == 200
    assert c.get("/me").status_code == 401  # old session revoked
    assert client.post(API + "/auth/password/reset", json={"token": token, "new_password": new_pw}).status_code == 400
    login(client, c.email, new_pw)


def test_reset_request_unknown_email_is_generic(client):
    r = client.post(API + "/auth/password/reset-request", json={"email": "nobody@example.com"})
    assert r.status_code == 202


def test_change_password_keeps_current_revokes_others(client):
    c = make_customer(client)
    other = login(client, c.email)["access_token"]
    r = c.post("/auth/password/change", {"current_password": PASSWORD, "new_password": "Another-Strong-Pass-99"})
    assert r.status_code == 200
    assert c.get("/me").status_code == 200
    assert client.get(API + "/me", headers={"Authorization": f"Bearer {other}"}).status_code == 401


def test_profile_update_and_sessions(client):
    c = make_customer(client)
    r = c.patch("/me", {"full_name": "Chinedu Okafor", "phone": "+2348012345678"})
    assert r.status_code == 200 and r.json()["full_name"] == "Chinedu Okafor"
    assert c.patch("/me", {"email": "evil@example.com"}).status_code == 422
    sessions = c.get("/me/sessions").json()
    assert len(sessions) == 1 and sessions[0]["current"] is True


def test_mfa_enrolment_and_login(client):
    c = make_customer(client)
    enroll = c.post("/auth/mfa/enroll").json()
    code = pyotp.TOTP(enroll["secret"]).now()
    r = c.post("/auth/mfa/confirm", {"code": code})
    assert r.status_code == 200 and len(r.json()["recovery_codes"]) == 10
    recovery = r.json()["recovery_codes"][0]
    data = login(client, c.email)
    assert data["mfa_required"] is True
    pending = {"Authorization": f"Bearer {data['access_token']}"}
    assert client.get(API + "/me", headers=pending).status_code == 401
    r = client.post(API + "/auth/mfa/verify", json={"recovery_code": recovery}, headers=pending)
    assert r.status_code == 200
    assert client.get(API + "/me", headers={"Authorization": f"Bearer {r.json()['access_token']}"}).status_code == 200
    # pending session token was rotated away
    assert client.get(API + "/me", headers=pending).status_code == 401


def test_privileged_requires_mfa(client):
    email = "editor@example.com"
    create_user(email, roles=["editor"])
    data = login(client, email)
    assert data["mfa_enrollment_required"] is True
    r = client.get(API + "/admin/users", headers={"Authorization": f"Bearer {data['access_token']}"})
    assert r.status_code == 403


def test_admin_role_assignment_requires_step_up_and_rotates_sessions(client):
    admin = make_staff(client, ["administrator"])
    target = make_customer(client)
    r = admin.post(f"/admin/users/{target.user_id}/roles", {"role": "editor"})
    assert r.status_code == 200 and "editor" in r.json()["roles"]
    assert target.get("/me").status_code == 401  # privilege change revoked sessions
    with SessionLocal() as db:
        s = db.get(UserSession, _session_id(admin))
        s.step_up_at = utcnow() - timedelta(hours=1)
        db.commit()
    r = admin.post(f"/admin/users/{target.user_id}/roles", {"role": "publisher"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "STEP_UP_REQUIRED"
    admin.step_up()
    assert admin.post(f"/admin/users/{target.user_id}/roles", {"role": "publisher"}).status_code == 200


def test_admin_cannot_change_own_roles(client):
    admin = make_staff(client, ["administrator"])
    r = admin.post(f"/admin/users/{admin.user_id}/roles", {"role": "finance_officer"})
    assert r.status_code == 403


def test_only_super_admin_can_grant_or_touch_super_admin(client):
    admin = make_staff(client, ["administrator"])
    owner = make_staff(client, ["super_admin"])
    target = make_customer(client)
    r = admin.post(f"/admin/users/{target.user_id}/roles", {"role": "super_admin"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "SUPER_ADMIN_REQUIRED"
    for path, body in ((f"/admin/users/{owner.user_id}/roles", {"role": "editor"}),
                       (f"/admin/users/{owner.user_id}/status", {"status": "SUSPENDED", "reason": "takeover"}),
                       (f"/admin/users/{owner.user_id}/unlock", None)):
        r = admin.post(path, body)
        assert r.status_code == 403 and r.json()["error"]["code"] == "SUPER_ADMIN_REQUIRED", path
    assert owner.get("/me").status_code == 200  # untouched
    r = owner.post(f"/admin/users/{target.user_id}/roles", {"role": "super_admin"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "SUPER_ADMIN_FIXED"  # exactly one, created once


def test_super_admin_holds_every_permission():
    from app.modules.identity.permissions import PERMISSIONS, ROLES
    assert set(ROLES["super_admin"]["permissions"]) == set(PERMISSIONS)


def test_suspension_revokes_access(client):
    admin = make_staff(client, ["administrator"])
    c = make_customer(client)
    r = admin.post(f"/admin/users/{c.user_id}/status", {"status": "SUSPENDED", "reason": "fraud review"})
    assert r.status_code == 200
    assert c.get("/me").status_code == 401
    r = client.post(API + "/auth/login", json={"email": c.email, "password": PASSWORD})
    assert r.status_code == 403


def test_audit_records_and_reader(client):
    c = make_customer(client)
    auditor = make_staff(client, ["audit_reader"])
    r = auditor.get("/admin/audit", params={"action": "identity.login"})
    assert r.status_code == 200 and r.json()["total"] >= 2
    assert c.get("/admin/audit").status_code == 403


def test_consents_and_support(client):
    c = make_customer(client)
    assert c.post("/me/consents", {"purpose": "marketing_email", "granted": True}).json()["marketing_email"] is True
    r = c.post("/support/requests", {"category": "general", "subject": "Hello", "message": "I need help with my account."})
    assert r.status_code == 201
    assert len(c.get("/me/support/requests").json()) == 1


def _session_id(u):
    from app.core.security import hash_token

    with SessionLocal() as db:
        return db.scalar(select(UserSession.id).where(UserSession.token_hash == hash_token(u.token)))
