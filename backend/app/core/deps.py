"""FastAPI dependencies for authentication, permissions, and request metadata."""

import ipaddress
import uuid
from dataclasses import dataclass, replace

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_active_session_factory, get_db
from app.core.ratelimit import (
    consume_ws_ticket,
    get_cached_ws_user_active,
    set_cached_ws_user_active,
)
from app.core.security import decode_token

bearer_scheme = HTTPBearer(auto_error=False)


@dataclass(frozen=True)
class CurrentUser:
    """Authenticated user context injected into route handlers."""

    id: uuid.UUID
    username: str
    role: str
    admin_level: str | None
    staff_id: uuid.UUID | None
    patient_id: uuid.UUID | None
    permissions: frozenset[str]
    must_change_password: bool = False
    ws_token_exp: int | None = None

    def has_permission(self, code: str) -> bool:
        """Check whether the user possesses a given permission code."""
        if self.role == "admin" and self.admin_level == "super_admin":
            return True
        return code in self.permissions


def _is_trusted_proxy(peer_host: str) -> bool:
    if not peer_host:
        return False
    try:
        addr = ipaddress.ip_address(peer_host)
    except ValueError:
        return False
    return any(addr in net for net in settings.trusted_proxy_networks)


def get_client_ip(request: Request) -> str:
    """Extract client IP; honor X-Forwarded-For only when direct peer is a trusted proxy."""
    peer_host = request.client.host if request.client else ""
    if _is_trusted_proxy(peer_host):
        forwarded = request.headers.get("x-forwarded-for")
        if forwarded:
            first = forwarded.split(",")[0].strip()
            if first:
                return first
    if peer_host:
        return peer_host
    return "unknown"


async def get_current_user(
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> CurrentUser:
    """Validate Bearer JWT and return the active user with resolved permissions."""
    if credentials is None or not credentials.credentials:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication required",
        )

    try:
        payload = decode_token(credentials.credentials)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired token",
        ) from exc

    if payload.get("type") != "access" or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid access token",
        )

    try:
        user_id = uuid.UUID(payload["sub"])
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid subject identifier",
        ) from exc

    from app.modules.auth.service import get_active_user_context

    ctx = await get_active_user_context(db, user_id)
    if ctx is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="User account is inactive or missing",
        )
    exp_val = int(payload["exp"]) if isinstance(payload.get("exp"), (int, float)) else None
    return replace(ctx, ws_token_exp=exp_val)


def require_permission(permission_code: str):
    """Dependency factory enforcing that the current user holds a specific permission."""

    async def _dependency(
        current_user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        if not current_user.has_permission(permission_code):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing required permission: {permission_code}",
            )
        return current_user

    return _dependency


def require_any_permission(*permission_codes: str):
    """Dependency factory enforcing that the current user holds at least one listed permission."""

    async def _dependency(
        current_user: CurrentUser = Depends(get_current_user),
    ) -> CurrentUser:
        if not any(current_user.has_permission(code) for code in permission_codes):
            raise HTTPException(
                status_code=status.HTTP_403_FORBIDDEN,
                detail=f"Missing one of required permissions: {', '.join(permission_codes)}",
            )
        return current_user

    return _dependency


def _extract_ws_token(websocket: WebSocket) -> str | None:
    """Extract bearer JWT from Authorization header or Sec-WebSocket-Protocol (never ?token=)."""
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        scheme, _, value = auth_header.strip().partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()

    proto_header = websocket.headers.get("sec-websocket-protocol")
    if proto_header:
        parts = [p.strip() for p in proto_header.split(",") if p.strip()]
        for idx, part in enumerate(parts):
            if part.lower() == "bearer" and idx + 1 < len(parts):
                return parts[idx + 1]
    return None


async def is_ws_user_still_valid(user_id: uuid.UUID) -> bool:
    """Re-validate user active status via short-lived cache with DB fallback."""
    cached = await get_cached_ws_user_active(user_id)
    if cached is not None:
        return cached
    from app.modules.auth.service import get_active_user_context

    session_factory = get_active_session_factory()
    async with session_factory() as db:
        ctx = await get_active_user_context(db, user_id)
    is_valid = ctx is not None
    await set_cached_ws_user_active(user_id, is_valid)
    return is_valid


async def authenticate_websocket(
    websocket: WebSocket,
    required_permissions: tuple[str, ...],
) -> CurrentUser | None:
    """Validate single-use WS ticket or header/subprotocol JWT via short-lived DB session."""
    ticket = websocket.query_params.get("ticket")
    user_id: uuid.UUID | None = None
    token_exp: int | None = None

    if ticket is not None:
        redeemed = await consume_ws_ticket(ticket.strip())
        if redeemed is None:
            await websocket.close(code=4401)
            return None
        user_id, token_exp = redeemed
    else:
        token = _extract_ws_token(websocket)
        if not token:
            await websocket.close(code=4401)
            return None
        try:
            payload = decode_token(token)
        except jwt.PyJWTError:
            await websocket.close(code=4401)
            return None
        if payload.get("type") != "access" or not payload.get("sub"):
            await websocket.close(code=4401)
            return None
        try:
            user_id = uuid.UUID(str(payload["sub"]))
        except ValueError:
            await websocket.close(code=4401)
            return None
        exp_raw = payload.get("exp")
        token_exp = int(exp_raw) if isinstance(exp_raw, (int, float)) else None

    from app.modules.auth.service import get_active_user_context

    session_factory = get_active_session_factory()
    async with session_factory() as db:
        ctx = await get_active_user_context(db, user_id)

    if ctx is None:
        await websocket.close(code=4401)
        return None

    await set_cached_ws_user_active(ctx.id, True)

    if required_permissions and not any(ctx.has_permission(code) for code in required_permissions):
        await websocket.close(code=4403)
        return None

    return replace(ctx, ws_token_exp=token_exp)
