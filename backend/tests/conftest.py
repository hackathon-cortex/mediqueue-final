"""Pytest fixtures for HMS backend (SQLite fast-path + Alembic-migrated PostgreSQL mode)."""

import asyncio
import os
import subprocess
import sys
from collections.abc import AsyncGenerator, Callable, Coroutine
from pathlib import Path
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

os.environ.setdefault("APP_ENV", "development")
os.environ.setdefault("DEBUG", "true")

from app.core.config import settings
from app.core.db import Base, get_db, set_session_factory_override
from app.core.ratelimit import clear_in_memory_rate_limits
from app.main import app
from seed.seed_core import DEV_DEFAULT_PASSWORD, SEED_USERS, seed_core_data

TEST_DB_URL = settings.TEST_DATABASE_URL or "sqlite+aiosqlite:///:memory:"
IS_POSTGRES = TEST_DB_URL.startswith("postgresql")
settings.BCRYPT_ROUNDS = 4


async def _prepare_postgres_schema() -> None:
    """Drop and recreate the public schema cleanly, then run `alembic upgrade head`."""
    engine = create_async_engine(TEST_DB_URL, echo=False)
    async with engine.begin() as conn:
        await conn.execute(text("DROP SCHEMA IF EXISTS public CASCADE"))
        await conn.execute(text("CREATE SCHEMA public"))
    await engine.dispose()

    backend_dir = Path(__file__).resolve().parents[1]
    env = os.environ.copy()
    env["DATABASE_URL"] = TEST_DB_URL
    proc = subprocess.run(
        [sys.executable, "-m", "alembic", "upgrade", "head"],
        cwd=str(backend_dir),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode != 0:
        raise RuntimeError(
            f"alembic upgrade head failed on TEST_DATABASE_URL:\n{proc.stdout}\n{proc.stderr}"
        )


@pytest.fixture(scope="session")
def _pg_migrated_schema() -> None:
    """Apply Alembic migrations once per test session when testing against PostgreSQL."""
    if IS_POSTGRES:
        asyncio.run(_prepare_postgres_schema())


@pytest.fixture
async def db_session(_pg_migrated_schema: None) -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh isolated database state and seeded core data per test."""
    engine = create_async_engine(TEST_DB_URL, echo=False)
    if not IS_POSTGRES:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.create_all)
    else:
        async with engine.begin() as conn:
            tables = (
                await conn.execute(
                    text(
                        "SELECT tablename FROM pg_tables "
                        "WHERE schemaname = 'public' AND tablename <> 'alembic_version'"
                    )
                )
            ).scalars().all()
            if tables:
                quoted = ", ".join(f'"{t}"' for t in tables)
                await conn.execute(text(f"TRUNCATE TABLE {quoted} RESTART IDENTITY CASCADE"))
            seqs = (
                await conn.execute(
                    text("SELECT sequencename FROM pg_sequences WHERE schemaname = 'public'")
                )
            ).scalars().all()
            for seq_name in seqs:
                await conn.execute(text(f'ALTER SEQUENCE "{seq_name}" RESTART WITH 1'))

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    set_session_factory_override(session_factory)
    clear_in_memory_rate_limits()
    try:
        async with session_factory() as session:
            await seed_core_data(session)
            yield session
    finally:
        set_session_factory_override(None)

    if not IS_POSTGRES:
        async with engine.begin() as conn:
            await conn.run_sync(Base.metadata.drop_all)
    await engine.dispose()


@pytest.fixture
async def client(db_session: AsyncSession) -> AsyncGenerator[AsyncClient, None]:
    """Return an async HTTP test client wired to the isolated test DB session."""

    async def _override_get_db() -> AsyncGenerator[AsyncSession, None]:
        yield db_session

    app.dependency_overrides[get_db] = _override_get_db
    transport = ASGITransport(app=app)
    async with AsyncClient(transport=transport, base_url="http://test") as async_client:
        yield async_client
    app.dependency_overrides.clear()


@pytest.fixture
def auth_headers_for(
    client: AsyncClient,
) -> Callable[[str], Coroutine[Any, Any, dict[str, str]]]:
    """Helper fixture returning a function to authenticate as any seeded role."""
    cache: dict[str, dict[str, str]] = {}

    async def _get_headers(role: str) -> dict[str, str]:
        if role in cache:
            return cache[role]
        user = next(u for u in SEED_USERS if u["role"] == role)
        res = await client.post(
            "/api/v1/auth/login",
            json={
                "mode": "password",
                "username": user["username"],
                "password": DEV_DEFAULT_PASSWORD,
            },
        )
        assert res.status_code == 200, res.text
        token = res.json()["access_token"]
        headers = {"Authorization": f"Bearer {token}"}
        cache[role] = headers
        return headers

    return _get_headers


@pytest.fixture
def verify_phone_otp(
    client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> Callable[[str], Coroutine[Any, Any, str]]:
    """Helper fixture that completes /auth/otp send+verify and returns a verification_token."""
    import logging
    import re

    async def _verify(phone: str) -> str:
        caplog.clear()
        caplog.set_level(logging.WARNING, logger="hms.auth")
        send_res = await client.post("/api/v1/auth/otp", json={"action": "send", "phone": phone})
        assert send_res.status_code == 200, send_res.text
        matches = re.findall(r"otp=(\d{6})", caplog.text)
        assert matches, "Expected [DEV OTP] log output"
        otp_code = matches[-1]
        verify_res = await client.post(
            "/api/v1/auth/otp",
            json={"action": "verify", "phone": phone, "otp": otp_code},
        )
        assert verify_res.status_code == 200, verify_res.text
        token = verify_res.json().get("verification_token")
        assert token
        return token

    return _verify


@pytest.fixture
def claim_patient_for(
    client: AsyncClient,
    verify_phone_otp: Callable[[str], Coroutine[Any, Any, str]],
) -> Callable[[dict[str, str], str, str], Coroutine[Any, Any, None]]:
    """Helper fixture that claims an existing PAT- record for a patient account via verified OTP."""

    async def _claim(patient_headers: dict[str, str], patient_code: str, phone: str) -> None:
        v_token = await verify_phone_otp(phone)
        res = await client.post(
            "/api/v1/patients/claim",
            headers=patient_headers,
            json={"patient_code": patient_code, "verification_token": v_token},
        )
        assert res.status_code == 200, res.text

    return _claim
