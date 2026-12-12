"""Super admin (and administrators) create staff accounts and grant roles from the console."""

from __future__ import annotations

from tests.helpers import API, ApiUser, create_user, drain, login, make_customer, make_staff, token_from_mail


def _owner(client) -> ApiUser:
    email = "owner-staff@example.com"
    uid = create_user(email, roles=["super_admin"])
    return ApiUser(client=client, user_id=uid, email=email, token=login(client, email)["access_token"])


def test_super_admin_creates_staff_and_invite_sets_password(client, mail):
    owner = _owner(client)
    r = owner.post("/admin/staff", {"email": "New.Editor@Example.com", "full_name": "Ada Editor",
                                    "roles": ["editor", "publisher"]})
    assert r.status_code == 201, r.text
    body = r.json()
    assert body["created"] is True and body["invite_sent"] is True
    assert body["user"]["email"] == "new.editor@example.com"
    assert set(body["user"]["roles"]) == {"customer", "editor", "publisher"}
    drain()
    token = token_from_mail(mail, "staff account")
    r = client.post(API + "/auth/password/reset", json={"token": token, "new_password": "Brand-new-pass-2027"})
    assert r.status_code in (200, 204), r.text
    data = login(client, "new.editor@example.com", "Brand-new-pass-2027")
    assert data["mfa_enrollment_required"] is True  # staff must still enrol MFA


def test_temporary_password_and_existing_account_promotion(client):
    owner = _owner(client)
    r = owner.post("/admin/staff", {"email": "kemi.support@example.com", "full_name": "Temp Staff", "roles": ["support_officer"],
                                    "temporary_password": "Temporary-pass-9921"})
    assert r.status_code == 201, r.text
    assert login(client, "kemi.support@example.com", "Temporary-pass-9921")["access_token"]
    customer = make_customer(client)
    r = owner.post("/admin/staff", {"email": customer.email, "full_name": "Promoted", "roles": ["finance_officer"]})
    assert r.status_code == 201 and r.json()["created"] is False and r.json()["invite_sent"] is False
    assert "finance_officer" in r.json()["user"]["roles"]


def test_staff_creation_is_restricted(client):
    owner = _owner(client)
    for bad in (["super_admin"], ["customer"], []):
        assert owner.post("/admin/staff", {"email": "x@example.com", "full_name": "X Y", "roles": bad}).status_code == 422
    weak = owner.post("/admin/staff", {"email": "weakuser@example.com", "full_name": "W Z", "roles": ["editor"],
                                       "temporary_password": "weakuser-12345"})
    assert weak.status_code == 422
    editor = make_staff(client, ["editor"])
    assert editor.post("/admin/staff", {"email": "y@example.com", "full_name": "Y Z", "roles": ["editor"]}).status_code == 403
    admin = make_staff(client, ["administrator"])
    r = admin.post("/admin/staff", {"email": owner.email, "full_name": "Owner", "roles": ["editor"]})
    assert r.status_code == 403  # nobody but the super admin acts on the super admin's account
