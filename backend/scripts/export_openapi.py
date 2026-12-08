"""Export the OpenAPI contract to docs/api/openapi.json (the published, backward-compatibility baseline)."""

from __future__ import annotations

import json
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
os.environ.setdefault("EXPOSE_DOCS", "true")

from app.main import app  # noqa: E402

out = Path(__file__).resolve().parents[2] / "docs" / "api" / "openapi.json"
out.write_text(json.dumps(app.openapi(), indent=2, sort_keys=True) + "\n")
print(f"wrote {out} ({len(app.openapi()['paths'])} paths)")
