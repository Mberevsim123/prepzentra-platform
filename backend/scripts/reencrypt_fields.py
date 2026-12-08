"""Re-encrypt every encrypted column under the current (first) FIELD_ENCRYPTION_KEYS entry.

Run after prepending a new key during rotation; once it reports 0 remaining, the old key can be removed.
Idempotent and resumable (rows already on the active key are skipped). Usage:  python scripts/reencrypt_fields.py
"""

from __future__ import annotations

import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from sqlalchemy import text  # noqa: E402

from app.core.database import SessionLocal  # noqa: E402
from app.core.security import decrypt_field, encrypt_field, needs_reencryption  # noqa: E402

# (table, column, AAD context) — keep in sync with EncryptedString columns in the models.
COLUMNS = [
    ("users", "phone", "users.phone"),
    ("users", "state_of_origin", "users.state_of_origin"),
    ("mfa_factors", "secret_encrypted", "mfa_factors.secret"),
    ("notifications", "recipient", "notifications.recipient"),
    ("support_requests", "message", "support_requests.message"),
    ("support_requests", "resolution", "support_requests.resolution"),
]


def main() -> int:
    total = 0
    with SessionLocal() as db:
        for table, column, context in COLUMNS:
            # Identifiers are the constants above; values are bound parameters.
            rows = db.execute(text(f"SELECT id, {column} FROM {table} WHERE {column} IS NOT NULL")).all()  # noqa: S608
            stale = [(rid, v) for rid, v in rows if needs_reencryption(v)]
            for rid, value in stale:
                db.execute(text(f"UPDATE {table} SET {column} = :v WHERE id = :id"),  # noqa: S608
                           {"id": rid, "v": encrypt_field(decrypt_field(value, context), context)})
            db.commit()
            print(f"{table}.{column}: re-encrypted {len(stale)} of {len(rows)}")
            total += len(stale)
    print(f"done: {total} value(s) moved to the active key")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
