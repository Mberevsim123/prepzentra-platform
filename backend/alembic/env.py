from alembic import context
from sqlalchemy import engine_from_config, pool

from app.core.config import Settings
from app.core.database import Base
from app.modules.catalogue import models as catalogue_models  # noqa: F401
from app.modules.content import models as content_models  # noqa: F401
from app.modules.identity import models  # noqa: F401

config = context.config
target_metadata = Base.metadata


def include_object(object_, name, type_, reflected, compare_to):
    # PostgreSQL normalizes expression text with casts and parentheses, which
    # Alembic cannot compare reliably. Migration tests inspect these indexes.
    return not (type_ == "index" and name in {
        "ix_products_search", "ix_jobs_search", "ix_pages_search"
    })


def run_migrations_offline() -> None:
    context.configure(
        url=Settings().database_url, target_metadata=target_metadata, literal_binds=True,
        include_object=include_object,
    )
    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online() -> None:
    section = config.get_section(config.config_ini_section) or {}
    section["sqlalchemy.url"] = Settings().database_url
    connectable = engine_from_config(section, prefix="sqlalchemy.", poolclass=pool.NullPool)
    with connectable.connect() as connection:
        context.configure(
            connection=connection, target_metadata=target_metadata, include_object=include_object
        )
        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
