"""M17 Admin Command Centre: hospital_settings, scheduled_reports, patient_feedback.

Revision ID: 0016_m17_admin
Revises: 0015_m16_staff_ops
Create Date: 2026-12-15 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0016_m17_admin"
down_revision: str | None = "0015_m16_staff_ops"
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
        "hospital_settings",
        *_base_cols(),
        sa.Column("key", sa.String(length=80), nullable=False, unique=True),
        sa.Column("category", sa.String(length=48), nullable=False, server_default="clinical"),
        sa.Column("value_json", sa.JSON(), nullable=False),
        sa.Column(
            "threshold_status",
            sa.String(length=64),
            nullable=False,
            server_default="REQUIRES CLINICAL SIGN-OFF",
        ),
        sa.Column("updated_by", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.create_table(
        "scheduled_reports",
        *_base_cols(),
        sa.Column("report_name", sa.String(length=120), nullable=False),
        sa.Column("dashboard", sa.String(length=48), nullable=False),
        sa.Column("frequency", sa.String(length=24), nullable=False, server_default="daily"),
        sa.Column("export_format", sa.String(length=16), nullable=False, server_default="pdf"),
        sa.Column("recipients", sa.JSON(), nullable=False),
        sa.Column("last_run_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("is_active", sa.Boolean(), nullable=False, server_default=sa.text("true")),
        sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=False),
    )
    op.create_table(
        "patient_feedback",
        *_base_cols(),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("category", sa.String(length=24), nullable=False, server_default="feedback"),
        sa.Column("rating", sa.Integer(), nullable=False, server_default="5"),
        sa.Column("department", sa.String(length=80), nullable=False, server_default="General"),
        sa.Column("comment", sa.Text(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="open"),
        sa.Column("resolution_notes", sa.String(length=500), nullable=True),
        sa.Column("resolved_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    op.drop_table("patient_feedback")
    op.drop_table("scheduled_reports")
    op.drop_table("hospital_settings")
