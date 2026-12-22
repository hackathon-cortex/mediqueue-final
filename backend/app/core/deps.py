"""FastAPI dependencies for authentication, permissions, and request metadata."""

import uuid
from dataclasses import dataclass

import jwt
from fastapi import Depends, HTTPException, Request, WebSocket, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_active_session_factory, get_db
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

    def has_permission(self, code: str) -> bool:
        """Check whether the user possesses a given permission code."""
        if self.role == "admin" and self.admin_level == "super_admin":
            return True
        return code in self.permissions


def get_client_ip(request: Request) -> str:
    """Extract client IP address from request headers or socket."""
    forwarded = request.headers.get("x-forwarded-for")
    if forwarded:
        return forwarded.split(",")[0].strip()
    if request.client:
        return request.client.host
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
    return ctx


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
    """Extract bearer JWT from Authorization header, ?token= query param, or Sec-WebSocket-Protocol."""
    auth_header = websocket.headers.get("authorization")
    if auth_header:
        scheme, _, value = auth_header.strip().partition(" ")
        if scheme.lower() == "bearer" and value.strip():
            return value.strip()

    query_token = websocket.query_params.get("token")
    if query_token and query_token.strip():
        return query_token.strip()

    proto_header = websocket.headers.get("sec-websocket-protocol")
    if proto_header:
        parts = [p.strip() for p in proto_header.split(",") if p.strip()]
        for idx, part in enumerate(parts):
            if part.lower() == "bearer" and idx + 1 < len(parts):
                return parts[idx + 1]
    return None


async def authenticate_websocket(
    websocket: WebSocket,
    required_permissions: tuple[str, ...],
) -> CurrentUser | None:
    """Validate WebSocket JWT/permissions using a short-lived DB session and return user context."""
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

    from app.modules.auth.service import get_active_user_context

    session_factory = get_active_session_factory()
    async with session_factory() as db:
        ctx = await get_active_user_context(db, user_id)

    if ctx is None:
        await websocket.close(code=4401)
        return None

    if required_permissions and not any(ctx.has_permission(code) for code in required_permissions):
        await websocket.close(code=4403)
        return None

    return ctx
