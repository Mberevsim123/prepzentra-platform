import pytest

from app.core.config import Settings
from app.core.security import (
    csrf_token_for,
    decrypt_field,
    encrypt_field,
    generate_token,
    hash_password,
    hash_token,
    password_problems,
    verify_password,
)
from app.modules.identity.permissions import CUSTOMER_PERMISSIONS, PERMISSIONS, ROLES


def test_argon2id_hash_and_verify():
    h = hash_password("Some-Long-Passphrase-1")
    assert h.startswith("$argon2id$")
    assert h != hash_password("Some-Long-Passphrase-1")  # unique salt
    assert verify_password(h, "Some-Long-Passphrase-1")
    assert not verify_password(h, "wrong")
    assert not verify_password(None, "anything")


def test_tokens_are_random_and_hashed():
    a, b = generate_token(), generate_token()
    assert a != b and len(a) >= 43
    assert hash_token(a) != a and len(hash_token(a)) == 64
    assert csrf_token_for("s1") != csrf_token_for("s2")


def test_field_encryption_roundtrip():
    ct = encrypt_field("JBSWY3DPEHPK3PXP")
    assert "JBSW" not in ct and decrypt_field(ct) == "JBSWY3DPEHPK3PXP"


@pytest.mark.parametrize("pw,ok", [("short", False), ("password123", False), ("aaaaaaaaaaaa", False),
                                   ("Long-Unique-Phrase-91", True)])
def test_password_policy(pw, ok):
    assert (password_problems(pw) == []) is ok


def test_rbac_definitions_are_consistent():
    for spec in ROLES.values():
        assert set(spec["permissions"]) <= set(PERMISSIONS)
    assert set(ROLES["customer"]["permissions"]) == CUSTOMER_PERMISSIONS
    finance = {"refunds.create", "refunds.approve", "payments.reconcile"}
    assert not finance & set(ROLES["administrator"]["permissions"])


def test_production_settings_guard():
    with pytest.raises(ValueError):
        Settings(APP_ENV="production")
    with pytest.raises(ValueError):
        Settings(IDEMPOTENCY_RETENTION_DAYS=3)
