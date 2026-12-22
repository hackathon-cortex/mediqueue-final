"""Admin ORM models: HospitalSetting, ScheduledReport, PatientFeedback."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class HospitalSetting(Base, BaseModelMixin):
    """Configurable hospital threshold/policy setting."""

    __tablename__ = "hospital_settings"

    key: Mapped[str] = mapped_column(String(80), unique=True, nullable=False)
    category: Mapped[str] = mapped_column(String(48), nullable=False, default="clinical")
    value_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    threshold_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="REQUIRES CLINICAL SIGN-OFF"
    )
    updated_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class ScheduledReport(Base, BaseModelMixin):
    """Configured recurring analytics export & email/WhatsApp schedule."""

    __tablename__ = "scheduled_reports"

    report_name: Mapped[str] = mapped_column(String(120), nullable=False)
    dashboard: Mapped[str] = mapped_column(String(48), nullable=False)
    frequency: Mapped[str] = mapped_column(String(24), nullable=False, default="daily")
    export_format: Mapped[str] = mapped_column(String(16), nullable=False, default="pdf")
    recipients: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    created_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)


class PatientFeedback(Base, BaseModelMixin):
    """Patient feedback and formal complaints with admin resolution tracking."""

    __tablename__ = "patient_feedback"

    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_patient_feedback_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_patient_feedback_visit_id", ondelete="RESTRICT"),
        nullable=True,
    )
    category: Mapped[str] = mapped_column(String(24), nullable=False, default="feedback")
    rating: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    department: Mapped[str] = mapped_column(String(80), nullable=False, default="General")
    comment: Mapped[str] = mapped_column(Text, nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", index=True)
    resolution_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    resolved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
