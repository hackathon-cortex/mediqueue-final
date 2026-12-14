"""M10 Prescriptions and Pharmacy: prescriptions, medicines, batches, interactions, POs, ward doses.

Revision ID: 0009_m10_prescriptions_pharmacy
Revises: 0008_m9_notifications
Create Date: 2026-12-15 01:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0009_m10_prescriptions_pharmacy"
down_revision: str | None = "0008_m9_notifications"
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
        "prescriptions",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("prescription_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("patient_code", sa.String(length=32), nullable=False),
        sa.Column("version", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("parent_prescription_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("notes", sa.String(length=1000), nullable=True),
        sa.Column("qr_payload", sa.String(length=128), nullable=False),
        sa.Column("safety_warnings", sa.JSON(), nullable=False),
    )
    op.create_table(
        "prescription_items",
        *_base_cols(),
        sa.Column("prescription_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("medicine_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("medicine_name", sa.String(length=200), nullable=False),
        sa.Column("generic_name", sa.String(length=200), nullable=True),
        sa.Column("dose", sa.String(length=80), nullable=False),
        sa.Column("daily_dose_mg", sa.Integer(), nullable=True),
        sa.Column("frequency", sa.String(length=80), nullable=False),
        sa.Column("duration_days", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("quantity_prescribed", sa.Integer(), nullable=False),
        sa.Column("quantity_dispensed", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("substitute_proposed", sa.String(length=200), nullable=True),
        sa.Column("substitute_approved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("outside_purchase", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_table(
        "medicines",
        *_base_cols(),
        sa.Column("code", sa.String(length=48), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("generic_name", sa.String(length=200), nullable=False),
        sa.Column("category", sa.String(length=32), nullable=False, server_default="tablet"),
        sa.Column("unit_price", sa.Numeric(10, 2), nullable=False),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="5.00"),
        sa.Column("reorder_level", sa.Integer(), nullable=False, server_default="20"),
        sa.Column("max_daily_dose_mg", sa.Integer(), nullable=True),
        sa.Column("allergen_tags", sa.JSON(), nullable=False),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "drug_interactions",
        *_base_cols(),
        sa.Column("drug_a", sa.String(length=120), nullable=False),
        sa.Column("drug_b", sa.String(length=120), nullable=False),
        sa.Column("severity", sa.String(length=24), nullable=False, server_default="moderate"),
        sa.Column("description", sa.String(length=500), nullable=False),
    )
    op.create_table(
        "stock_batches",
        *_base_cols(),
        sa.Column("medicine_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("batch_number", sa.String(length=64), nullable=False),
        sa.Column("expiry_date", sa.Date(), nullable=False),
        sa.Column("quantity_available", sa.Integer(), nullable=False),
        sa.Column("cost_price", sa.Numeric(10, 2), nullable=False, server_default="0.00"),
        sa.Column("supplier_name", sa.String(length=160), nullable=False),
    )
    op.create_index("ix_stock_batches_expiry_date", "stock_batches", ["expiry_date"])
    op.create_table(
        "purchase_orders",
        *_base_cols(),
        sa.Column("po_number", sa.String(length=32), nullable=False, unique=True),
        sa.Column("supplier_name", sa.String(length=160), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="ordered"),
        sa.Column("items_json", sa.JSON(), nullable=False),
        sa.Column("ordered_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("received_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_table(
        "stock_movements",
        *_base_cols(),
        sa.Column("medicine_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("batch_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("movement_type", sa.String(length=32), nullable=False),
        sa.Column("quantity_delta", sa.Integer(), nullable=False),
        sa.Column("reason", sa.String(length=500), nullable=True),
        sa.Column("prescription_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("performed_by", sa.Uuid(as_uuid=True), nullable=False),
    )
    op.create_table(
        "ward_medication_orders",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("medicine_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("medicine_name", sa.String(length=200), nullable=False),
        sa.Column("dose", sa.String(length=80), nullable=False),
        sa.Column("frequency", sa.String(length=80), nullable=False),
        sa.Column("ordered_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
    )
    op.create_table(
        "ward_dose_logs",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("ward_order_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("medicine_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("quantity", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("administered_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("administered_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("notes", sa.String(length=500), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("ward_dose_logs")
    op.drop_table("ward_medication_orders")
    op.drop_table("stock_movements")
    op.drop_table("purchase_orders")
    op.drop_table("stock_batches")
    op.drop_table("drug_interactions")
    op.drop_table("medicines")
    op.drop_table("prescription_items")
    op.drop_table("prescriptions")
