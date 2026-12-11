"""The single super admin may operate without MFA (owner's decision); nobody else may, and every super admin
sign-in raises a security alert."""

from __future__ import annotations

import pytest

from app.core.config import settings
from tests.helpers import API, ApiUser, create_user, drain, login, make_customer


def _signed_in(client, roles: list[str]) -> tuple[ApiUser, dict]:
    email = f"{roles[0].replace('_', '')}@example.com"
    uid = create_user(email, roles=roles)
    data = login(client, email)
    return ApiUser(client=client, user_id=uid, email=email, token=data["access_token"]), data


def test_super_admin_without_mfa_has_full_access_without_step_up(client):
    owner, data = _signed_in(client, ["super_admin"])
    assert data["mfa_required"] is False and data["mfa_enrollment_required"] is False
    assert owner.get("/admin/users").status_code == 200
    assert owner.get("/admin/payments").status_code == 200
    target = make_customer(client)
    r = owner.post(f"/admin/users/{target.user_id}/roles", {"role": "editor"})  # normally needs a fresh step-up
    assert r.status_code == 200, r.text


@pytest.mark.parametrize("role", ["administrator", "finance_officer", "editor"])
def test_other_staff_still_need_mfa(client, role):
    staff, data = _signed_in(client, [role])
    assert data["mfa_enrollment_required"] is True
    r = staff.get("/admin/users" if role == "administrator" else "/admin/products" if role == "editor" else "/admin/payments")
    assert r.status_code == 403 and r.json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"


def test_exemption_can_be_switched_off(client, monkeypatch):
    monkeypatch.setattr(settings, "SUPER_ADMIN_MFA_EXEMPT", False)
    owner, data = _signed_in(client, ["super_admin"])
    assert data["mfa_enrollment_required"] is True
    assert owner.get("/admin/users").json()["error"]["code"] == "MFA_ENROLLMENT_REQUIRED"


def test_every_super_admin_sign_in_is_alerted(client, mail):
    _signed_in(client, ["super_admin"])
    drain()
    assert any("super administrator account" in m.text for m in mail.outbox)


def test_super_admin_role_is_never_granted_through_the_api(client):
    owner, _ = _signed_in(client, ["super_admin"])
    target = make_customer(client)
    r = owner.post(f"/admin/users/{target.user_id}/roles", {"role": "super_admin"})
    assert r.status_code == 403 and r.json()["error"]["code"] == "SUPER_ADMIN_FIXED"
    r = client.get(API + "/me", headers={"Authorization": f"Bearer {owner.token}"})
    assert r.status_code == 200
