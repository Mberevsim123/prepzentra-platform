"""Every EncryptedString column must be covered by the key-rotation script, or rotation would strand data."""

from __future__ import annotations

import importlib.util
from pathlib import Path

import app.models  # noqa: F401  (registers every table)
from app.core.database import Base
from app.core.types import EncryptedString


def test_rotation_script_covers_every_encrypted_column():
    path = Path(__file__).resolve().parents[2] / "scripts" / "reencrypt_fields.py"
    spec = importlib.util.spec_from_file_location("reencrypt_fields", path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    in_models = {(t.name, c.name, c.type.context) for t in Base.metadata.tables.values() for c in t.columns
                 if isinstance(c.type, EncryptedString)}
    assert in_models == set(module.COLUMNS)
