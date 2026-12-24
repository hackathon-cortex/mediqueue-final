"""Async Alembic environment configuration."""

import asyncio
import logging
from logging.config import fileConfig

from sqlalchemy import pool, text
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from alembic import context
from app.core.audit import AuditLog  # noqa: F401
from app.core.config import settings
from app.core.db import Base
from app.core.ids import IdSequenceCounter  # noqa: F401
from app.modules.admin import models as admin_models  # noqa: F401
from app.modules.ai import models as ai_models  # noqa: F401
from app.modules.appointments import models as appointments_models  # noqa: F401
from app.modules.auth import models as auth_models  # noqa: F401
from app.modules.beds import models as beds_models  # noqa: F401
from app.modules.billing import models as billing_models  # noqa: F401
from app.modules.clinical import models as clinical_models  # noqa: F401
from app.modules.icu import models as icu_models  # noqa: F401
from app.modules.lab import models as lab_models  # noqa: F401
from app.modules.notifications import models as notifications_models  # noqa: F401
from app.modules.patients import models as patients_models  # noqa: F401
from app.modules.pharmacy import models as pharmacy_models  # noqa: F401
from app.modules.prescriptions import models as prescriptions_models  # noqa: F401
from app.modules.radiology import models as radiology_models  # noqa: F401
from app.modules.scheduling import models as scheduling_models  # noqa: F401
from app.modules.staff import models as staff_models  # noqa: F401

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name, disable_existing_loggers=False)
    logging.getLogger("alembic").propagate = False
    logging.getLogger("sqlalchemy.engine").propagate = False

config.set_main_option("sqlalchemy.url", settings.DATABASE_URL)

target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Run migrations in 'offline' mode."""
    url = config.get_main_option("sqlalchemy.url")
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    """Execute migrations synchronously over an async connection."""
    if connection.dialect.name == "postgresql":
        connection.execute(
            text(
                "CREATE TABLE IF NOT EXISTS alembic_version "
                "(version_num VARCHAR(128) NOT NULL, "
                "CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num))"
            )
        )
        connection.execute(
            text("ALTER TABLE alembic_version ALTER COLUMN version_num TYPE VARCHAR(128)")
        )
        connection.commit()
    context.configure(connection=connection, target_metadata=target_metadata)

    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    """Create async engine and run migrations."""
    connectable = async_engine_from_config(
        config.get_section(config.config_ini_section, {}),
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    async with connectable.connect() as connection:
        await connection.run_sync(do_run_migrations)

    await connectable.dispose()


def run_migrations_online() -> None:
    """Run migrations in 'online' mode."""
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
