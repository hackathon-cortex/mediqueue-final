"""Pydantic schemas for authentication, OTP, and RBAC."""

import uuid
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field


class LoginRequest(BaseModel):
    """Login request supporting password, patient OTP, or biometric token."""

    mode: Literal["password", "otp", "biometric"] = "password"
    username: str | None = Field(default=None, max_length=120)
    password: str | None = Field(default=None, max_length=128)
    phone: str | None = Field(default=None, max_length=32)
    otp: str | None = Field(default=None, max_length=12)
    biometric_token: str | None = Field(default=None, max_length=256)


class PatientSignupRequest(BaseModel):
    """Self-service patient registration payload; role is always fixed to 'patient'."""

    model_config = ConfigDict(extra="forbid")

    full_name: str = Field(min_length=2, max_length=160)
    phone: str = Field(min_length=6, max_length=32)
    email: str = Field(min_length=5, max_length=255, pattern=r"^[^@\s]+@[^@\s]+\.[^@\s]+$")
    password: str = Field(min_length=8, max_length=128)
    verification_token: str = Field(min_length=10, max_length=2000)
    age: int | None = Field(default=None, ge=0, le=130)
    gender: str = Field(default="other", pattern="^(male|female|other)$")


class TokenResponse(BaseModel):
    """Access and refresh JWT pair with user metadata."""

    access_token: str
    refresh_token: str
    token_type: str = "bearer"
    expires_in: int
    user_id: uuid.UUID
    username: str
    role: str
    admin_level: str | None = None
    staff_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    permissions: list[str]
    must_change_password: bool = False


class ChangePasswordRequest(BaseModel):
    """Self-service password change request (clears must_change_password flag)."""

    current_password: str = Field(min_length=1, max_length=128)
    new_password: str = Field(min_length=8, max_length=128)


class RefreshRequest(BaseModel):
    """Refresh token rotation request."""

    refresh_token: str


class LogoutRequest(BaseModel):
    """Logout request revoking the presented refresh token and its token family."""

    refresh_token: str | None = None


class LogoutResponse(BaseModel):
    """Logout confirmation response."""

    status: str = "logged_out"
    revoked_tokens: int = 0


class WsTicketResponse(BaseModel):
    """Single-use WebSocket connection ticket."""

    ticket: str
    expires_in: int


class OtpRequest(BaseModel):
    """Send or verify patient OTP."""

    action: Literal["send", "verify"]
    phone: str = Field(min_length=6, max_length=32)
    otp: str | None = Field(default=None, max_length=12)


class OtpResponse(BaseModel):
    """OTP operation response."""

    status: str
    phone: str
    verified: bool = False
    verification_token: str | None = None
    tokens: TokenResponse | None = None


class UserMeResponse(BaseModel):
    """Authenticated current user details."""

    id: uuid.UUID
    username: str
    role: str
    admin_level: str | None = None
    staff_id: uuid.UUID | None = None
    patient_id: uuid.UUID | None = None
    permissions: list[str]
    must_change_password: bool = False


class PermissionRead(BaseModel):
    """Permission code schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    code: str
    module: str
    description: str


class RoleRead(BaseModel):
    """Role with assigned permission codes."""

    id: uuid.UUID
    name: str
    description: str
    is_system: bool
    permissions: list[str]


class RolePermissionsUpdate(BaseModel):
    """Update permission codes assigned to a role."""

    permissions: list[str]
