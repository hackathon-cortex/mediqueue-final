"""Auth and RBAC business logic."""

import logging
import uuid
from datetime import datetime, timedelta, timezone

import jwt
from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.ratelimit import enforce_rate_limit, invalidate_ws_user_cache
from app.core.security import (
    create_access_token,
    create_phone_verification_token,
    create_refresh_token,
    decode_token,
    generate_otp,
    hash_biometric_token,
    hash_otp,
    hash_password,
    verify_biometric_token,
    verify_password,
)
from app.modules.auth.models import (
    OtpChallenge,
    Permission,
    RefreshToken,
    Role,
    RolePermission,
    UserAccount,
)
from app.modules.auth.schemas import (
    LoginRequest,
    OtpResponse,
    PatientSignupRequest,
    RoleRead,
    TokenResponse,
)

logger = logging.getLogger("hms.auth")


def _ensure_aware_utc(dt: datetime | None) -> datetime | None:
    if dt is None:
        return None
    if dt.tzinfo is None:
        return dt.replace(tzinfo=timezone.utc)
    return dt


async def get_role_permissions_map(db: AsyncSession, role_id: uuid.UUID) -> list[str]:
    """Return sorted permission codes assigned to a role."""
    stmt = (
        select(Permission.code)
        .join(RolePermission, RolePermission.permission_id == Permission.id)
        .where(
            RolePermission.role_id == role_id,
            RolePermission.is_deleted.is_(False),
            Permission.is_deleted.is_(False),
        )
    )
    res = await db.execute(stmt)
    return sorted(set(res.scalars().all()))


async def get_active_user_context(db: AsyncSession, user_id: uuid.UUID) -> CurrentUser | None:
    """Resolve CurrentUser context from user_id if active and not deleted."""
    stmt = (
        select(UserAccount, Role.name)
        .join(Role, UserAccount.role_id == Role.id)
        .where(
            UserAccount.id == user_id,
            UserAccount.is_deleted.is_(False),
            UserAccount.is_active.is_(True),
            Role.is_deleted.is_(False),
        )
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        return None
    user, role_name = row
    perms = await get_role_permissions_map(db, user.role_id)
    return CurrentUser(
        id=user.id,
        username=user.username,
        role=role_name,
        admin_level=user.admin_level,
        staff_id=user.staff_id,
        patient_id=user.patient_id,
        permissions=frozenset(perms),
        must_change_password=bool(user.must_change_password),
    )


async def create_user_account(
    db: AsyncSession,
    *,
    username: str,
    role_name: str,
    password: str | None = None,
    phone: str | None = None,
    email: str | None = None,
    admin_level: str | None = None,
    staff_id: uuid.UUID | None = None,
    patient_id: uuid.UUID | None = None,
    biometric_token: str | None = None,
) -> UserAccount:
    """Create a new UserAccount for a role. Used by staff, patient, and seed services."""
    role = (
        await db.execute(select(Role).where(Role.name == role_name, Role.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if role is None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown role: {role_name}",
        )

    existing = (
        await db.execute(
            select(UserAccount).where(
                UserAccount.username == username,
                UserAccount.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Username already exists",
        )

    user = UserAccount(
        username=username,
        phone=phone,
        email=email,
        password_hash=hash_password(password) if password else None,
        biometric_token_hash=hash_biometric_token(biometric_token) if biometric_token else None,
        role_id=role.id,
        admin_level=admin_level,
        staff_id=staff_id,
        patient_id=patient_id,
        is_active=True,
    )
    db.add(user)
    await db.flush()
    return user


def _normalize_auth_phone(phone: str) -> str:
    """Normalize Indian/E.164 phone strings consistently for OTP and account uniqueness."""
    import re

    cleaned = re.sub(r"[\s\-()]", "", phone.strip())
    if not cleaned:
        return phone.strip()
    if cleaned.startswith("+"):
        return cleaned
    if len(cleaned) == 10 and cleaned.isdigit():
        return f"+91{cleaned}"
    return cleaned


async def link_user_patient_id(
    db: AsyncSession,
    phone: str,
    patient_id: uuid.UUID,
    *,
    verified_claim: bool = False,
    user_id: uuid.UUID | None = None,
) -> uuid.UUID | None:
    """Link patient_id to a UserAccount ONLY after a verified phone/identity claim."""
    if not verified_claim:
        return None
    norm_phone = _normalize_auth_phone(phone)
    if user_id is not None:
        stmt = select(UserAccount).where(
            UserAccount.id == user_id,
            UserAccount.is_deleted.is_(False),
        )
    else:
        stmt = select(UserAccount).where(
            UserAccount.phone == norm_phone,
            UserAccount.is_deleted.is_(False),
        )
    user = (await db.execute(stmt)).scalar_one_or_none()
    if user is None:
        return None
    if user.patient_id is not None and user.patient_id != patient_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="User account is already linked to a different patient record",
        )
    if user.patient_id is None:
        user.patient_id = patient_id
        await db.flush()
    return user.id


async def check_phone_available(
    db: AsyncSession,
    *,
    phone: str,
    exclude_user_id: uuid.UUID | None = None,
) -> str:
    """Ensure a normalized phone number is not already used by another active UserAccount."""
    norm_phone = _normalize_auth_phone(phone)
    stmt = select(UserAccount).where(
        UserAccount.phone == norm_phone,
        UserAccount.is_deleted.is_(False),
    )
    if exclude_user_id is not None:
        stmt = stmt.where(UserAccount.id != exclude_user_id)
    existing = (await db.execute(stmt)).scalar_one_or_none()
    if existing is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this phone number already exists",
        )
    return norm_phone


async def update_user_phone(db: AsyncSession, *, user_id: uuid.UUID, new_phone: str) -> None:
    """Atomically update UserAccount.phone after verifying uniqueness."""
    norm_phone = await check_phone_available(db, phone=new_phone, exclude_user_id=user_id)
    user = await db.get(UserAccount, user_id)
    if user is not None and not user.is_deleted:
        user.phone = norm_phone
        await db.flush()


async def verify_phone_token(
    db: AsyncSession,
    *,
    verification_token: str,
    phone: str,
) -> str:
    """Validate an OTP phone_verification JWT and matching verified OtpChallenge row."""
    norm_phone = _normalize_auth_phone(phone)
    try:
        payload = decode_token(verification_token)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired phone verification token",
        ) from exc

    if payload.get("type") != "phone_verification" or not payload.get("sub"):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone verification token",
        )
    token_phone = _normalize_auth_phone(str(payload.get("phone") or ""))
    if token_phone != norm_phone:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Verification token does not match phone number",
        )
    try:
        challenge_id = uuid.UUID(str(payload["sub"]))
    except ValueError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid phone verification challenge reference",
        ) from exc

    challenge = (
        await db.execute(
            select(OtpChallenge).where(
                OtpChallenge.id == challenge_id,
                OtpChallenge.phone == norm_phone,
                OtpChallenge.is_deleted.is_(False),
                OtpChallenge.verified_at.is_not(None),
            )
        )
    ).scalar_one_or_none()
    if challenge is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Phone OTP verification not found or incomplete",
        )
    return norm_phone


async def _issue_tokens(
    db: AsyncSession,
    *,
    user: UserAccount,
    role_name: str,
    permissions: list[str],
    family_id: uuid.UUID | None = None,
) -> TokenResponse:
    access_token = create_access_token(
        user_id=user.id,
        role=role_name,
        admin_level=user.admin_level,
    )
    refresh_token, jti, expires_at = create_refresh_token(user_id=user.id)
    db.add(
        RefreshToken(
            user_id=user.id,
            family_id=family_id or uuid.uuid4(),
            token_jti=jti,
            expires_at=expires_at,
        )
    )
    user.last_login_at = datetime.now(timezone.utc)
    user.failed_login_attempts = 0
    user.locked_until = None
    await db.flush()

    return TokenResponse(
        access_token=access_token,
        refresh_token=refresh_token,
        expires_in=settings.ACCESS_TOKEN_EXPIRE_MINUTES * 60,
        user_id=user.id,
        username=user.username,
        role=role_name,
        admin_level=user.admin_level,
        staff_id=user.staff_id,
        patient_id=user.patient_id,
        permissions=permissions,
        must_change_password=bool(user.must_change_password),
    )


async def change_password(
    db: AsyncSession,
    *,
    actor: CurrentUser,
    current_password: str,
    new_password: str,
    ip_address: str,
    user_agent: str | None = None,
) -> TokenResponse:
    """Verify current password, update hash, clear must_change_password, revoke refresh tokens."""
    row = (
        await db.execute(
            select(UserAccount, Role.name)
            .join(Role, UserAccount.role_id == Role.id)
            .where(
                UserAccount.id == actor.id,
                UserAccount.is_deleted.is_(False),
                UserAccount.is_active.is_(True),
            )
        )
    ).first()
    if row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User account missing")

    user, role_name = row
    if not user.password_hash or not verify_password(current_password, user.password_hash):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Current password is incorrect",
        )
    if new_password == current_password:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="New password must differ from current password",
        )

    now = datetime.now(timezone.utc)
    user.password_hash = hash_password(new_password)
    user.must_change_password = False

    active_tokens = (
        await db.execute(
            select(RefreshToken).where(
                RefreshToken.user_id == user.id,
                RefreshToken.revoked_at.is_(None),
                RefreshToken.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    for rt in active_tokens:
        rt.revoked_at = now

    await db.flush()
    perms = await get_role_permissions_map(db, user.role_id)
    tokens = await _issue_tokens(db, user=user, role_name=role_name, permissions=perms)
    await write_audit(
        db,
        user_id=user.id,
        user_role=role_name,
        action="password_changed",
        entity_type="user_account",
        entity_id=user.id,
        after={"must_change_password": False, "revoked_refresh_tokens": len(active_tokens)},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    await invalidate_ws_user_cache(user.id)
    return tokens


async def send_otp(
    db: AsyncSession,
    *,
    phone: str,
    ip_address: str,
) -> OtpResponse:
    """Generate and persist a short-lived OTP challenge with sliding-window rate limiting."""
    norm_phone = _normalize_auth_phone(phone)
    await enforce_rate_limit(
        f"otp:{norm_phone}",
        max_hits=settings.OTP_RATE_LIMIT_MAX,
        window_seconds=settings.OTP_RATE_LIMIT_WINDOW_SECONDS,
        fail_closed=True,
    )
    otp = generate_otp(6)
    challenge = OtpChallenge(
        phone=norm_phone,
        otp_hash=hash_otp(norm_phone, otp),
        expires_at=datetime.now(timezone.utc) + timedelta(minutes=10),
    )
    db.add(challenge)
    await db.flush()

    if settings.APP_ENV == "development":
        logger.warning("[DEV OTP] phone=%s otp=%s", norm_phone, otp)
        print(f"[DEV OTP] phone={norm_phone} otp={otp}", flush=True)

    await write_audit(
        db,
        user_id=None,
        user_role=None,
        action="otp_sent",
        entity_type="otp_challenge",
        entity_id=challenge.id,
        after={"phone": norm_phone},
        ip_address=ip_address,
    )
    await db.commit()
    return OtpResponse(status="otp_sent", phone=norm_phone, verified=False)


async def verify_otp_challenge(
    db: AsyncSession,
    *,
    phone: str,
    otp: str,
    ip_address: str,
    issue_tokens_if_user_exists: bool = True,
) -> OtpResponse:
    """Verify the latest unverified OTP challenge for a phone number."""
    norm_phone = _normalize_auth_phone(phone)
    stmt = (
        select(OtpChallenge)
        .where(
            OtpChallenge.phone == norm_phone,
            OtpChallenge.is_deleted.is_(False),
            OtpChallenge.verified_at.is_(None),
        )
        .order_by(OtpChallenge.created_at.desc())
        .limit(1)
    )
    challenge = (await db.execute(stmt)).scalar_one_or_none()
    now = datetime.now(timezone.utc)

    if challenge is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="No active OTP challenge")

    expires_at = _ensure_aware_utc(challenge.expires_at)
    if expires_at is not None and expires_at < now:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="OTP expired")

    if challenge.attempts >= 5:
        raise HTTPException(status_code=status.HTTP_429_TOO_MANY_REQUESTS, detail="OTP attempts exceeded")

    if challenge.otp_hash != hash_otp(norm_phone, otp):
        challenge.attempts += 1
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid OTP")

    challenge.verified_at = now
    await db.flush()

    verification_token = create_phone_verification_token(
        phone=norm_phone,
        challenge_id=challenge.id,
    )

    tokens: TokenResponse | None = None
    if issue_tokens_if_user_exists:
        user_row = (
            await db.execute(
                select(UserAccount, Role.name)
                .join(Role, UserAccount.role_id == Role.id)
                .where(
                    UserAccount.phone == norm_phone,
                    UserAccount.is_deleted.is_(False),
                    UserAccount.is_active.is_(True),
                )
            )
        ).first()
        if user_row is not None:
            user, role_name = user_row
            perms = await get_role_permissions_map(db, user.role_id)
            tokens = await _issue_tokens(db, user=user, role_name=role_name, permissions=perms)

    await write_audit(
        db,
        user_id=tokens.user_id if tokens else None,
        user_role=tokens.role if tokens else None,
        action="otp_verified",
        entity_type="otp_challenge",
        entity_id=challenge.id,
        after={"phone": norm_phone, "user_linked": tokens is not None},
        ip_address=ip_address,
    )
    await db.commit()
    return OtpResponse(
        status="verified",
        phone=norm_phone,
        verified=True,
        verification_token=verification_token,
        tokens=tokens,
    )


async def signup_patient(
    db: AsyncSession,
    *,
    payload: PatientSignupRequest,
    ip_address: str,
    user_agent: str | None,
) -> TokenResponse:
    """Register a new patient user account after verifying phone OTP, then issue JWT tokens."""
    from app.modules.patients.service import register_patient_for_signup

    await enforce_rate_limit(
        f"signup:{ip_address}",
        max_hits=settings.OTP_RATE_LIMIT_MAX,
        window_seconds=settings.OTP_RATE_LIMIT_WINDOW_SECONDS,
        fail_closed=True,
    )
    email_norm = payload.email.strip().lower()
    norm_phone = await verify_phone_token(
        db,
        verification_token=payload.verification_token,
        phone=payload.phone,
    )

    dup_user = (
        await db.execute(
            select(UserAccount).where(
                or_(UserAccount.username == email_norm, UserAccount.email == email_norm),
                UserAccount.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if dup_user is not None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="An account with this email already exists",
        )

    await check_phone_available(db, phone=norm_phone)

    user = await create_user_account(
        db,
        username=email_norm,
        role_name="patient",
        password=payload.password,
        email=email_norm,
        phone=norm_phone,
    )
    patient_id, patient_code, norm_phone = await register_patient_for_signup(
        db,
        user_id=user.id,
        full_name=payload.full_name.strip(),
        phone=norm_phone,
        age=payload.age,
        gender=payload.gender,
        ip_address=ip_address,
    )
    user.patient_id = patient_id
    user.phone = norm_phone
    await db.flush()

    perms = await get_role_permissions_map(db, user.role_id)
    tokens = await _issue_tokens(db, user=user, role_name="patient", permissions=perms)
    await write_audit(
        db,
        user_id=user.id,
        user_role="patient",
        action="signup",
        entity_type="user_account",
        entity_id=user.id,
        after={
            "username": user.username,
            "role": "patient",
            "patient_id": str(patient_id),
            "patient_code": patient_code,
        },
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


async def authenticate_user(
    db: AsyncSession,
    *,
    payload: LoginRequest,
    ip_address: str,
    user_agent: str | None,
) -> TokenResponse:
    """Authenticate via password, OTP, or biometric token with rate limiting and failed-attempt lockout."""
    rate_subject = payload.phone or payload.username or "anon"
    await enforce_rate_limit(
        f"login:{ip_address}:{rate_subject}",
        max_hits=settings.LOGIN_RATE_LIMIT_MAX,
        window_seconds=settings.LOGIN_RATE_LIMIT_WINDOW_SECONDS,
        fail_closed=True,
    )
    now = datetime.now(timezone.utc)

    if payload.mode == "otp":
        if not payload.phone or not payload.otp:
            raise HTTPException(
                status_code=status.HTTP_400_BAD_REQUEST,
                detail="Phone and OTP are required",
            )
        otp_res = await verify_otp_challenge(
            db,
            phone=payload.phone,
            otp=payload.otp,
            ip_address=ip_address,
            issue_tokens_if_user_exists=True,
        )
        if otp_res.tokens is None:
            raise HTTPException(
                status_code=status.HTTP_404_NOT_FOUND,
                detail="No user account linked to this phone number",
            )
        return otp_res.tokens

    if not payload.username:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Username is required",
        )

    stmt = (
        select(UserAccount, Role.name)
        .join(Role, UserAccount.role_id == Role.id)
        .where(
            UserAccount.username == payload.username,
            UserAccount.is_deleted.is_(False),
        )
    )
    row = (await db.execute(stmt)).first()
    if row is None:
        await write_audit(
            db,
            user_id=None,
            user_role=None,
            action="login_failed",
            entity_type="user_account",
            entity_id=payload.username,
            after={"reason": "unknown_user"},
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.commit()
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    user, role_name = row

    if not user.is_active:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Account is disabled")

    locked_until = _ensure_aware_utc(user.locked_until)
    if locked_until is not None and locked_until > now:
        raise HTTPException(
            status_code=status.HTTP_423_LOCKED,
            detail="Account temporarily locked due to failed login attempts",
        )

    authenticated = False
    if payload.mode == "password":
        authenticated = bool(
            payload.password and user.password_hash and verify_password(payload.password, user.password_hash)
        )
    elif payload.mode == "biometric":
        authenticated = bool(
            payload.biometric_token
            and verify_biometric_token(payload.biometric_token, user.biometric_token_hash)
        )

    if not authenticated:
        user.failed_login_attempts += 1
        if user.failed_login_attempts >= settings.LOGIN_MAX_ATTEMPTS:
            user.locked_until = now + timedelta(minutes=settings.LOGIN_LOCKOUT_MINUTES)
        await write_audit(
            db,
            user_id=user.id,
            user_role=role_name,
            action="login_failed",
            entity_type="user_account",
            entity_id=user.id,
            after={
                "mode": payload.mode,
                "failed_attempts": user.failed_login_attempts,
                "locked": user.locked_until is not None,
            },
            ip_address=ip_address,
            user_agent=user_agent,
        )
        await db.commit()
        if user.locked_until is not None and user.locked_until > now:
            raise HTTPException(
                status_code=status.HTTP_423_LOCKED,
                detail="Account locked after maximum failed login attempts",
            )
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid credentials")

    perms = await get_role_permissions_map(db, user.role_id)
    tokens = await _issue_tokens(db, user=user, role_name=role_name, permissions=perms)
    await write_audit(
        db,
        user_id=user.id,
        user_role=role_name,
        action="login",
        entity_type="user_account",
        entity_id=user.id,
        after={"mode": payload.mode},
        ip_address=ip_address,
        user_agent=user_agent,
    )
    await db.commit()
    return tokens


async def refresh_access_token(
    db: AsyncSession,
    *,
    refresh_token_str: str,
    ip_address: str,
) -> TokenResponse:
    """Validate and rotate a refresh token with token-family reuse detection."""
    try:
        payload = decode_token(refresh_token_str)
    except jwt.PyJWTError as exc:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Invalid or expired refresh token",
        ) from exc

    if payload.get("type") != "refresh" or not payload.get("jti") or not payload.get("sub"):
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Invalid refresh token")

    jti = payload["jti"]
    stored = (
        await db.execute(
            select(RefreshToken).where(
                RefreshToken.token_jti == jti,
                RefreshToken.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    now = datetime.now(timezone.utc)
    if stored is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token revoked")

    if stored.revoked_at is not None:
        # Refresh token reuse detected -> revoke entire token family immediately!
        family_tokens = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.family_id == stored.family_id,
                    RefreshToken.revoked_at.is_(None),
                    RefreshToken.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for ft in family_tokens:
            ft.revoked_at = now
        await write_audit(
            db,
            user_id=stored.user_id,
            user_role=None,
            action="refresh_token_reuse_detected",
            entity_type="user_account",
            entity_id=stored.user_id,
            after={"family_id": str(stored.family_id), "revoked_count": len(family_tokens)},
            ip_address=ip_address,
        )
        await db.commit()
        await invalidate_ws_user_cache(stored.user_id)
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Refresh token reuse detected; session revoked",
        )

    expires_at = _ensure_aware_utc(stored.expires_at)
    if expires_at is not None and expires_at < now:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="Refresh token expired")

    user_row = (
        await db.execute(
            select(UserAccount, Role.name)
            .join(Role, UserAccount.role_id == Role.id)
            .where(
                UserAccount.id == stored.user_id,
                UserAccount.is_deleted.is_(False),
                UserAccount.is_active.is_(True),
            )
        )
    ).first()
    if user_row is None:
        raise HTTPException(status_code=status.HTTP_401_UNAUTHORIZED, detail="User inactive")

    user, role_name = user_row
    perms = await get_role_permissions_map(db, user.role_id)
    tokens = await _issue_tokens(
        db,
        user=user,
        role_name=role_name,
        permissions=perms,
        family_id=stored.family_id,
    )
    new_payload = decode_token(tokens.refresh_token)
    stored.revoked_at = now
    stored.replaced_by_jti = str(new_payload.get("jti") or "")
    await write_audit(
        db,
        user_id=user.id,
        user_role=role_name,
        action="token_refresh",
        entity_type="user_account",
        entity_id=user.id,
        ip_address=ip_address,
    )
    await db.commit()
    return tokens


async def logout_user(
    db: AsyncSession,
    *,
    refresh_token_str: str | None,
    actor: CurrentUser | None,
    ip_address: str,
) -> int:
    """Revoke refresh token family (or all active tokens for actor) and invalidate WS cache."""
    now = datetime.now(timezone.utc)
    revoked_count = 0
    audit_user_id: uuid.UUID | None = actor.id if actor else None
    audit_role: str | None = actor.role if actor else None

    if refresh_token_str:
        try:
            payload = decode_token(refresh_token_str)
        except jwt.PyJWTError as exc:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            ) from exc
        if payload.get("type") != "refresh" or not payload.get("jti"):
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Invalid refresh token",
            )
        stored = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.token_jti == payload["jti"],
                    RefreshToken.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if stored is None:
            raise HTTPException(
                status_code=status.HTTP_401_UNAUTHORIZED,
                detail="Refresh token not found",
            )
        audit_user_id = stored.user_id
        family_tokens = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.family_id == stored.family_id,
                    RefreshToken.revoked_at.is_(None),
                    RefreshToken.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for ft in family_tokens:
            ft.revoked_at = now
            revoked_count += 1
    elif actor is not None:
        user_tokens = (
            await db.execute(
                select(RefreshToken).where(
                    RefreshToken.user_id == actor.id,
                    RefreshToken.revoked_at.is_(None),
                    RefreshToken.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        for ut in user_tokens:
            ut.revoked_at = now
            revoked_count += 1
    else:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Authentication or refresh_token required",
        )

    if audit_user_id is not None:
        await write_audit(
            db,
            user_id=audit_user_id,
            user_role=audit_role,
            action="logout",
            entity_type="user_account",
            entity_id=audit_user_id,
            after={"revoked_tokens": revoked_count},
            ip_address=ip_address,
        )
        await invalidate_ws_user_cache(audit_user_id)
    await db.commit()
    return revoked_count


async def list_roles_with_permissions(db: AsyncSession) -> list[RoleRead]:
    """Return all active roles and their permission codes."""
    roles = (
        await db.execute(select(Role).where(Role.is_deleted.is_(False)).order_by(Role.name))
    ).scalars().all()
    result: list[RoleRead] = []
    for role in roles:
        perms = await get_role_permissions_map(db, role.id)
        result.append(
            RoleRead(
                id=role.id,
                name=role.name,
                description=role.description,
                is_system=role.is_system,
                permissions=perms,
            )
        )
    return result


async def update_role_permissions(
    db: AsyncSession,
    *,
    role_id: uuid.UUID,
    permission_codes: list[str],
    actor: CurrentUser,
    ip_address: str,
) -> RoleRead:
    """Replace the permission set on a role and record an audit entry."""
    role = (
        await db.execute(select(Role).where(Role.id == role_id, Role.is_deleted.is_(False)))
    ).scalar_one_or_none()
    if role is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Role not found")

    before_perms = await get_role_permissions_map(db, role.id)

    perms = (
        await db.execute(
            select(Permission).where(
                Permission.code.in_(permission_codes),
                Permission.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    found_codes = {p.code for p in perms}
    unknown = sorted(set(permission_codes) - found_codes)
    if unknown:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=f"Unknown permission codes: {', '.join(unknown)}",
        )

    now = datetime.now(timezone.utc)
    all_links = (
        await db.execute(
            select(RolePermission).where(RolePermission.role_id == role.id)
        )
    ).scalars().all()
    link_by_perm = {link.permission_id: link for link in all_links}
    desired_perm_ids = {perm.id for perm in perms}

    for link in all_links:
        if link.permission_id not in desired_perm_ids and not link.is_deleted:
            link.is_deleted = True
            link.deleted_at = now
            link.deleted_by = actor.id
        elif link.permission_id in desired_perm_ids and link.is_deleted:
            link.is_deleted = False
            link.deleted_at = None
            link.deleted_by = None

    for perm in perms:
        if perm.id not in link_by_perm:
            db.add(RolePermission(role_id=role.id, permission_id=perm.id))

    await db.flush()
    after_perms = sorted(found_codes)
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="role_permissions",
        entity_id=role.id,
        before={"permissions": before_perms},
        after={"permissions": after_perms},
        ip_address=ip_address,
    )
    await db.commit()
    return RoleRead(
        id=role.id,
        name=role.name,
        description=role.description,
        is_system=role.is_system,
        permissions=after_perms,
    )
