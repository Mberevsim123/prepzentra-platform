import os

os.environ.setdefault("DATABASE_URL", "sqlite://")

from fastapi.testclient import TestClient

from app.main import app


def test_liveness() -> None:
    response = TestClient(app).get("/health/live")
    assert response.status_code == 200
    assert response.json() == {"status": "ok"}


def test_readiness_does_not_expose_dependency_errors(monkeypatch) -> None:
    from app import main

    def fail(*args, **kwargs):
        raise RuntimeError("private connection details")

    monkeypatch.setattr(main.engine, "connect", fail)
    response = TestClient(app).get("/health/ready")
    assert response.status_code == 503
    assert response.json() == {"status": "unavailable"}
