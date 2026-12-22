"""Prescriptions ORM models."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class Prescription(Base, BaseModelMixin, ClinicalRecordMixin):
    """Versioned doctor prescription linked to Patient ID and Visit ID."""

    __tablename__ = "prescriptions"

    prescription_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    patient_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    version: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    parent_prescription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "prescriptions.id", name="fk_prescriptions_parent_prescription_id", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    doctor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending", index=True)
    notes: Mapped[str | None] = mapped_column(String(1000), nullable=True)
    qr_payload: Mapped[str] = mapped_column(String(128), nullable=False, index=True)
    safety_warnings: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    has_blocking_alert: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    safety_override_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    safety_override_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    safety_override_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PrescriptionItem(Base, BaseModelMixin):
    """Individual medicine line on a Prescription."""

    __tablename__ = "prescription_items"

    prescription_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("prescriptions.id", name="fk_prescription_items_prescription_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    medicine_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", name="fk_prescription_items_medicine_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    medicine_name: Mapped[str] = mapped_column(String(200), nullable=False)
    generic_name: Mapped[str | None] = mapped_column(String(200), nullable=True)
    dose: Mapped[str] = mapped_column(String(80), nullable=False)
    daily_dose_mg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    frequency: Mapped[str] = mapped_column(String(80), nullable=False)
    duration_days: Mapped[int] = mapped_column(Integer, nullable=False, default=5)
    quantity_prescribed: Mapped[int] = mapped_column(Integer, nullable=False)
    quantity_dispensed: Mapped[int] = mapped_column(Integer, nullable=False, default=0)
    substitute_proposed: Mapped[str | None] = mapped_column(String(200), nullable=True)
    substitute_approved_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    outside_purchase: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
