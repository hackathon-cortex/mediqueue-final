"""M12 Radiology: modalities, orders, slots, arrival checks, image refs, AI assist reports.

Revision ID: 0011_m12_radiology
Revises: 0010_m11_lab
Create Date: 2026-12-15 04:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0011_m12_radiology"
down_revision: str | None = "0010_m11_lab"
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
        "radiology_modalities",
        *_base_cols(),
        sa.Column("code", sa.String(length=24), nullable=False, unique=True),
        sa.Column("name", sa.String(length=120), nullable=False),
        sa.Column("room_name", sa.String(length=80), nullable=False, server_default="Imaging Suite 1"),
        sa.Column("slot_duration_minutes", sa.Integer(), nullable=False, server_default="30"),
        sa.Column("price", sa.Numeric(10, 2), nullable=False, server_default="1200.00"),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "radiology_orders",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("patient_code", sa.String(length=32), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("modality_code", sa.String(length=24), nullable=False),
        sa.Column("study_name", sa.String(length=200), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="routine"),
        sa.Column("clinical_notes", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ordered"),
        sa.Column("scheduled_date", sa.Date(), nullable=True),
        sa.Column("slot_time", sa.String(length=16), nullable=True),
        sa.Column("accession_id", sa.String(length=64), nullable=True, unique=True),
        sa.Column("arrival_checks", sa.JSON(), nullable=False),
        sa.Column("arrived_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scanned_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("scanned_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("image_refs", sa.JSON(), nullable=False),
    )
    op.create_index("ix_radiology_orders_patient_id", "radiology_orders", ["patient_id"])
    op.create_index("ix_radiology_orders_visit_id", "radiology_orders", ["visit_id"])
    op.create_index("ix_radiology_orders_status", "radiology_orders", ["status"])
    op.create_table(
        "radiology_reports",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("radiology_order_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("draft_text", sa.Text(), nullable=False, server_default=""),
        sa.Column("drafted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("drafted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ai_measurements", sa.JSON(), nullable=False),
        sa.Column("ai_summary", sa.Text(), nullable=True),
        sa.Column("ai_model_version", sa.String(length=64), nullable=True),
        sa.Column("ai_generated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("urgent_finding", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("urgent_notes", sa.String(length=500), nullable=True),
        sa.Column("final_report_text", sa.Text(), nullable=True),
        sa.Column("verification_status", sa.String(length=32), nullable=False, server_default="pending"),
        sa.Column("verified_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(as_uuid=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("radiology_reports")
    op.drop_index("ix_radiology_orders_status", table_name="radiology_orders")
    op.drop_index("ix_radiology_orders_visit_id", table_name="radiology_orders")
    op.drop_index("ix_radiology_orders_patient_id", table_name="radiology_orders")
    op.drop_table("radiology_orders")
    op.drop_table("radiology_modalities")
