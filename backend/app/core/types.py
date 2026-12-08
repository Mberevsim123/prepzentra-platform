"""Custom column types."""

from __future__ import annotations

from typing import Any

from sqlalchemy import Text
from sqlalchemy.types import TypeDecorator

from app.core.security import decrypt_field, encrypt_field


class EncryptedString(TypeDecorator[str]):
    """Transparent AES-256-GCM field encryption (see `app.core.security`).

    Application code reads and writes plaintext; the database only ever stores ciphertext. `context` (normally
    "<table>.<column>") is bound into the ciphertext as associated data. Encrypted columns cannot be searched,
    sorted or indexed by value — keep them for data that is only ever displayed back to authorised readers.
    """

    impl = Text
    cache_ok = True

    def __init__(self, context: str, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.context = context

    def process_bind_param(self, value: str | None, dialect: Any) -> str | None:
        return None if value is None else encrypt_field(value, self.context)

    def process_result_value(self, value: str | None, dialect: Any) -> str | None:
        return None if value is None else decrypt_field(value, self.context)

    def compare_against_backend(self, dialect: Any, conn_type: Any) -> bool:  # Alembic: stored as TEXT
        return isinstance(conn_type, Text)
