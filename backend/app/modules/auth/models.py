"""Auth ORM models: roles, permissions, user accounts, refresh tokens, OTP challenges."""

import uuid
from datetime import datetime

from sqlalchemy import (
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin

ALL_ROLES: tuple[str, ...] = (
    "patient",
    "front_desk",
    "opd_nurse",
    "icu_nurse",
    "doctor",
    "lab_staff",
    "lab_doctor",
    "radiology_staff",
    "radiologist",
    "pharmacist",
    "bed_manager",
    "housekeeping",
    "billing",
    "admin",
)

ADMIN_LEVELS: tuple[str, ...] = (
    "super_admin",
    "medical_director",
    "operations_manager",
    "finance_head",
    "department_head",
)


class Role(Base, BaseModelMixin):
    """System role definition."""

    __tablename__ = "roles"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")
    is_system: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)


class Permission(Base, BaseModelMixin):
    """Granular permission code."""

    __tablename__ = "permissions"

    code: Mapped[str] = mapped_column(String(100), unique=True, nullable=False)
    module: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False, default="")


class RolePermission(Base, BaseModelMixin):
    """Mapping between roles and permissions."""

    __tablename__ = "role_permissions"
    __table_args__ = (UniqueConstraint("role_id", "permission_id", name="uq_role_permission"),)

    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("roles.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    permission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("permissions.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )


class UserAccount(Base, BaseModelMixin):
    """Login account linked to either a staff member or a patient."""

    __tablename__ = "user_accounts"
    __table_args__ = (
        Index(
            "uq_user_accounts_active_phone",
            "phone",
            unique=True,
            sqlite_where=text("is_deleted = 0 AND phone IS NOT NULL"),
            postgresql_where=text("is_deleted = false AND phone IS NOT NULL"),
        ),
    )

    username: Mapped[str] = mapped_column(String(120), unique=True, nullable=False)
    phone: Mapped[str | None] = mapped_column(String(32), nullable=True, index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    password_hash: Mapped[str | None] = mapped_column(String(255), nullable=True)
    biometric_token_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)

    role_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("roles.id"),
        nullable=False,
        index=True,
    )
    admin_level: Mapped[str | None] = mapped_column(String(64), nullable=True)
    staff_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_user_accounts_staff_id", ondelete="RESTRICT", use_alter=True),
        nullable=True,
        index=True,
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "patients.id", name="fk_user_accounts_patient_id", ondelete="RESTRICT", use_alter=True
        ),
        nullable=True,
        index=True,
    )

    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    must_change_password: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)
    failed_login_attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    locked_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RefreshToken(Base, BaseModelMixin):
    """Persisted refresh token JTI for rotation and revocation."""

    __tablename__ = "refresh_tokens"

    user_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("user_accounts.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    family_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True), nullable=False, default=uuid.uuid4, index=True
    )
    token_jti: Mapped[str] = mapped_column(String(64), unique=True, nullable=False)
    replaced_by_jti: Mapped[str | None] = mapped_column(String(64), nullable=True)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class OtpChallenge(Base, BaseModelMixin):
    """One-time password challenge for patient login/verification."""

    __tablename__ = "otp_challenges"

    phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    otp_hash: Mapped[str] = mapped_column(String(128), nullable=False)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    attempts: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
