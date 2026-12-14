"""M7 Clinical: vital_threshold_configs, vital_records, consultations tables.

Revision ID: 0006_m7_clinical
Revises: 0005_m6_billing
Create Date: 2026-12-15 00:35:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0006_m7_clinical"
down_revision: str | None = "0005_m6_billing"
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
        "vital_threshold_configs",
        *_base_cols(),
        sa.Column("name", sa.String(length=64), nullable=False, unique=True),
        sa.Column("bp_systolic_min", sa.Integer(), nullable=False, server_default="90"),
        sa.Column("bp_systolic_max", sa.Integer(), nullable=False, server_default="180"),
        sa.Column("bp_diastolic_max", sa.Integer(), nullable=False, server_default="120"),
        sa.Column("pulse_min", sa.Integer(), nullable=False, server_default="50"),
        sa.Column("pulse_max", sa.Integer(), nullable=False, server_default="130"),
        sa.Column("temp_c_min", sa.Numeric(4, 1), nullable=False, server_default="35.0"),
        sa.Column("temp_c_max", sa.Numeric(4, 1), nullable=False, server_default="39.5"),
        sa.Column("spo2_min", sa.Integer(), nullable=False, server_default="92"),
        sa.Column(
            "sign_off_status",
            sa.String(length=64),
            nullable=False,
            server_default="REQUIRES CLINICAL SIGN-OFF",
        ),
    )
    op.create_table(
        "vital_records",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("bp_systolic", sa.Integer(), nullable=False),
        sa.Column("bp_diastolic", sa.Integer(), nullable=False),
        sa.Column("pulse_bpm", sa.Integer(), nullable=False),
        sa.Column("temperature_c", sa.Numeric(4, 1), nullable=False),
        sa.Column("spo2_pct", sa.Integer(), nullable=False),
        sa.Column("weight_kg", sa.Numeric(5, 1), nullable=True),
        sa.Column("notes", sa.String(length=500), nullable=True),
        sa.Column("recorded_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_critical", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("critical_flags", sa.JSON(), nullable=False),
        sa.Column(
            "threshold_status",
            sa.String(length=64),
            nullable=False,
            server_default="REQUIRES CLINICAL SIGN-OFF",
        ),
    )
    op.create_index("ix_vital_records_patient_id", "vital_records", ["patient_id"])
    op.create_index("ix_vital_records_visit_id", "vital_records", ["visit_id"])

    op.create_table(
        "consultations",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("diagnosis", sa.String(length=500), nullable=False),
        sa.Column("clinical_notes", sa.String(length=2000), nullable=True),
        sa.Column("orders_summary", sa.JSON(), nullable=False),
        sa.Column("follow_up_date", sa.Date(), nullable=True),
        sa.Column("disposition", sa.String(length=32), nullable=False, server_default="completed"),
    )
    op.create_index("ix_consultations_patient_id", "consultations", ["patient_id"])
    op.create_index("ix_consultations_visit_id", "consultations", ["visit_id"])


def downgrade() -> None:
    op.drop_table("consultations")
    op.drop_table("vital_records")
    op.drop_table("vital_threshold_configs")
