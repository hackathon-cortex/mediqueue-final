"""M14 Beds and Admission: beds, bed_events, admissions, hospital_tasks.

Revision ID: 0013_m14_beds
Revises: 0012_m13_review
Create Date: 2026-12-15 06:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0013_m14_beds"
down_revision: str | None = "0012_m13_review"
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
        "beds",
        *_base_cols(),
        sa.Column("bed_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("ward_name", sa.String(length=64), nullable=False),
        sa.Column("bed_type", sa.String(length=32), nullable=False),
        sa.Column("floor_number", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("equipment", sa.JSON(), nullable=False),
        sa.Column("daily_charge", sa.Numeric(10, 2), nullable=False, server_default="1500.00"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="available"),
        sa.Column("current_patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("current_admission_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reserved_for_patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("monitor_id", sa.String(length=64), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
    )
    op.create_index("ix_beds_status", "beds", ["status"])
    op.create_table(
        "bed_events",
        *_base_cols(),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("from_status", sa.String(length=32), nullable=False),
        sa.Column("to_status", sa.String(length=32), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("admission_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("actor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("notes", sa.String(length=300), nullable=True),
        sa.Column("event_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_table(
        "admissions",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("admission_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("patient_code", sa.String(length=32), nullable=False),
        sa.Column("admitting_doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("requested_bed_type", sa.String(length=32), nullable=False, server_default="general"),
        sa.Column("required_equipment", sa.JSON(), nullable=False),
        sa.Column("waiting_priority", sa.String(length=24), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="waiting"),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("monitor_id", sa.String(length=64), nullable=True),
        sa.Column("reserved_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("bed_segment_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("discharged_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("last_billed_date", sa.Date(), nullable=True),
        sa.Column("diagnosis", sa.String(length=500), nullable=True),
        sa.Column("discharge_summary", sa.Text(), nullable=True),
        sa.Column("follow_up_instructions", sa.Text(), nullable=True),
        sa.Column("transfer_history", sa.JSON(), nullable=False),
    )
    op.create_table(
        "hospital_tasks",
        *_base_cols(),
        sa.Column("task_type", sa.String(length=24), nullable=False),
        sa.Column("bed_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("admission_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("priority", sa.String(length=24), nullable=False, server_default="normal"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("source_location", sa.String(length=120), nullable=True),
        sa.Column("destination_location", sa.String(length=120), nullable=True),
        sa.Column("notes", sa.String(length=400), nullable=True),
        sa.Column("completed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("verified_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("verified_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("hospital_tasks")
    op.drop_table("admissions")
    op.drop_table("bed_events")
    op.drop_index("ix_beds_status", table_name="beds")
    op.drop_table("beds")
