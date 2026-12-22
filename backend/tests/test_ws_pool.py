"""BUG-001 WebSocket pool exhaustion and per-user connection cap regression tests."""

import time

import pytest
from httpx import ASGITransport, AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker, create_async_engine
from starlette.websockets import WebSocketDisconnect

from app.core.config import settings
from app.core.db import get_db, set_session_factory_override
from app.main import app
from seed.seed_core import DEV_DEFAULT_PASSWORD
from tests.ws_helpers import AsyncWebSocketSession


@pytest.mark.asyncio
async def test_ws_per_user_cap_4429(client: AsyncClient) -> None:
    """Connecting more than WS_MAX_CONNECTIONS_PER_USER sockets for one user closes excess with 4429."""
    login = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "doctor@roshanhospital.in",
            "password": DEV_DEFAULT_PASSWORD,
        },
    )
    assert login.status_code == 200
    token = login.json()["access_token"]

    sockets: list[AsyncWebSocketSession] = []
    cap = settings.WS_MAX_CONNECTIONS_PER_USER
    try:
        for _ in range(cap):
            ws = AsyncWebSocketSession(
                app,
                "/ws/queue",
                headers={"Authorization": f"Bearer {token}"},
            )
            await ws.connect()
            sockets.append(ws)

        excess = AsyncWebSocketSession(
            app,
            "/ws/queue",
            headers={"Authorization": f"Bearer {token}"},
        )
        with pytest.raises(WebSocketDisconnect) as exc_info:
            await excess.connect()
        assert exc_info.value.code == 4429
    finally:
        for ws in sockets:
            await ws.close()


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_ws_does_not_exhaust_pg_pool(monkeypatch) -> None:
    """With pool_size=2/max_overflow=0, 10 open WS sockets must not block subsequent REST requests."""
    if not settings.TEST_DATABASE_URL.startswith("postgresql"):
        pytest.skip("PostgreSQL TEST_DATABASE_URL not configured")

    tiny_engine = create_async_engine(
        settings.TEST_DATABASE_URL,
        pool_size=2,
        max_overflow=0,
        pool_timeout=2,
        echo=False,
    )
    tiny_factory = async_sessionmaker(
        bind=tiny_engine,
        class_=AsyncSession,
        expire_on_commit=False,
        autoflush=False,
    )
    set_session_factory_override(tiny_factory)
    monkeypatch.setattr(settings, "WS_MAX_CONNECTIONS_PER_USER", 20)

    async def _override_db():
        async with tiny_factory() as sess:
            yield sess

    app.dependency_overrides[get_db] = _override_db
    sockets: list[AsyncWebSocketSession] = []
    try:
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            login = await c.post(
                "/api/v1/auth/login",
                json={
                    "mode": "password",
                    "username": "admin@roshanhospital.in",
                    "password": DEV_DEFAULT_PASSWORD,
                },
            )
            assert login.status_code == 200
            token = login.json()["access_token"]

            for _ in range(10):
                ws = AsyncWebSocketSession(
                    app,
                    "/ws/queue",
                    headers={"Authorization": f"Bearer {token}"},
                )
                await ws.connect()
                sockets.append(ws)

            t0 = time.perf_counter()
            res = await c.get("/api/v1/patients?q=aaa", headers={"Authorization": f"Bearer {token}"})
            elapsed = time.perf_counter() - t0
            assert res.status_code == 200
            assert elapsed < 1.0
    finally:
        for ws in sockets:
            await ws.close()
        app.dependency_overrides.clear()
        set_session_factory_override(None)
        await tiny_engine.dispose()
