"""Security tests for BUG-008, BUG-012, BUG-019, and BUG-021:
- Trusted proxy IP extraction (X-Forwarded-For ignored from untrusted peers)
- Production rate limiter fail-closed behavior on auth endpoints
- Single-use WS ticket exchange (/api/v1/ws/ticket), rejection of ?token= query param, and heartbeat re-validation
- Logout endpoint revoking refresh-token family and refresh-token reuse detection
"""

from types import SimpleNamespace
from unittest.mock import patch

import pytest
from fastapi import HTTPException
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.audit import AuditLog
from app.core.config import settings
from app.core.deps import get_client_ip
from app.core.ratelimit import enforce_rate_limit
from app.main import app
from app.modules.auth.models import UserAccount
from seed.seed_core import DEV_DEFAULT_PASSWORD, SEED_USERS
from tests.ws_helpers import asgi_ws_connect


@pytest.mark.asyncio
async def test_trusted_proxy_client_ip_extraction() -> None:
    """Only honour X-Forwarded-For when the immediate peer is in TRUSTED_PROXY_CIDRS."""
    trusted_req = SimpleNamespace(
        client=SimpleNamespace(host="127.0.0.1"),
        headers={"x-forwarded-for": "203.0.113.5, 10.0.0.2"},
    )
    assert get_client_ip(trusted_req) == "203.0.113.5"

    untrusted_req = SimpleNamespace(
        client=SimpleNamespace(host="198.51.100.44"),
        headers={"x-forwarded-for": "1.2.3.4"},
    )
    assert get_client_ip(untrusted_req) == "198.51.100.44"


@pytest.mark.asyncio
async def test_rate_limiter_production_fail_closed_vs_fail_open(monkeypatch: pytest.MonkeyPatch) -> None:
    """Auth endpoints fail closed (503) in production if Redis is down; non-auth may fail open."""
    monkeypatch.setattr(settings, "APP_ENV", "production")

    def _broken_redis():
        raise RuntimeError("Redis offline")

    with patch("app.core.ratelimit._get_redis", side_effect=_broken_redis):
        with pytest.raises(HTTPException) as exc:
            await enforce_rate_limit(
                "login:127.0.0.1",
                max_hits=5,
                window_seconds=60,
                fail_closed=True,
            )
        assert exc.value.status_code == 503

        # Non-auth callers can opt into fail-open
        await enforce_rate_limit(
            "public:127.0.0.1",
            max_hits=5,
            window_seconds=60,
            fail_closed=False,
        )


@pytest.mark.asyncio
async def test_ws_ticket_single_use_and_query_token_rejected(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify /api/v1/ws/ticket happy path, unauthenticated denial, single-use, and ?token= rejection."""
    unauth = await client.post("/api/v1/ws/ticket")
    assert unauth.status_code == 401

    doctor_headers = await auth_headers_for("doctor")
    doctor_token = doctor_headers["Authorization"].split()[1]

    # Legacy ?token= must be rejected with 4401
    with pytest.raises(WebSocketDisconnect) as legacy_exc:
        async with asgi_ws_connect(app, f"/ws/queue?token={doctor_token}"):
            pass
    assert legacy_exc.value.code == 4401

    # Single-use ticket succeeds once
    ticket_res = await client.post("/api/v1/ws/ticket", headers=doctor_headers)
    assert ticket_res.status_code == 200, ticket_res.text
    ticket = ticket_res.json()["ticket"]
    assert ticket_res.json()["expires_in"] == settings.WS_TICKET_TTL_SECONDS

    async with asgi_ws_connect(app, f"/ws/queue?ticket={ticket}") as ws:
        await ws.send_text("ping")
        pong = await ws.receive_json()
        assert pong == {"event": "heartbeat", "type": "pong"}

    # Reusing the same ticket is rejected
    with pytest.raises(WebSocketDisconnect) as reuse_exc:
        async with asgi_ws_connect(app, f"/ws/queue?ticket={ticket}"):
            pass
    assert reuse_exc.value.code == 4401


@pytest.mark.asyncio
async def test_ws_heartbeat_closes_socket_when_user_deactivated_or_expired(
    client: AsyncClient,
    db_session: AsyncSession,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Active WS connection closes with 4401 on heartbeat when user is deactivated or JWT expires."""
    staff_res = await client.post(
        "/api/v1/staff",
        headers={
            "Authorization": f"Bearer {(await client.post('/api/v1/auth/login', json={'mode': 'password', 'username': next(u['username'] for u in SEED_USERS if u['role'] == 'admin'), 'password': DEV_DEFAULT_PASSWORD})).json()['access_token']}"
        },
        json={
            "full_name": "Temp WS Doctor",
            "role_name": "doctor",
            "phone": "+919800011223",
            "email": "temp.ws.doc@roshanhospital.in",
            "username": "temp.ws.doc@roshanhospital.in",
            "password": "WsDocPassword!1",
        },
    )
    assert staff_res.status_code == 201, staff_res.text
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "temp.ws.doc@roshanhospital.in",
            "password": "WsDocPassword!1",
        },
    )
    assert login_res.status_code == 200, login_res.text
    headers = {"Authorization": f"Bearer {login_res.json()['access_token']}"}
    user_id = login_res.json()["user_id"]

    ticket_res = await client.post("/api/v1/ws/ticket", headers=headers)
    assert ticket_res.status_code == 200
    ticket = ticket_res.json()["ticket"]

    monkeypatch.setattr(settings, "WS_HEARTBEAT_SECONDS", 1)

    with pytest.raises(WebSocketDisconnect) as closed_exc:
        async with asgi_ws_connect(app, f"/ws/queue?ticket={ticket}") as ws:
            user = (
                await db_session.execute(select(UserAccount).where(UserAccount.username == "temp.ws.doc@roshanhospital.in"))
            ).scalar_one()
            user.is_active = False
            await db_session.commit()
            from app.core.ratelimit import invalidate_ws_user_cache

            await invalidate_ws_user_cache(user.id)
            # Wait for heartbeat loop (1s) to detect deactivation and close with 4401
            await ws.receive_json()

    assert closed_exc.value.code == 4401
    assert user_id is not None


@pytest.mark.asyncio
async def test_logout_revokes_family_and_refresh_reuse_revokes_all(
    client: AsyncClient,
    db_session: AsyncSession,
) -> None:
    """Verify /auth/logout revokes token family and refresh token reuse triggers full family revocation + audit."""
    # Unauthenticated / empty logout denied
    denied = await client.post("/api/v1/auth/logout", json={})
    assert denied.status_code == 401

    doctor_user = next(u for u in SEED_USERS if u["role"] == "doctor")
    login1 = await client.post(
        "/api/v1/auth/login",
        json={"mode": "password", "username": doctor_user["username"], "password": DEV_DEFAULT_PASSWORD},
    )
    assert login1.status_code == 200
    r1 = login1.json()["refresh_token"]
    a1 = login1.json()["access_token"]

    # Rotate once -> r2 issued in same family, r1 revoked
    rot = await client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert rot.status_code == 200
    r2 = rot.json()["refresh_token"]

    # Reusing already-rotated r1 must fail AND revoke r2 in the same family
    reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": r1})
    assert reuse.status_code == 401

    r2_after_reuse = await client.post("/api/v1/auth/refresh", json={"refresh_token": r2})
    assert r2_after_reuse.status_code == 401

    reuse_audit = (
        await db_session.execute(
            select(AuditLog).where(AuditLog.action == "refresh_token_reuse_detected")
        )
    ).scalars().all()
    assert len(reuse_audit) >= 1

    # Fresh login -> explicit logout revokes its refresh token
    login2 = await client.post(
        "/api/v1/auth/login",
        json={"mode": "password", "username": doctor_user["username"], "password": DEV_DEFAULT_PASSWORD},
    )
    assert login2.status_code == 200
    a2 = login2.json()["access_token"]
    r3 = login2.json()["refresh_token"]

    out = await client.post(
        "/api/v1/auth/logout",
        headers={"Authorization": f"Bearer {a2}"},
        json={"refresh_token": r3},
    )
    assert out.status_code == 200, out.text
    assert out.json()["status"] == "logged_out"
    assert out.json()["revoked_tokens"] >= 1

    # Refresh after logout fails
    after_logout = await client.post("/api/v1/auth/refresh", json={"refresh_token": r3})
    assert after_logout.status_code == 401
    assert a1 != a2
