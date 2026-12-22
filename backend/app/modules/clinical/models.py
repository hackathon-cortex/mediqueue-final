"""Clinical ORM models: VitalThresholdConfig, VitalRecord, Consultation."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class VitalThresholdConfig(Base, BaseModelMixin):
    """Admin-configurable critical vital ranges (REQUIRES CLINICAL SIGN-OFF)."""

    __tablename__ = "vital_threshold_configs"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="default_opd_vitals")
    bp_systolic_min: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    bp_systolic_max: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    bp_diastolic_max: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    pulse_min: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    pulse_max: Mapped[int] = mapped_column(Integer, nullable=False, default=130)
    temp_c_min: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("35.0"))
    temp_c_max: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("39.5"))
    spo2_min: Mapped[int] = mapped_column(Integer, nullable=False, default=92)
    sign_off_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="REQUIRES CLINICAL SIGN-OFF"
    )


class VitalRecord(Base, BaseModelMixin, ClinicalRecordMixin):
    """Vitals recorded by an OPD/ICU nurse for a visit."""

    __tablename__ = "vital_records"

    bp_systolic: Mapped[int] = mapped_column(Integer, nullable=False)
    bp_diastolic: Mapped[int] = mapped_column(Integer, nullable=False)
    pulse_bpm: Mapped[int] = mapped_column(Integer, nullable=False)
    temperature_c: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False)
    spo2_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    weight_kg: Mapped[Decimal | None] = mapped_column(Numeric(5, 1), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    critical_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    threshold_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="REQUIRES CLINICAL SIGN-OFF"
    )


class Consultation(Base, BaseModelMixin, ClinicalRecordMixin):
    """Doctor consultation record with diagnosis, notes, and multiple order intents."""

    __tablename__ = "consultations"

    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_consultations_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    diagnosis: Mapped[str] = mapped_column(String(500), nullable=False)
    clinical_notes: Mapped[str | None] = mapped_column(String(2000), nullable=True)
    orders_summary: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    follow_up_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    disposition: Mapped[str] = mapped_column(String(32), nullable=False, default="completed")


class ReportReview(Base, BaseModelMixin, ClinicalRecordMixin):
    """Section 9 post-publication review queue item & follow-up routing decision."""

    __tablename__ = "report_reviews"

    report_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), unique=True, nullable=False)
    report_type: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    order_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_report_reviews_doctor_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    original_doctor_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("staff.id", name="fk_report_reviews_original_doctor_id", ondelete="RESTRICT"),
        nullable=False,
    )
    routing_outcome: Mapped[str] = mapped_column(String(48), nullable=False, index=True)
    is_critical: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    critical_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    follow_up_visit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_report_reviews_follow_up_visit_id", ondelete="RESTRICT"),
        nullable=True,
    )
    follow_up_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    review_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    reviewed_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
