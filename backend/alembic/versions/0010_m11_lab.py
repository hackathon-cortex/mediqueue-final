"""M11 Laboratory: test catalog, orders, sample collection, raw/AI/final results.

Revision ID: 0010_m11_lab
Revises: 0009_m10_prescriptions_pharmacy
Create Date: 2026-12-15 03:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0010_m11_lab"
down_revision: str | None = "0009_m10_prescriptions_pharmacy"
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
        "lab_test_catalog",
        *_base_cols(),
        sa.Column("code", sa.String(length=48), nullable=False, unique=True),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("sample_type", sa.String(length=64), nullable=False, server_default="blood"),
        sa.Column("price", sa.Numeric(10, 2), nullable=False, server_default="300.00"),
        sa.Column("tax_percent", sa.Numeric(5, 2), nullable=False, server_default="0.00"),
        sa.Column("ranges_json", sa.JSON(), nullable=False),
        sa.Column("formula_type", sa.String(length=64), nullable=False, server_default="none"),
        sa.Column(
            "threshold_status",
            sa.String(length=64),
            nullable=False,
            server_default="REQUIRES CLINICAL SIGN-OFF",
        ),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_table(
        "lab_orders",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("order_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("patient_code", sa.String(length=32), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="routine"),
        sa.Column("tests_json", sa.JSON(), nullable=False),
        sa.Column("clinical_notes", sa.String(length=500), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="ordered"),
        sa.Column("sample_id", sa.String(length=64), nullable=True, unique=True),
        sa.Column("sample_collected_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("sample_collected_by", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index("ix_lab_orders_patient_id", "lab_orders", ["patient_id"])
    op.create_index("ix_lab_orders_visit_id", "lab_orders", ["visit_id"])
    op.create_index("ix_lab_orders_status", "lab_orders", ["status"])
    op.create_table(
        "lab_results",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("lab_order_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("raw_values", sa.JSON(), nullable=False),
        sa.Column("raw_entered_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("raw_entered_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("ai_outputs", sa.JSON(), nullable=False),
        sa.Column("ai_flags", sa.JSON(), nullable=False),
        sa.Column("ai_model_version", sa.String(length=64), nullable=True),
        sa.Column("ai_calculated_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column(
            "has_critical_unverified",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
        ),
        sa.Column("critical_flags", sa.JSON(), nullable=False),
        sa.Column("final_values", sa.JSON(), nullable=True),
        sa.Column(
            "verification_status",
            sa.String(length=32),
            nullable=False,
            server_default="pending",
        ),
        sa.Column("verified_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("rejection_reason", sa.String(length=500), nullable=True),
        sa.Column("rejection_action", sa.String(length=32), nullable=True),
        sa.Column("published_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("published_by", sa.Uuid(as_uuid=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("lab_results")
    op.drop_index("ix_lab_orders_status", table_name="lab_orders")
    op.drop_index("ix_lab_orders_visit_id", table_name="lab_orders")
    op.drop_index("ix_lab_orders_patient_id", table_name="lab_orders")
    op.drop_table("lab_orders")
    op.drop_table("lab_test_catalog")
