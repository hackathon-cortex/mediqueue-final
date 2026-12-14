"""Pytest fixtures for HMS backend."""

from collections.abc import AsyncGenerator, Callable, Coroutine
from typing import Any

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine

from app.core.config import settings
from app.core.db import Base, get_db, set_session_factory_override
from app.main import app
from app.modules.auth.service import _RATE_BUCKETS
from seed.seed_core import DEV_DEFAULT_PASSWORD, SEED_USERS, seed_core_data

TEST_DB_URL = settings.TEST_DATABASE_URL or "sqlite+aiosqlite:///:memory:"
settings.BCRYPT_ROUNDS = 4


@pytest.fixture
async def db_session() -> AsyncGenerator[AsyncSession, None]:
    """Create a fresh isolated database schema and seeded core data per test."""
    engine = create_async_engine(TEST_DB_URL, echo=False)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    session_factory = async_sessionmaker(
        bind=engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )

    set_session_factory_override(session_factory)
    _RATE_BUCKETS.clear()
    try:
        async with session_factory() as session:
            await seed_core_data(session)
            yield session
    finally:
        set_session_factory_override(None)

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
