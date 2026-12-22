"""Pharmacy ORM models: medicines, batches, interactions, POs, stock movements, ward doses."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    CheckConstraint,
    Date,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Uuid,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin, ClinicalRecordMixin


class MedicineMaster(Base, BaseModelMixin):
    """Hospital medicine catalog."""

    __tablename__ = "medicines"

    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    generic_name: Mapped[str] = mapped_column(String(200), nullable=False, index=True)
    category: Mapped[str] = mapped_column(String(32), nullable=False, default="tablet")
    unit_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("5.00"))
    reorder_level: Mapped[int] = mapped_column(Integer, nullable=False, default=20)
    max_daily_dose_mg: Mapped[int | None] = mapped_column(Integer, nullable=True)
    allergen_tags: Mapped[list[str]] = mapped_column(JSON, nullable=False, default=list)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class DrugInteraction(Base, BaseModelMixin):
    """Known drug-drug interaction rules checked on prescription & dispense."""

    __tablename__ = "drug_interactions"

    drug_a: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    drug_b: Mapped[str] = mapped_column(String(120), nullable=False, index=True)
    severity: Mapped[str] = mapped_column(String(24), nullable=False, default="moderate")
    description: Mapped[str] = mapped_column(String(500), nullable=False)


class StockBatch(Base, BaseModelMixin):
    """Inventory batch tracked by expiry date for FEFO deduction."""

    __tablename__ = "stock_batches"
    __table_args__ = (
        CheckConstraint("quantity_available >= 0", name="ck_stock_batches_non_negative"),
    )

    medicine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", name="fk_stock_batches_medicine_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_number: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    expiry_date: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    quantity_available: Mapped[int] = mapped_column(Integer, nullable=False)
    cost_price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("0.00"))
    supplier_name: Mapped[str] = mapped_column(String(160), nullable=False, default="Default Supplier")


class PurchaseOrder(Base, BaseModelMixin):
    """Pharmacy supplier purchase order."""

    __tablename__ = "purchase_orders"

    po_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    supplier_name: Mapped[str] = mapped_column(String(160), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="ordered", index=True)
    items_json: Mapped[list[dict[str, Any]]] = mapped_column(JSON, nullable=False, default=list)
    ordered_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    received_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class StockMovement(Base, BaseModelMixin):
    """Immutable stock ledger for GRN, dispense, ward dose, walk-in, return, write-off."""

    __tablename__ = "stock_movements"

    medicine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", name="fk_stock_movements_medicine_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    batch_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("stock_batches.id", name="fk_stock_movements_batch_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    movement_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    quantity_delta: Mapped[int] = mapped_column(Integer, nullable=False)
    reason: Mapped[str | None] = mapped_column(String(500), nullable=True)
    prescription_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("prescriptions.id", name="fk_stock_movements_prescription_id", ondelete="RESTRICT"),
        nullable=True,
    )
    visit_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_stock_movements_visit_id", ondelete="RESTRICT"),
        nullable=True,
    )
    patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_stock_movements_patient_id", ondelete="RESTRICT"),
        nullable=True,
    )
    performed_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)


class WardMedicationOrder(Base, BaseModelMixin, ClinicalRecordMixin):
    """Inpatient ward/ICU medication order sent to pharmacy & nursing."""

    __tablename__ = "ward_medication_orders"

    bed_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("beds.id", name="fk_ward_medication_orders_bed_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    medicine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", name="fk_ward_medication_orders_medicine_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    medicine_name: Mapped[str] = mapped_column(String(200), nullable=False)
    dose: Mapped[str] = mapped_column(String(80), nullable=False)
    frequency: Mapped[str] = mapped_column(String(80), nullable=False)
    ordered_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="active")


class WardDoseLog(Base, BaseModelMixin, ClinicalRecordMixin):
    """Nurse medication administration log (deducts FEFO stock & posts bill charge)."""

    __tablename__ = "ward_dose_logs"

    ward_order_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "ward_medication_orders.id",
            name="fk_ward_dose_logs_ward_order_id",
            ondelete="RESTRICT",
        ),
        nullable=False,
        index=True,
    )
    medicine_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("medicines.id", name="fk_ward_dose_logs_medicine_id", ondelete="RESTRICT"),
        nullable=False,
    )
    quantity: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    administered_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    administered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)
    scanned_patient_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scanned_medicine_code: Mapped[str | None] = mapped_column(String(64), nullable=True)
    scan_verified: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
