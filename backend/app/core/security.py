"""Cryptographic primitives: Argon2id hashing, opaque tokens, CSRF tokens, field encryption."""

from __future__ import annotations

import base64
import hashlib
import hmac
import os
import secrets
from functools import lru_cache

from anyio import to_thread
from argon2 import PasswordHasher
from argon2.exceptions import InvalidHashError, VerificationError, VerifyMismatchError
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

from app.core.config import settings

_hasher = PasswordHasher(
    time_cost=settings.ARGON2_TIME_COST,
    memory_cost=settings.ARGON2_MEMORY_COST_KIB,
    parallelism=settings.ARGON2_PARALLELISM,
    hash_len=32,
    salt_len=16,  # argon2-cffi generates a unique random salt per hash
)

# A dummy hash so that login timing is similar for unknown and known accounts.
_DUMMY_HASH = _hasher.hash("prepzendra-timing-equaliser")


def hash_password(password: str) -> str:
    return _hasher.hash(password)


def verify_password(password_hash: str | None, password: str) -> bool:
    try:
        return _hasher.verify(password_hash or _DUMMY_HASH, password) and password_hash is not None
    except (VerifyMismatchError, VerificationError, InvalidHashError):
        return False


# Argon2 is deliberately CPU- and memory-hard (tens of milliseconds per call), so request handlers must not run it
# on the event loop: these wrappers move it to a worker thread.
async def hash_password_async(password: str) -> str:
    return await to_thread.run_sync(hash_password, password)


async def verify_password_async(password_hash: str | None, password: str) -> bool:
    return await to_thread.run_sync(verify_password, password_hash, password)


def password_needs_rehash(password_hash: str) -> bool:
    try:
        return _hasher.check_needs_rehash(password_hash)
    except InvalidHashError:
        return True


def generate_token(nbytes: int = 32) -> str:
    """Cryptographically secure, URL-safe opaque token (default 256 bits)."""
    return secrets.token_urlsafe(nbytes)


def hash_token(token: str) -> str:
    """Keyed hash so a database leak alone does not allow offline token use."""
    return hmac.new(settings.SESSION_SECRET.encode(), token.encode(), hashlib.sha256).hexdigest()


def csrf_token_for(session_id: str) -> str:
    return hmac.new(settings.SESSION_SECRET.encode(), f"csrf:{session_id}".encode(), hashlib.sha256).hexdigest()


def constant_time_equals(a: str, b: str) -> bool:
    return hmac.compare_digest(a.encode(), b.encode())


def sha256_hex(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ----------------------------------------------------------------------------------------- field encryption
# Envelope: "enc:<key-id>:<base64url(nonce || ciphertext+tag)>" — AES-256-GCM, 96-bit random nonce.
# * Keys come from FIELD_ENCRYPTION_KEYS ("kid:base64key,kid:base64key"); the first key encrypts, all keys decrypt,
#   so keys can be rotated without downtime. Without configured keys (dev/test only — production refuses to start)
#   a key is derived from APP_SECRET_KEY with HKDF.
# * The associated data binds a ciphertext to its column ("users.phone"), so a value copied into another
#   encrypted column fails authentication instead of being silently accepted.
# * Values written before key versioning existed (bare base64, SHA-256(APP_SECRET_KEY) key, fixed AAD) still decrypt.
_PREFIX = "enc:"
_LEGACY_AAD = b"prepzendra"


class DecryptionError(Exception):
    pass


def _hkdf(material: bytes, info: bytes) -> bytes:
    from cryptography.hazmat.primitives import hashes
    from cryptography.hazmat.primitives.kdf.hkdf import HKDF

    return HKDF(algorithm=hashes.SHA256(), length=32, salt=b"prepzendra-field-encryption", info=info).derive(material)


@lru_cache(maxsize=1)
def _keyring() -> tuple[str, dict[str, bytes]]:
    configured = [p.strip() for p in (settings.FIELD_ENCRYPTION_KEYS or "").split(",") if p.strip()]
    keys: dict[str, bytes] = {}
    for entry in configured:
        kid, _, b64 = entry.partition(":")
        raw = base64.urlsafe_b64decode(b64 + "=" * (-len(b64) % 4))
        if not kid.isalnum() or len(raw) < 32:
            raise ValueError("FIELD_ENCRYPTION_KEYS entries must be '<alnum-id>:<base64 of >=32 random bytes>'")
        keys[kid] = _hkdf(raw, b"aes-256-gcm")
    if not keys:
        keys["d1"] = _hkdf(settings.APP_SECRET_KEY.encode(), b"derived-dev-key")
        return "d1", keys
    return configured[0].partition(":")[0], keys


def _legacy_key() -> bytes:
    return hashlib.sha256(f"field-encryption:{settings.APP_SECRET_KEY}".encode()).digest()


def _aad(context: str) -> bytes:
    return f"prepzendra:{context}".encode()


def encrypt_field(plaintext: str, context: str = "generic") -> str:
    kid, keys = _keyring()
    nonce = os.urandom(12)
    ct = AESGCM(keys[kid]).encrypt(nonce, plaintext.encode(), _aad(context))
    return f"{_PREFIX}{kid}:{base64.urlsafe_b64encode(nonce + ct).decode()}"


def decrypt_field(token: str, context: str = "generic") -> str:
    try:
        if token.startswith(_PREFIX):
            kid, _, body = token[len(_PREFIX):].partition(":")
            key = _keyring()[1].get(kid)
            if key is None:
                raise DecryptionError(f"unknown encryption key id {kid!r}")
            raw = base64.urlsafe_b64decode(body.encode())
            return AESGCM(key).decrypt(raw[:12], raw[12:], _aad(context)).decode()
        raw = base64.urlsafe_b64decode(token.encode())
        return AESGCM(_legacy_key()).decrypt(raw[:12], raw[12:], _LEGACY_AAD).decode()
    except DecryptionError:
        raise
    except Exception as exc:  # InvalidTag, binascii.Error, ...
        raise DecryptionError("field decryption failed") from exc


def needs_reencryption(token: str) -> bool:
    """True if a stored value uses the legacy format or a non-active key (used by key-rotation jobs)."""
    return not token.startswith(f"{_PREFIX}{_keyring()[0]}:")


# Compact compromised-password screen (plan §7.2 "where practical"). Production can extend this with a
# k-anonymity breach-corpus lookup; the list below blocks the most common credential-stuffing passwords.
_COMMON_PASSWORDS = {
    "123456", "123456789", "12345678", "password", "qwerty123", "qwerty", "1234567890", "111111",
    "1234567", "password1", "123123", "abc123", "iloveyou", "000000", "1q2w3e4r", "qwertyuiop",
    "password123", "admin123", "letmein", "welcome1", "monkey", "dragon", "football", "baseball",
    "sunshine", "princess", "passw0rd", "p@ssw0rd", "p@ssword", "welcome123", "changeme", "trustno1",
    "superman", "zaq12wsx", "qazwsx", "michael", "shadow", "master", "jennifer", "nigeria123",
    "naija123", "jesus123", "god12345", "lagos123", "abuja123", "password12", "1qaz2wsx", "aa123456",
    "123qwe", "qwe123", "asdfghjkl", "asdfgh", "zxcvbnm", "11111111", "12341234", "987654321",
    "adminadmin", "administrator", "prepzendra", "prepzendra123",
}


def password_problems(password: str, email: str | None = None) -> list[str]:
    problems: list[str] = []
    if len(password) < settings.PASSWORD_MIN_LENGTH:
        problems.append(f"Password must be at least {settings.PASSWORD_MIN_LENGTH} characters.")
    if len(password) > settings.PASSWORD_MAX_LENGTH:
        problems.append(f"Password must be at most {settings.PASSWORD_MAX_LENGTH} characters.")
    lowered = password.lower()
    if lowered in _COMMON_PASSWORDS or lowered.rstrip("!.1") in _COMMON_PASSWORDS:
        problems.append("This password is too common and appears in breach lists.")
    if email and email.split("@")[0].lower() in lowered and len(email.split("@")[0]) >= 4:
        problems.append("Password must not contain your email name.")
    if len(set(password)) < 4:
        problems.append("Password is too repetitive.")
    return problems
