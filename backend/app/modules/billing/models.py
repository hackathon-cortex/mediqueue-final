"""Billing & Payments ORM models."""

import uuid
from datetime import date, datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import JSON, Boolean, Date, DateTime, ForeignKey, Index, Numeric, String, Uuid, text
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class TariffItem(Base, BaseModelMixin):
    """Configurable tariff master with per-item GST/tax and discount eligibility."""

    __tablename__ = "tariff_items"

    code: Mapped[str] = mapped_column(String(48), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(200), nullable=False)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    discount_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_implant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    is_active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class TariffPriceVersion(Base, BaseModelMixin):
    """Append-only price history for a TariffItem (effective_from date, never overwrites)."""

    __tablename__ = "tariff_price_versions"

    tariff_item_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("tariff_items.id", name="fk_tariff_price_versions_tariff_item_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    effective_from: Mapped[date] = mapped_column(Date, nullable=False, index=True)
    created_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False, default="Initial version")


class DiscountRule(Base, BaseModelMixin):
    """Role and item-type discount limits configured by admin."""

    __tablename__ = "discount_rules"

    role_name: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    item_type: Mapped[str] = mapped_column(String(32), nullable=False, default="all")
    max_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("20.00"))
    exclude_medicines: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    exclude_implants: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)


class Bill(Base, BaseModelMixin):
    """Unified hospital bill per visit collecting charges from all modules."""

    __tablename__ = "bills"
    __table_args__ = (
        Index(
            "ix_bills_active_patient_status",
            "patient_id",
            "status",
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
    )

    bill_code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_bills_visit_id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_bills_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    status: Mapped[str] = mapped_column(String(32), nullable=False, default="open", index=True)
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    tax_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    discount_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    net_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    paid_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    refunded_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    balance_due: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    is_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class BillItem(Base, BaseModelMixin):
    """Line item charge posted onto a visit's Bill."""

    __tablename__ = "bill_items"

    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bills.id", name="fk_bill_items_bill_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_bill_items_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_bill_items_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    source: Mapped[str] = mapped_column(String(32), nullable=False, index=True)
    reference_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    description: Mapped[str] = mapped_column(String(255), nullable=False)
    quantity: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False, default=Decimal("1.00"))
    unit_price: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_percent: Mapped[Decimal] = mapped_column(Numeric(5, 2), nullable=False, default=Decimal("0.00"))
    tax_amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    line_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_allowed: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    is_implant: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class DiscountRequest(Base, BaseModelMixin):
    """Discount request requiring admin approval before affecting the bill."""

    __tablename__ = "discount_requests"

    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bills.id", name="fk_discount_requests_bill_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_discount_requests_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_discount_requests_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    requested_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    requested_role: Mapped[str] = mapped_column(String(64), nullable=False)
    discount_type: Mapped[str] = mapped_column(String(24), nullable=False, default="amount")
    requested_value: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    approved_value: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="pending", index=True)
    decided_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    decided_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    decision_remarks: Mapped[str | None] = mapped_column(String(500), nullable=True)
    is_post_emergency: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)


class Invoice(Base, BaseModelMixin):
    """Immutable sequential invoice (OPD, pharmacy, lab, IPD_final, advance_receipt, credit_note, duplicate)."""

    __tablename__ = "invoices"
    __table_args__ = (
        Index(
            "uq_final_invoice_per_bill",
            "bill_id",
            "invoice_type",
            unique=True,
            sqlite_where=text(
                "invoice_type IN ('OPD', 'IPD_final') AND is_finalized = 1 AND is_deleted = 0"
            ),
            postgresql_where=text(
                "invoice_type IN ('OPD', 'IPD_final') AND is_finalized = true AND is_deleted = false"
            ),
        ),
    )

    invoice_number: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bills.id", name="fk_invoices_bill_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_invoices_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_invoices_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    invoice_type: Mapped[str] = mapped_column(String(32), nullable=False, default="OPD")
    parent_invoice_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("invoices.id", name="fk_invoices_parent_invoice_id", ondelete="RESTRICT"),
        nullable=True,
    )
    subtotal: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    tax_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    discount_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    net_total: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    issued_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    issued_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    is_finalized: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)


class PaymentTransaction(Base, BaseModelMixin):
    """Online or counter payment record. Card numbers are NEVER stored."""

    __tablename__ = "payment_transactions"

    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bills.id", name="fk_payment_transactions_bill_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    visit_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("visits.id", name="fk_payment_transactions_visit_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    patient_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("patients.id", name="fk_payment_transactions_patient_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    channel: Mapped[str] = mapped_column(String(24), nullable=False, default="counter")
    payment_mode: Mapped[str] = mapped_column(String(24), nullable=False, default="cash")
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    is_advance: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="created", index=True)
    provider: Mapped[str] = mapped_column(String(32), nullable=False, default="mock")
    gateway_order_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    gateway_payment_id: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    reference_number: Mapped[str | None] = mapped_column(String(128), nullable=True)
    idempotency_key: Mapped[str | None] = mapped_column(String(128), unique=True, nullable=True)
    shift_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("cashier_shifts.id", name="fk_payment_transactions_shift_id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    collected_by: Mapped[uuid.UUID | None] = mapped_column(Uuid(as_uuid=True), nullable=True)
    late_payment_action: Mapped[str | None] = mapped_column(String(32), nullable=True)
    refund_flagged_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)


class RefundRequest(Base, BaseModelMixin):
    """Refund record logged against a Bill ID."""

    __tablename__ = "refund_requests"

    bill_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("bills.id", name="fk_refund_requests_bill_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    payment_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "payment_transactions.id", name="fk_refund_requests_payment_id", ondelete="RESTRICT"
        ),
        nullable=True,
    )
    amount: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False)
    reason: Mapped[str] = mapped_column(String(500), nullable=False)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="processed")
    gateway_refund_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    processed_by: Mapped[uuid.UUID] = mapped_column(Uuid(as_uuid=True), nullable=False)
    processed_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)


class CashierShift(Base, BaseModelMixin):
    """Daily cashier shift reconciliation record."""

    __tablename__ = "cashier_shifts"

    cashier_id: Mapped[uuid.UUID] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey("user_accounts.id", name="fk_cashier_shifts_cashier_id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    opened_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    closed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="open", index=True)
    expected_cash: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    expected_card: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    expected_upi: Mapped[Decimal] = mapped_column(Numeric(12, 2), nullable=False, default=Decimal("0.00"))
    declared_cash: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    mismatch_amount: Mapped[Decimal | None] = mapped_column(Numeric(12, 2), nullable=True)
    notes: Mapped[str | None] = mapped_column(String(500), nullable=True)


class AccountingSyncLog(Base, BaseModelMixin):
    """Log and retry queue for Tally / Zoho Books accounting exports."""

    __tablename__ = "accounting_sync_logs"

    entity_type: Mapped[str] = mapped_column(String(32), nullable=False)
    entity_id: Mapped[str] = mapped_column(String(128), nullable=False)
    target_system: Mapped[str] = mapped_column(String(32), nullable=False, default="tally")
    status: Mapped[str] = mapped_column(String(24), nullable=False, default="synced", index=True)
    attempts: Mapped[int] = mapped_column(nullable=False, default=1)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    payload_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
    last_synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
