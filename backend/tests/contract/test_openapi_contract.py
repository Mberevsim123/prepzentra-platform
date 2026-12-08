"""API contract tests (plan §20.3): schema validity, strict request bodies, consistent errors, compatibility."""

from __future__ import annotations

import json
from pathlib import Path

from tests.helpers import API, make_customer

SNAPSHOT = Path(__file__).resolve().parents[3] / "docs" / "api" / "openapi.json"


def _spec(client):
    r = client.get(API + "/openapi.json")
    assert r.status_code == 200
    return r.json()


def _resolve(spec, ref):
    node = spec
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node


def test_openapi_document_is_valid(client):
    spec = _spec(client)
    assert spec["openapi"].startswith("3.") and spec["info"]["title"] == "PrepZendra API"
    ops = [(m, p) for p, item in spec["paths"].items() for m in item]
    assert len(ops) > 80
    for path, item in spec["paths"].items():
        for method, op in item.items():
            assert op.get("responses"), (method, path)
            assert op.get("tags"), (method, path)


def test_request_bodies_forbid_unknown_fields(client):
    spec = _spec(client)
    for path, item in spec["paths"].items():
        for method, op in item.items():
            content = (op.get("requestBody") or {}).get("content", {})
            schema = content.get("application/json", {}).get("schema")
            if not schema:
                continue
            refs = [schema] if "$ref" in schema else [s for s in schema.get("anyOf", []) if "$ref" in s]
            for ref in refs:
                model = _resolve(spec, ref["$ref"])
                assert model.get("additionalProperties") is False, (method, path, ref["$ref"])


def test_error_envelope_is_consistent(client):
    c = make_customer(client)
    responses = [
        client.get(API + "/me"),                                          # 401
        c.get("/admin/users"),                                            # 403
        c.get("/orders/00000000-0000-4000-8000-000000000000"),           # 404
        c.post("/checkout", {}),                                          # 400 (missing key)
        c.patch("/me", {"unknown": 1}),                                   # 422
        client.get(API + "/products", params={"page_size": 0}),          # 422
        client.get(API + "/does-not-exist"),                              # 404 (router)
    ]
    for r in responses:
        body = r.json()
        assert set(body) == {"error"}, r.text
        assert {"code", "message", "correlation_id", "details"} <= set(body["error"])
        assert body["error"]["correlation_id"] == r.headers["x-request-id"]


def test_backward_compatibility_with_published_contract(client):
    """Every operation in the published snapshot must still exist (removals are breaking changes)."""
    assert SNAPSHOT.exists(), "docs/api/openapi.json snapshot missing — run scripts/export_openapi.py"
    published = json.loads(SNAPSHOT.read_text())
    current = _spec(client)
    missing = [(m, p) for p, item in published["paths"].items() for m in item
               if p not in current["paths"] or m not in current["paths"][p]]
    assert not missing, f"breaking change — operations removed: {missing}"


def test_money_fields_are_integers(client):
    spec = _spec(client)
    schemas = spec["components"]["schemas"]
    for name, schema in schemas.items():
        for prop, definition in (schema.get("properties") or {}).items():
            if prop.endswith("_kobo"):
                types = {definition.get("type")} | {s.get("type") for s in definition.get("anyOf", [])}
                assert "number" not in types and "integer" in types, (name, prop)
