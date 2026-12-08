"""Catalogue authorization, publication and constraints against PostgreSQL."""

import os
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from fastapi.testclient import TestClient
from redis import Redis
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.core.database import SessionLocal
from app.core.security import hash_token
from app.modules.catalogue.models import Category, Product, ProductFile
from app.modules.identity.models import Permission, Role, RolePermission, Session, User, UserRole

pytestmark = pytest.mark.skipif(
    not os.getenv("DATABASE_URL", "").startswith("postgresql") or not os.getenv("REDIS_URL"),
    reason="Requires PostgreSQL and Redis",
)
ORIGIN = {"Origin": "http://localhost:3000"}


@pytest.fixture
def actors():
    from app.main import app

    redis = Redis.from_url(os.environ["REDIS_URL"])
    redis.delete("rate:api:testclient")
    with SessionLocal.begin() as db:
        tokens = {}
        for kind, permissions in (
            ("editor", ["catalogue.edit"]),
            ("publisher", ["catalogue.publish"]),
            ("customer", []),
        ):
            user = User(
                email=f"{uuid.uuid4()}@example.com",
                password_hash="test",
                status="active",
                verified_at=datetime.now(UTC),
            )
            role = Role(name=f"test-{kind}-{uuid.uuid4()}")
            db.add_all([user, role])
            db.flush()
            db.add(UserRole(user_id=user.id, role_id=role.id))
            for name in permissions:
                permission = db.scalar(select(Permission).where(Permission.name == name))
                if permission is None:
                    permission = Permission(name=name)
                    db.add(permission)
                    db.flush()
                db.add(RolePermission(role_id=role.id, permission_id=permission.id))
            token, csrf = str(uuid.uuid4()), str(uuid.uuid4())
            db.add(
                Session(
                    user_id=user.id,
                    token_hash=hash_token(token),
                    csrf_hash=hash_token(csrf),
                    expires_at=datetime.now(UTC) + timedelta(hours=1),
                    mfa_verified=kind != "customer",
                )
            )
            tokens[kind] = (token, csrf)
    clients = {}
    for kind, (token, csrf) in tokens.items():
        client = TestClient(app)
        client.cookies.set("pz_session", token)
        client.headers.update({**ORIGIN, "X-CSRF-Token": csrf})
        clients[kind] = client
    yield clients
    for client in clients.values():
        client.close()
    redis.close()


def test_publication_requires_permission_latest_clean_file_and_rights(actors):
    editor, publisher, customer = (actors[k] for k in ("editor", "publisher", "customer"))
    tag = uuid.uuid4().hex
    category = editor.post(
        "/api/v1/admin/categories", json={"name": "Books", "slug": f"books-{tag}"}
    )
    assert category.status_code == 201, category.text
    product = editor.post(
        "/api/v1/admin/products",
        json={
            "category_id": category.json()["id"],
            "title": "Nursing practice questions",
            "slug": f"nursing-{tag}",
            "description": "Exam preparation",
            "price_kobo": 1500,
        },
    )
    assert product.status_code == 201, product.text
    product_id = product.json()["id"]
    # Publishers may inspect drafts, but cannot change their content.
    assert publisher.get("/api/v1/admin/categories").status_code == 200
    assert publisher.get(f"/api/v1/admin/categories/{category.json()['id']}").status_code == 200
    assert publisher.get("/api/v1/admin/products").status_code == 200
    assert publisher.get(f"/api/v1/admin/products/{product_id}").status_code == 200
    assert customer.get(f"/api/v1/admin/products/{product_id}").status_code == 403
    assert publisher.delete(f"/api/v1/admin/products/{product_id}").status_code == 403
    assert customer.post(f"/api/v1/admin/products/{product_id}/submit").status_code == 403
    assert editor.post(f"/api/v1/admin/products/{product_id}/submit").status_code == 200
    assert editor.post(f"/api/v1/admin/products/{product_id}/publish").status_code == 403
    assert publisher.post(f"/api/v1/admin/products/{product_id}/publish").status_code == 409
    assert (
        publisher.post(
            f"/api/v1/admin/products/{product_id}/rights",
            json={"status": "licensed", "evidence_reference": "licence document 1"},
        ).status_code
        == 201
    )
    with SessionLocal.begin() as db:
        db.add(
            ProductFile(
                product_id=uuid.UUID(product_id),
                version=1,
                object_key=f"quarantine/{tag}/1",
                sha256="0" * 64,
                size_bytes=100,
                scan_status="pending",
                sanitized=False,
            )
        )
    assert publisher.post(f"/api/v1/admin/products/{product_id}/publish").status_code == 409
    with SessionLocal.begin() as db:
        old = db.scalar(
            select(ProductFile).where(
                ProductFile.product_id == uuid.UUID(product_id), ProductFile.version == 1
            )
        )
        old.scan_status, old.sanitized = "clean", True
        db.add(
            ProductFile(
                product_id=uuid.UUID(product_id),
                version=2,
                object_key=f"quarantine/{tag}/2",
                sha256="1" * 64,
                size_bytes=100,
                scan_status="pending",
                sanitized=False,
            )
        )
    assert publisher.post(f"/api/v1/admin/products/{product_id}/publish").status_code == 409
    with SessionLocal.begin() as db:
        latest = db.scalar(
            select(ProductFile).where(
                ProductFile.product_id == uuid.UUID(product_id), ProductFile.version == 2
            )
        )
        latest.scan_status, latest.sanitized = "clean", True
    assert publisher.post(f"/api/v1/admin/products/{product_id}/publish").status_code == 200
    assert customer.get(f"/api/v1/products/nursing-{tag}").status_code == 200
    results = customer.get("/api/v1/search", params={"q": "nursing"})
    assert results.status_code == 200, results.text
    assert product_id in str(results.json())
    assert (
        publisher.post(
            f"/api/v1/admin/products/{product_id}/rights",
            json={"status": "revoked", "evidence_reference": "licence revoked"},
        ).status_code
        == 201
    )
    assert customer.get(f"/api/v1/products/nursing-{tag}").status_code == 404
    assert product_id not in str(customer.get("/api/v1/search", params={"q": "nursing"}).json())


def test_catalogue_database_constraints_and_cycle_rejected(actors):
    editor = actors["editor"]
    tag = uuid.uuid4().hex
    parent = editor.post(
        "/api/v1/admin/categories", json={"name": "Parent", "slug": f"parent-{tag}"}
    ).json()
    child = editor.post(
        "/api/v1/admin/categories",
        json={"name": "Child", "slug": f"child-{tag}", "parent_id": parent["id"]},
    ).json()
    assert (
        editor.put(
            f"/api/v1/admin/categories/{parent['id']}",
            json={"name": "Parent", "slug": parent["slug"], "parent_id": child["id"]},
        ).status_code
        == 400
    )
    assert (
        editor.post(
            "/api/v1/admin/categories", json={"name": "Duplicate", "slug": parent["slug"]}
        ).status_code
        == 409
    )
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.add(
            Product(
                category_id=uuid.UUID(parent["id"]),
                title="Invalid",
                slug=f"bad-{tag}",
                price_kobo=-1,
                status="draft",
            )
        )
        db.flush()
    with pytest.raises(IntegrityError), SessionLocal.begin() as db:
        db.add(Category(name="Duplicate", slug=parent["slug"]))
        db.flush()
