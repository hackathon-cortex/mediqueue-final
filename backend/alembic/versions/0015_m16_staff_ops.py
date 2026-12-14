"""M16 Staff Operations: biometric_attendance, staff_rosters, staff_leave_requests.

Revision ID: 0015_m16_staff_ops
Revises: 0014_m15_icu
Create Date: 2026-12-15 08:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0015_m16_staff_ops"
down_revision: str | None = "0014_m15_icu"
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
        "biometric_attendance",
        *_base_cols(),
        sa.Column("staff_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("staff_code", sa.String(length=32), nullable=False),
        sa.Column("device_id", sa.String(length=64), nullable=False, server_default="BIO-GATE-1"),
        sa.Column("event_type", sa.String(length=16), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("worked_minutes", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("overtime_minutes", sa.Integer(), nullable=False, server_default="0"),
    )
    op.create_table(
        "staff_rosters",
        *_base_cols(),
        sa.Column("staff_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("role_name", sa.String(length=64), nullable=False),
        sa.Column("shift", sa.String(length=24), nullable=False),
        sa.Column("roster_date", sa.Date(), nullable=False),
        sa.Column("ward_name", sa.String(length=64), nullable=True),
        sa.Column("notes", sa.String(length=300), nullable=True),
    )
    op.create_table(
        "staff_leave_requests",
        *_base_cols(),
        sa.Column("staff_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("start_date", sa.Date(), nullable=False),
        sa.Column("end_date", sa.Date(), nullable=False),
        sa.Column("reason", sa.String(length=400), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("substitute_staff_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reassigned_patients_count", sa.Integer(), nullable=False, server_default="0"),
        sa.Column("decision_remarks", sa.String(length=300), nullable=True),
        sa.Column("decided_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("staff_leave_requests")
    op.drop_table("staff_rosters")
    op.drop_table("biometric_attendance")
