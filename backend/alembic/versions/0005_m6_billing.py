"""M6 Billing and Payments: tariffs, bills, items, discounts, invoices, payments, shifts, accounting.

Revision ID: 0005_m6_billing
Revises: 0004_m5_appointments
Create Date: 2026-12-15 00:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0005_m6_billing"
down_revision: str | None = "0004_m5_appointments"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _base_cols() -> list[sa.Column]:
    return [
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
    ]


def upgrade() -> None:
    op.create_table(
        "tariff_items",
        *_base_cols(),
        sa.Column("code", sa.String(length=48), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("item_type", sa.String(length=32), nullable=False),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("discount_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_implant", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "discount_rules",
        *_base_cols(),
        sa.Column("role_name", sa.String(length=64), nullable=False),
        sa.Column("item_type", sa.String(length=32), nullable=False, server_default="all"),
        sa.Column("max_percent", sa.Numeric(5, 2), nullable=False, server_default="20.00"),
        sa.Column("exclude_medicines", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("exclude_implants", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "bills",
        *_base_cols(),
        sa.Column("bill_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="open"),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("tax_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("discount_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("net_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("paid_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("refunded_total", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("balance_due", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("is_emergency", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "bill_items",
        *_base_cols(),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("source", sa.String(length=32), nullable=False),
        sa.Column("reference_id", sa.String(length=128), nullable=True),
        sa.Column("description", sa.String(length=255), nullable=False),
        sa.Column("quantity", sa.Numeric(10, 2), nullable=False, server_default="1.00"),
        sa.Column("unit_price", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("tax_amount", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("line_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_allowed", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("is_implant", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "discount_requests",
        *_base_cols(),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("requested_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("requested_role", sa.String(length=64), nullable=False),
        sa.Column("discount_type", sa.String(length=24), nullable=False, server_default="amount"),
        sa.Column("requested_value", sa.Numeric(12, 2), nullable=False),
        sa.Column("approved_value", sa.Numeric(12, 2), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("decided_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("decision_remarks", sa.String(length=500), nullable=True),
        sa.Column("is_post_emergency", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "invoices",
        *_base_cols(),
        sa.Column("invoice_number", sa.String(length=32), nullable=False, unique=True),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("invoice_type", sa.String(length=32), nullable=False, server_default="OPD"),
        sa.Column("parent_invoice_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("subtotal", sa.Numeric(12, 2), nullable=False),
        sa.Column("tax_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("discount_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("net_total", sa.Numeric(12, 2), nullable=False),
        sa.Column("issued_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("issued_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_finalized", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("notes", sa.String(length=500), nullable=True),
    )
    op.create_table(
        "payment_transactions",
        *_base_cols(),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False, server_default="counter"),
        sa.Column("payment_mode", sa.String(length=24), nullable=False, server_default="cash"),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("is_advance", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="created"),
        sa.Column("provider", sa.String(length=32), nullable=False, server_default="mock"),
        sa.Column("gateway_order_id", sa.String(length=128), nullable=True),
        sa.Column("gateway_payment_id", sa.String(length=128), nullable=True),
        sa.Column("reference_number", sa.String(length=128), nullable=True),
        sa.Column("idempotency_key", sa.String(length=128), nullable=True, unique=True),
        sa.Column("shift_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("collected_by", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_table(
        "refund_requests",
        *_base_cols(),
        sa.Column("bill_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("payment_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("amount", sa.Numeric(12, 2), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="processed"),
        sa.Column("gateway_refund_id", sa.String(length=128), nullable=True),
        sa.Column("processed_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("processed_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "cashier_shifts",
        *_base_cols(),
        sa.Column("cashier_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("opened_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("closed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("expected_cash", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("expected_card", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("expected_upi", sa.Numeric(12, 2), nullable=False, server_default="0.00"),
        sa.Column("declared_cash", sa.Numeric(12, 2), nullable=True),
        sa.Column("mismatch_amount", sa.Numeric(12, 2), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
    )
    op.create_table(
        "accounting_sync_logs",
        *_base_cols(),
        sa.Column("entity_type", sa.String(length=32), nullable=False),
        sa.Column("entity_id", sa.String(length=128), nullable=False),
        sa.Column("target_system", sa.String(length=32), nullable=False, server_default="tally"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="synced"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("last_synced_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("accounting_sync_logs")
    op.drop_table("cashier_shifts")
    op.drop_table("refund_requests")
    op.drop_table("payment_transactions")
    op.drop_table("invoices")
    op.drop_table("discount_requests")
    op.drop_table("bill_items")
    op.drop_table("bills")
    op.drop_table("discount_rules")
    op.drop_table("tariff_items")
