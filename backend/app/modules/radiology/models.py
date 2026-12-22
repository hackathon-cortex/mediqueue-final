"""Radiology ORM models: modalities, imaging orders, arrival checks, image refs, reports."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Integer, Numeric, String, Text, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class RadiologyModality(Base, BaseModelMixin):
    """Imaging modality machine configuration (XRAY, CT, MRI, USG)."""

    __tablename__ = "radiology_modalities"

    code: Mapped[str] = mapped_column(String(24), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    room_name: Mapped[str] = mapped_column(String(80), nullable=False, default="Imaging Suite 1")
    slot_duration_minutes: Mapped[int] = mapped_column(Integer, nullable=False, default=30)
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("1200.00"))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class RadiologyOrder(Base, BaseModelMixin, ClinicalRecordMixin):
    """Imaging study order carrying Patient ID, Visit ID, modality slot, arrival checks & accession ID."""

    __tablename__ = "radiology_orders"

    order_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    patient_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    modality_code: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    study_name: Mapped[str] = mapped_column(String(200), nullable=False)
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="routine", index=True)
    clinical_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ordered", index=True)
    scheduled_date: Mapped[date | None] = mapped_column(Date, nullable=True, index=True)
    slot_time: Mapped[str | None] = mapped_column(String(16), nullable=True)
    accession_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)

    arrival_checks: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    arrived_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scanned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    scanned_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    image_refs: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)


class RadiologyReport(Base, BaseModelMixin, ClinicalRecordMixin):
    """Radiology draft report, AI measurement assist, urgent flags, and radiologist verified legal report."""

    __tablename__ = "radiology_reports"

    radiology_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "radiology_orders.id",
            name="fk_radiology_reports_radiology_order_id",
            ondelete="RESTRICT",
        ),
        unique=True,
        nullable=False,
    )
    draft_text: Mapped[str] = mapped_column(Text, nullable=False, default="")
    drafted_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    drafted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ai_measurements: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ai_summary: Mapped[str | None] = mapped_column(Text, nullable=True)
    ai_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ai_generated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    urgent_finding: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    urgent_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    final_report_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)

    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
