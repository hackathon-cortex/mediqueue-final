"""M13 Review Scheduling: report_reviews table for Section 9 routing.

Revision ID: 0012_m13_review
Revises: 0011_m12_radiology
Create Date: 2026-12-15 05:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0012_m13_review"
down_revision: str | None = "0011_m12_radiology"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "report_reviews",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("report_id", sa.Uuid(as_uuid=True), nullable=False, unique=True),
        sa.Column("report_type", sa.String(length=24), nullable=False),
        sa.Column("order_code", sa.String(length=32), nullable=False),
        sa.Column("doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("original_doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("routing_outcome", sa.String(length=48), nullable=False),
        sa.Column("is_critical", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("critical_flags", sa.JSON(), nullable=False),
        sa.Column("follow_up_visit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("follow_up_date", sa.Date(), nullable=True),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("review_notes", sa.String(length=500), nullable=True),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index("ix_report_reviews_doctor_id", "report_reviews", ["doctor_id"])
    op.create_index("ix_report_reviews_status", "report_reviews", ["status"])


def downgrade() -> None:
    op.drop_index("ix_report_reviews_status", table_name="report_reviews")
    op.drop_index("ix_report_reviews_doctor_id", table_name="report_reviews")
    op.drop_table("report_reviews")
