import os
import uuid

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.exc import IntegrityError


def test_identity_constraints_on_postgresql() -> None:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires migrated PostgreSQL")
    engine = create_engine(url)
    first = uuid.uuid4()
    email = f"{uuid.uuid4()}@example.test"
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                    ),
                    {"id": first, "email": email},
                )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            text(
                                "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                            ),
                            {"id": uuid.uuid4(), "email": email},
                        )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            text(
                                "INSERT INTO user_roles (user_id, role_id) VALUES (:user_id, :role_id)"
                            ),
                            {"user_id": first, "role_id": uuid.uuid4()},
                        )
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def test_optional_user_profile_fields_on_postgresql() -> None:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires migrated PostgreSQL")
    engine = create_engine(url)
    user_id = uuid.uuid4()
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                connection.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                    ),
                    {"id": user_id, "email": f"{user_id}@example.test"},
                )
                row = connection.execute(
                    text("SELECT phone_number, region, state_of_origin FROM users WHERE id=:id"),
                    {"id": user_id},
                ).one()
                assert tuple(row) == (None, None, None)
                connection.execute(
                    text(
                        "UPDATE users SET phone_number=:phone, region=:region, state_of_origin=:state WHERE id=:id"
                    ),
                    {
                        "id": user_id,
                        "phone": "+2348012345678",
                        "region": "South West",
                        "state": "Lagos",
                    },
                )
                row = connection.execute(
                    text("SELECT phone_number, region, state_of_origin FROM users WHERE id=:id"),
                    {"id": user_id},
                ).one()
                assert tuple(row) == ("+2348012345678", "South West", "Lagos")
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def test_normalized_email_uniqueness_and_reverse_indexes_on_postgresql() -> None:
    from sqlalchemy import inspect

    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires migrated PostgreSQL")
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                email = f"{uuid.uuid4()}@example.com"
                connection.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                    ),
                    {"id": uuid.uuid4(), "email": email},
                )
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(
                            text(
                                "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                            ),
                            {"id": uuid.uuid4(), "email": f" {email.upper()} "},
                        )
                inspector = inspect(connection)
                for table, expected in (
                    ("users", "ux_users_email_normalized"),
                    ("user_roles", "ix_user_roles_role_id"),
                    ("role_permissions", "ix_role_permissions_permission_id"),
                    ("audit_events", "ix_audit_events_created_at"),
                ):
                    assert expected in {index["name"] for index in inspector.get_indexes(table)}
            finally:
                transaction.rollback()
    finally:
        engine.dispose()


def test_duplicate_user_role_is_rejected_on_postgresql() -> None:
    url = os.getenv("DATABASE_URL", "")
    if not url.startswith("postgresql"):
        pytest.skip("Requires migrated PostgreSQL")
    engine = create_engine(url)
    try:
        with engine.connect() as connection:
            transaction = connection.begin()
            try:
                user_id, role_id = uuid.uuid4(), uuid.uuid4()
                connection.execute(
                    text(
                        "INSERT INTO users (id, email, password_hash, status) VALUES (:id, :email, 'hash', 'active')"
                    ),
                    {"id": user_id, "email": f"{user_id}@example.com"},
                )
                connection.execute(
                    text("INSERT INTO roles (id, name) VALUES (:id, :name)"),
                    {"id": role_id, "name": str(role_id)},
                )
                values = {"user_id": user_id, "role_id": role_id}
                insert = text(
                    "INSERT INTO user_roles (user_id, role_id) VALUES (:user_id, :role_id)"
                )
                connection.execute(insert, values)
                with pytest.raises(IntegrityError):
                    with connection.begin_nested():
                        connection.execute(insert, values)
            finally:
                transaction.rollback()
    finally:
        engine.dispose()
