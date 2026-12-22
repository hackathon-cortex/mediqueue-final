"""Staff ORM models: master record, biometric attendance, shift/ward rosters, leave requests."""

import uuid
from datetime import date, datetime

from sqlalchemy import Date, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class Staff(Base, BaseModelMixin):
    """Hospital staff master record (doctors, nurses, technicians, admin, etc.)."""

    __tablename__ = "staff"

    staff_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("user_accounts.id", name="fk_staff_user_id", ondelete="RESTRICT", use_alter=True),
        nullable=True,
        index=True,
    )
    full_name: Mapped[str] = mapped_column(String(160), nullable=False)
    role_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    department: Mapped[str] = mapped_column(String(100), nullable=False, default="General")
    specialization: Mapped[str | None] = mapped_column(String(120), nullable=True)
    registration_number: Mapped[str | None] = mapped_column(String(100), nullable=True)
    phone: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    email: Mapped[str | None] = mapped_column(String(255), nullable=True)
    joining_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)


class BiometricAttendance(Base, BaseModelMixin):
    """Biometric device check-in / check-out event with calculated worked & overtime minutes."""

    __tablename__ = "biometric_attendance"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_biometric_attendance_staff_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    staff_code: Mapped[str] = mapped_column(String(32), nullable=False)
    device_id: Mapped[str] = mapped_column(String(64), nullable=False, default="BIO-GATE-1")
    event_type: Mapped[str] = mapped_column(String(16), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    worked_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    overtime_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=0)


class StaffRoster(Base, BaseModelMixin):
    """Shift & ward-wise nurse/staff roster assignment."""

    __tablename__ = "staff_rosters"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_staff_rosters_staff_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    role_name: Mapped[str] = mapped_column(String(64), nullable=False)
    shift: Mapped[str] = mapped_column(String(24), nullable=False)
    roster_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    ward_name: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(String(300), nullable=True)


class StaffLeaveRequest(Base, BaseModelMixin):
    """Staff leave request with admin approval, substitute suggestion, and patient reassignment."""

    __tablename__ = "staff_leave_requests"

    staff_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_staff_leave_requests_staff_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    start_date: Mapped[date] = mapped_column(Date, nullable=False)
    end_date: Mapped[date] = mapped_column(Date, nullable=False)
    reason: Mapped[str] = mapped_column(String(400), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    substitute_staff_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "staff.id", name="fk_staff_leave_requests_substitute_staff_id", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    reassigned_patients_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    decision_remarks: Mapped[str | None] = mapped_column(String(300), nullable=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
