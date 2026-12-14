"""M8 AI Triage: triage_assessments table.

Revision ID: 0007_m8_ai_triage
Revises: 0006_m7_clinical
Create Date: 2026-12-15 01:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0007_m8_ai_triage"
down_revision: str | None = "0006_m7_clinical"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "triage_assessments",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("inputs_json", sa.JSON(), nullable=False),
        sa.Column("model_version", sa.String(length=64), nullable=False),
        sa.Column("suggested_urgency", sa.String(length=24), nullable=False),
        sa.Column("suggested_specialty", sa.String(length=120), nullable=False),
        sa.Column("suggested_doctors", sa.JSON(), nullable=False),
        sa.Column("matched_rules", sa.JSON(), nullable=False),
        sa.Column("human_decision", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("final_urgency", sa.String(length=24), nullable=False),
        sa.Column("final_specialty", sa.String(length=120), nullable=False),
        sa.Column("override_reason", sa.String(length=500), nullable=True),
        sa.Column("decided_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("emergency_triggered", sa.Boolean(), nullable=False, server_default=sa.text("false")),
    )
    op.create_index("ix_triage_assessments_patient_id", "triage_assessments", ["patient_id"])
    op.create_index("ix_triage_assessments_visit_id", "triage_assessments", ["visit_id"])


def downgrade() -> None:
    op.drop_table("triage_assessments")
