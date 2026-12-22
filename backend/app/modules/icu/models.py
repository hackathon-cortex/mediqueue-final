"""ICU ORM models: threshold config, readings, alarms/escalations, nursing reports, handovers."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    Numeric,
    String,
    Text,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class IcuThresholdConfig(Base, BaseModelMixin):
    """Admin-configurable ICU vital alarm & escalation rules (REQUIRES CLINICAL SIGN-OFF)."""

    __tablename__ = "icu_threshold_configs"

    name: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, default="default_icu")
    hr_min: Mapped[int] = mapped_column(Integer, nullable=False, default=50)
    hr_max: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    spo2_min: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    bp_sys_min: Mapped[int] = mapped_column(Integer, nullable=False, default=90)
    bp_sys_max: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    rr_min: Mapped[int] = mapped_column(Integer, nullable=False, default=10)
    rr_max: Mapped[int] = mapped_column(Integer, nullable=False, default=28)
    temp_max: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("39.0"))
    escalation_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    monitor_stale_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=180)
    escalation_repeat_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    fallback_after_escalations: Mapped[int] = mapped_column(Integer, nullable=False, default=2)
    threshold_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="REQUIRES CLINICAL SIGN-OFF"
    )


class IcuReading(Base, BaseModelMixin, ClinicalRecordMixin):
    """ICU bedside monitor or manual reading linked to Bed, Monitor, Patient ID, and Visit ID."""

    __tablename__ = "icu_readings"
    __table_args__ = (
        Index(
            "ix_icu_readings_active_bed_recorded",
            "bed_id",
            "recorded_at",
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
    )

    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_icu_readings_bed_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    bed_code: Mapped[str] = mapped_column(String(32), nullable=False)
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("admissions.id", name="fk_icu_readings_admission_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    monitor_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source: Mapped[str] = mapped_column(String(24), nullable=False, default="monitor")

    hr_bpm: Mapped[int] = mapped_column(Integer, nullable=False)
    bp_sys: Mapped[int] = mapped_column(Integer, nullable=False)
    bp_dia: Mapped[int] = mapped_column(Integer, nullable=False)
    spo2_pct: Mapped[int] = mapped_column(Integer, nullable=False)
    resp_rate: Mapped[int] = mapped_column(Integer, nullable=False, default=16)
    temp_c: Mapped[Decimal] = mapped_column(Numeric(4, 1), nullable=False, default=Decimal("37.0"))
    consciousness: Mapped[str] = mapped_column(String(24), nullable=False, default="alert")
    on_supplemental_o2: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)

    news2_score: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    news2_risk: Mapped[str] = mapped_column(String(24), nullable=False, default="low")
    ews_model_version: Mapped[str] = mapped_column(String(48), nullable=False, default="news2-v1")
    ews_breakdown: Mapped[dict[str, int]] = mapped_column(JSON, nullable=False, default=dict)

    recorded_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    recorded_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IcuAlarm(Base, BaseModelMixin, ClinicalRecordMixin):
    """ICU physiological alarm with bed, patient, escalation tier, and timed acknowledgement."""

    __tablename__ = "icu_alarms"

    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_icu_alarms_bed_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    bed_code: Mapped[str] = mapped_column(String(32), nullable=False)
    patient_code: Mapped[str] = mapped_column(String(32), nullable=False)
    admission_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("admissions.id", name="fk_icu_alarms_admission_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    reading_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("icu_readings.id", name="fk_icu_alarms_reading_id", ondelete="RESTRICT"),
        nullable=True,
    )

    alarm_type: Mapped[str] = mapped_column(String(32), nullable=False, default="vital_breach")
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="critical")
    trigger_reason: Mapped[str] = mapped_column(String(500), nullable=False)
    escalation_level: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    escalation_repeat_count: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    emergency_code: Mapped[str | None] = mapped_column(String(48), nullable=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="active", index=True)
    escalation_seconds: Mapped[int] = mapped_column(Integer, nullable=False, default=120)
    triggered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    escalated_l1_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    escalated_l2_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    last_escalated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    fallback_dispatched_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    acknowledgement_note: Mapped[str | None] = mapped_column(String(400), nullable=True)


class IcuNursingReport(Base, BaseModelMixin, ClinicalRecordMixin):
    """Structured ICU nursing care report & medication administration entry."""

    __tablename__ = "icu_nursing_reports"

    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_icu_nursing_reports_bed_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    shift: Mapped[str] = mapped_column(String(24), nullable=False, default="morning")
    assessment_notes: Mapped[str] = mapped_column(Text, nullable=False)
    medication_log: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    logged_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    logged_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class IcuHandover(Base, BaseModelMixin, ClinicalRecordMixin):
    """Shift-to-shift SBAR nursing handover requiring receiving nurse acknowledgement."""

    __tablename__ = "icu_handovers"

    bed_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_icu_handovers_bed_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    from_nurse_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("user_accounts.id", name="fk_icu_handovers_from_nurse_id", ondelete="RESTRICT"),
        nullable=False,
    )
    to_nurse_id: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    shift_from: Mapped[str] = mapped_column(String(24), nullable=False)
    shift_to: Mapped[str] = mapped_column(String(24), nullable=False)
    sbar_summary: Mapped[str] = mapped_column(Text, nullable=False)
    pending_tasks: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    acknowledged_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    acknowledged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
