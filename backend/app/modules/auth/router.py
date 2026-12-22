"""Auth and RBAC API endpoints."""

import time
import uuid

from fastapi import APIRouter, Body, Depends, Request, status
from fastapi.security import HTTPAuthorizationCredentials
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    bearer_scheme,
    get_client_ip,
    get_current_user,
    require_permission,
)
from app.core.ratelimit import issue_ws_ticket
from app.core.security import decode_token
from app.modules.auth import service
from app.modules.auth.schemas import (
    ChangePasswordRequest,
    LoginRequest,
    LogoutRequest,
    LogoutResponse,
    OtpRequest,
    OtpResponse,
    PatientSignupRequest,
    RefreshRequest,
    RolePermissionsUpdate,
    RoleRead,
    TokenResponse,
    UserMeResponse,
    WsTicketResponse,
)

router = APIRouter(tags=["Auth & RBAC"])


@router.post("/auth/signup", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def signup_patient(
    payload: PatientSignupRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Self-service patient account registration; always assigns the 'patient' role."""
    return await service.signup_patient(
        db,
        payload=payload,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/auth/login", response_model=TokenResponse)
async def login(
    payload: LoginRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Authenticate staff or patient using password, OTP, or biometric token."""
    return await service.authenticate_user(
        db,
        payload=payload,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.post("/auth/otp", response_model=OtpResponse)
async def otp_action(
    payload: OtpRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> OtpResponse:
    """Send or verify a patient OTP challenge."""
    ip = get_client_ip(request)
    if payload.action == "send":
        return await service.send_otp(db, phone=payload.phone, ip_address=ip)
    return await service.verify_otp_challenge(
        db,
        phone=payload.phone,
        otp=payload.otp or "",
        ip_address=ip,
    )


@router.post("/auth/refresh", response_model=TokenResponse)
async def refresh(
    payload: RefreshRequest,
    request: Request,
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Rotate refresh token and issue a fresh JWT pair."""
    return await service.refresh_access_token(
        db,
        refresh_token_str=payload.refresh_token,
        ip_address=get_client_ip(request),
    )


@router.post("/auth/logout", response_model=LogoutResponse)
async def logout(
    request: Request,
    payload: LogoutRequest | None = Body(default=None),
    credentials: HTTPAuthorizationCredentials | None = Depends(bearer_scheme),
    db: AsyncSession = Depends(get_db),
) -> LogoutResponse:
    """Revoke refresh token family and clear active WebSocket cache."""
    actor: CurrentUser | None = None
    if credentials and credentials.credentials:
        try:
            token_payload = decode_token(credentials.credentials)
            if token_payload.get("type") == "access" and token_payload.get("sub"):
                actor = await service.get_active_user_context(
                    db, uuid.UUID(str(token_payload["sub"]))
                )
        except Exception:
            actor = None
    revoked = await service.logout_user(
        db,
        refresh_token_str=payload.refresh_token if payload else None,
        actor=actor,
        ip_address=get_client_ip(request),
    )
    return LogoutResponse(status="logged_out", revoked_tokens=revoked)


@router.post("/ws/ticket", response_model=WsTicketResponse)
async def create_ws_ticket(
    current_user: CurrentUser = Depends(get_current_user),
) -> WsTicketResponse:
    """Mint a short-lived single-use WebSocket connection ticket."""
    exp = current_user.ws_token_exp or (int(time.time()) + 1800)
    ticket = await issue_ws_ticket(user_id=current_user.id, token_exp=exp)
    return WsTicketResponse(
        ticket=ticket,
        expires_in=max(5, int(settings.WS_TICKET_TTL_SECONDS)),
    )


@router.post("/auth/change-password", response_model=TokenResponse)
async def change_password(
    payload: ChangePasswordRequest,
    request: Request,
    current_user: CurrentUser = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Change current user's password, clear must_change_password, and revoke prior refresh tokens."""
    return await service.change_password(
        db,
        actor=current_user,
        current_password=payload.current_password,
        new_password=payload.new_password,
        ip_address=get_client_ip(request),
        user_agent=request.headers.get("user-agent"),
    )


@router.get("/auth/me", response_model=UserMeResponse)
async def me(current_user: CurrentUser = Depends(get_current_user)) -> UserMeResponse:
    """Return authenticated user profile and effective permissions."""
    return UserMeResponse(
        id=current_user.id,
        username=current_user.username,
        role=current_user.role,
        admin_level=current_user.admin_level,
        staff_id=current_user.staff_id,
        patient_id=current_user.patient_id,
        permissions=sorted(current_user.permissions),
        must_change_password=current_user.must_change_password,
    )


@router.get("/roles", response_model=list[RoleRead])
async def list_roles(
    _current_user: CurrentUser = Depends(require_permission("roles:read")),
    db: AsyncSession = Depends(get_db),
) -> list[RoleRead]:
    """List all roles and their assigned permissions."""
    return await service.list_roles_with_permissions(db)


@router.put("/roles/{role_id}/permissions", response_model=RoleRead)
async def set_role_permissions(
    role_id: uuid.UUID,
    payload: RolePermissionsUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("roles:write")),
    db: AsyncSession = Depends(get_db),
) -> RoleRead:
    """Update the permission codes assigned to a role."""
    return await service.update_role_permissions(
        db,
        role_id=role_id,
        permission_codes=payload.permissions,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
