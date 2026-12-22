"""Laboratory ORM models: LabTestCatalog, LabOrder, LabResult."""

import uuid
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Numeric, String, Uuid
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class LabTestCatalog(Base, BaseModelMixin):
    """Configurable lab test catalog with reference & critical limits (REQUIRES CLINICAL SIGN-OFF)."""

    __tablename__ = "lab_test_catalog"

    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    sample_type: Mapped[str] = mapped_column(String(64), nullable=False, default="blood")
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("300.00"))
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    ranges_json: Mapped[dict[str, dict[str, float]]] = mapped_column(JSON, nullable=False, default=dict)
    formula_type: Mapped[str] = mapped_column(String(64), nullable=False, default="none")
    threshold_status: Mapped[str] = mapped_column(
        String(64), nullable=False, default="REQUIRES CLINICAL SIGN-OFF"
    )
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class LabOrder(Base, BaseModelMixin, ClinicalRecordMixin):
    """Doctor laboratory order carrying Patient ID, Visit ID, priority, and sample barcode ID."""

    __tablename__ = "lab_orders"

    order_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    patient_code: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    doctor_id: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False, index=True)
    priority: Mapped[str] = mapped_column(String(24), nullable=False, default="routine", index=True)
    tests_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    clinical_notes: Mapped[str | None] = mapped_column(String(500), nullable=True)

    status: Mapped[str] = mapped_column(String(32), nullable=False, default="ordered", index=True)
    sample_id: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    sample_collected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    sample_collected_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)


class LabResult(Base, BaseModelMixin, ClinicalRecordMixin):
    """Stores raw values, AI calculated outputs, and lab-doctor verified legal report values."""

    __tablename__ = "lab_results"

    lab_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("lab_orders.id", name="fk_lab_results_lab_order_id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )

    raw_values: Mapped[dict[str, float]] = mapped_column(JSON, nullable=False, default=dict)
    raw_entered_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    raw_entered_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

    ai_outputs: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    ai_flags: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    ai_model_version: Mapped[str | None] = mapped_column(String(64), nullable=True)
    ai_calculated_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    has_critical_unverified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    critical_flags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)

    final_values: Mapped[dict[str, Any] | None] = mapped_column(JSON, nullable=True)
    verification_status: Mapped[str] = mapped_column(String(32), nullable=False, default="pending")
    verified_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    verified_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    rejection_reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    rejection_action: Mapped[str | None] = mapped_column(String(32), nullable=True)

    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    published_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
