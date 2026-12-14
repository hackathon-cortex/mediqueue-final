"""M4 Scheduling: doctor profiles, rosters, leaves, and appointment slots.

Revision ID: 0003_m4_scheduling
Revises: 0002_m3_patients
Create Date: 2026-12-14 23:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0003_m4_scheduling"
down_revision: str | None = "0002_m3_patients"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "doctor_profiles",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("department", sa.String(length=100), nullable=False),
        sa.Column("specialty", sa.String(length=120), nullable=False),
        sa.Column("consultation_fee", sa.Numeric(precision=10, scale=2), nullable=False),
        sa.Column("slot_duration_minutes", sa.Integer(), nullable=False, server_default="15"),
        sa.Column("duty_status", sa.String(length=24), nullable=False, server_default="on_duty"),
        sa.Column("assignment_type", sa.String(length=24), nullable=False, server_default="opd"),
    )
    op.create_index("ix_doctor_profiles_doctor_id", "doctor_profiles", ["doctor_id"])
    op.create_index("ix_doctor_profiles_specialty", "doctor_profiles", ["specialty"])

    op.create_table(
        "doctor_rosters",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("day_of_week", sa.Integer(), nullable=False),
        sa.Column("shift", sa.String(length=24), nullable=False, server_default="morning"),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("assignment", sa.String(length=24), nullable=False, server_default="opd"),
        sa.Column("is_on_call", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_doctor_rosters_doctor_id", "doctor_rosters", ["doctor_id"])

    op.create_table(
        "doctor_leaves",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=255), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="approved"),
        sa.Column("covering_doctor_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_index("ix_doctor_leaves_doctor_id", "doctor_leaves", ["doctor_id"])

    op.create_table(
        "appointment_slots",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("slot_date", sa.Date(), nullable=False),
        sa.Column("start_time", sa.Time(), nullable=False),
        sa.Column("end_time", sa.Time(), nullable=False),
        sa.Column("state", sa.String(length=24), nullable=False, server_default="free"),
        sa.Column("held_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("held_by_visit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.UniqueConstraint("doctor_id", "slot_date", "start_time", name="uq_doctor_date_slot"),
    )
    op.create_index("ix_appointment_slots_doctor_id", "appointment_slots", ["doctor_id"])
    op.create_index("ix_appointment_slots_slot_date", "appointment_slots", ["slot_date"])
    op.create_index("ix_appointment_slots_state", "appointment_slots", ["state"])


def downgrade() -> None:
    op.drop_table("appointment_slots")
    op.drop_table("doctor_leaves")
    op.drop_table("doctor_rosters")
    op.drop_table("doctor_profiles")
