"""File inspection returns safe metadata only to MFA-verified editors."""
import uuid
from datetime import UTC, datetime
from types import SimpleNamespace

from fastapi.testclient import TestClient

from app.core.database import get_db
from app.main import app
from app.modules.catalogue.files import service
from app.modules.identity.errors import IdentityError
from app.modules.identity import policies


def test_file_inspection_enforces_permission_and_hides_storage_key(monkeypatch):
    product_id, file_id = uuid.uuid4(), uuid.uuid4()
    row = SimpleNamespace(
        id=file_id, product_id=product_id, version=1, size_bytes=42,
        scan_status="failed", sanitized=False, created_at=datetime.now(UTC),
        object_key="private-storage-key", sha256="private-hash",
    )
    auth = {"authenticated": True, "mfa": False, "permissions": {"catalogue.edit"}}

    def current_session(context, db):
        if not auth["authenticated"]:
            raise IdentityError(401, "Authentication required")
        return SimpleNamespace(mfa_verified=auth["mfa"], user_id=uuid.uuid4()), SimpleNamespace(id=uuid.uuid4())

    monkeypatch.setattr(service, "current_session", current_session)
    monkeypatch.setattr(policies.repository, "has_permission", lambda db, user, permission: permission in auth["permissions"])
    monkeypatch.setattr(service.catalogue, "require_item", lambda *args, **kwargs: object())
    monkeypatch.setattr(service.catalogue, "get_file", lambda *args, **kwargs: row)
    monkeypatch.setattr(service.repository, "list_files", lambda *args, **kwargs: [row])
    monkeypatch.setattr("app.main.rate_check", lambda *args: True)
    app.dependency_overrides[get_db] = lambda: object()
    try:
        with TestClient(app) as client:
            url = f"/api/v1/admin/files?product_id={product_id}"
            assert client.get(url).status_code == 403
            auth["mfa"] = True
            auth["permissions"] = set()
            assert client.get(url).status_code == 403
            auth["permissions"] = {"catalogue.publish"}
            response = client.get(url)
            assert response.status_code == 200
            assert response.json()[0]["scan_status"] == "failed"
            assert "object_key" not in response.json()[0]
            assert "sha256" not in response.json()[0]
            auth["permissions"] = {"catalogue.edit"}
            assert client.get(url).status_code == 200
            response = client.get(f"/api/v1/admin/files/{file_id}")
            assert response.status_code == 200
            assert response.json()["id"] == str(file_id)
            assert "private-storage-key" not in response.text
            assert client.get(f"{url}&limit=101").status_code == 422
            auth["authenticated"] = False
            assert client.get(url).status_code == 401
    finally:
        app.dependency_overrides.pop(get_db, None)
