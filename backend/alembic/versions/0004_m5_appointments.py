"""M5 Appointments and Queue: visits, appointments, and queue_tokens tables.

Revision ID: 0004_m5_appointments
Revises: 0003_m4_scheduling
Create Date: 2026-12-14 23:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0004_m5_appointments"
down_revision: str | None = "0003_m4_scheduling"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "visits",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("visit_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("visit_type", sa.String(length=24), nullable=False, server_default="OPD"),
        sa.Column("booking_mode", sa.String(length=24), nullable=False, server_default="online"),
        sa.Column("urgency", sa.String(length=24), nullable=False, server_default="routine"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="hold"),
        sa.Column("symptoms", sa.JSON(), nullable=False),
        sa.Column("chief_complaint", sa.String(length=500), nullable=True),
        sa.Column("checked_in_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("vitals_ready_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("consultation_started_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("completed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("cancelled_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_visits_visit_code", "visits", ["visit_code"])
    op.create_index("ix_visits_patient_id", "visits", ["patient_id"])
    op.create_index("ix_visits_doctor_id", "visits", ["doctor_id"])
    op.create_index("ix_visits_status", "visits", ["status"])

    op.create_table(
        "appointments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("slot_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("scheduled_date", sa.Date(), nullable=False),
        sa.Column("scheduled_time", sa.Time(), nullable=True),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="held"),
        sa.Column("hold_expires_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("payment_verified", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("cancellation_reason", sa.String(length=255), nullable=True),
        sa.Column("refund_eligible", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_appointments_visit_id", "appointments", ["visit_id"])
    op.create_index("ix_appointments_patient_id", "appointments", ["patient_id"])
    op.create_index("ix_appointments_status", "appointments", ["status"])

    op.create_table(
        "queue_tokens",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("token_number", sa.Integer(), nullable=False),
        sa.Column("token_display", sa.String(length=24), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("queue_date", sa.Date(), nullable=False),
        sa.Column("queue_type", sa.String(length=32), nullable=False, server_default="fresh"),
        sa.Column("urgency", sa.String(length=24), nullable=False, server_default="routine"),
        sa.Column("priority_rank", sa.Integer(), nullable=False, server_default="3"),
        sa.Column("status", sa.String(length=32), nullable=False, server_default="waiting"),
        sa.Column("estimated_wait_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_index("ix_queue_tokens_visit_id", "queue_tokens", ["visit_id"])
    op.create_index("ix_queue_tokens_doctor_id", "queue_tokens", ["doctor_id"])
    op.create_index("ix_queue_tokens_queue_date", "queue_tokens", ["queue_date"])
    op.create_index("ix_queue_tokens_priority_rank", "queue_tokens", ["priority_rank"])


def downgrade() -> None:
    op.drop_table("queue_tokens")
    op.drop_table("appointments")
    op.drop_table("visits")
