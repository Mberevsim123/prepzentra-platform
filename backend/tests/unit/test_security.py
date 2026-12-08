from app.core.security import hash_password, hash_token, new_token, verify_password


def test_password_hash_verifies_and_rejects_wrong_password() -> None:
    encoded = hash_password("a long password")
    assert encoded.startswith("$argon2id$")
    assert verify_password("a long password", encoded)
    assert not verify_password("wrong", encoded)
    assert not verify_password("wrong", "invalid hash")


def test_tokens_are_unique_and_only_hashes_match() -> None:
    first, second = new_token(), new_token()
    assert first != second
    assert len(first) >= 32
    assert hash_token(first) == hash_token(first)
    assert hash_token(first) != hash_token(second)
    assert first != hash_token(first)
