"""Security utilities: password hashing, JWT tokens, OTP, and biometric verification."""

import hashlib
import secrets
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any

import bcrypt
import jwt

from app.core.config import settings


def hash_password(password: str) -> str:
    """Hash a plaintext password using bcrypt."""
    salt = bcrypt.gensalt(rounds=settings.BCRYPT_ROUNDS)
    return bcrypt.hashpw(password.encode("utf-8"), salt).decode("utf-8")


def verify_password(password: str, password_hash: str) -> bool:
    """Verify a plaintext password against a stored bcrypt hash."""
    if not password_hash:
        return False
    return bcrypt.checkpw(password.encode("utf-8"), password_hash.encode("utf-8"))


def create_access_token(
    *,
    user_id: uuid.UUID,
    role: str,
    admin_level: str | None = None,
    expires_delta: timedelta | None = None,
) -> str:
    """Create a signed JWT access token."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES))
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "role": role,
        "admin_level": admin_level,
        "type": "access",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_refresh_token(
    *,
    user_id: uuid.UUID,
    jti: str | None = None,
    expires_delta: timedelta | None = None,
) -> tuple[str, str, datetime]:
    """Create a signed JWT refresh token and return (token, jti, expires_at)."""
    now = datetime.now(timezone.utc)
    expire = now + (expires_delta or timedelta(days=settings.REFRESH_TOKEN_EXPIRE_DAYS))
    token_jti = jti or str(uuid.uuid4())
    payload: dict[str, Any] = {
        "sub": str(user_id),
        "type": "refresh",
        "jti": token_jti,
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    token = jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)
    return token, token_jti, expire


def decode_token(token: str) -> dict[str, Any]:
    """Decode and verify a JWT token."""
    return jwt.decode(token, settings.SECRET_KEY, algorithms=[settings.JWT_ALGORITHM])


def create_phone_verification_token(*, phone: str, challenge_id: uuid.UUID) -> str:
    """Create a short-lived JWT proving OTP verification for a phone number."""
    now = datetime.now(timezone.utc)
    expire = now + timedelta(minutes=15)
    payload: dict[str, Any] = {
        "sub": str(challenge_id),
        "phone": phone,
        "type": "phone_verification",
        "jti": str(uuid.uuid4()),
        "iat": int(now.timestamp()),
        "exp": int(expire.timestamp()),
    }
    return jwt.encode(payload, settings.SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def generate_otp(length: int = 6) -> str:
    """Generate a numeric OTP code."""
    return "".join(str(secrets.randbelow(10)) for _ in range(length))


def hash_otp(phone: str, otp: str) -> str:
    """Hash an OTP scoped to phone number and secret key."""
    raw = f"{phone}:{otp}:{settings.SECRET_KEY}".encode()
    return hashlib.sha256(raw).hexdigest()


def verify_biometric_token(provided_token: str, stored_hash: str | None) -> bool:
    """Verify a biometric device token placeholder against a stored hash."""
    if not provided_token or not stored_hash:
        return False
    digest = hashlib.sha256(provided_token.encode("utf-8")).hexdigest()
    return secrets.compare_digest(digest, stored_hash)


def hash_biometric_token(raw_token: str) -> str:
    """Hash a biometric token for storage."""
    return hashlib.sha256(raw_token.encode("utf-8")).hexdigest()
