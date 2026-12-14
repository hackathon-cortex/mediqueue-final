"""M3 Patients: patients table.

Revision ID: 0002_m3_patients
Revises: 0001_m1_foundation
Create Date: 2026-12-14 23:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0002_m3_patients"
down_revision: str | None = "0001_m1_foundation"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.create_table(
        "patients",
        sa.Column("id", sa.Uuid(as_uuid=True), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("is_deleted", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("deleted_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("patient_code", sa.String(length=32), nullable=False, unique=True),
        sa.Column("phone", sa.String(length=32), nullable=False),
        sa.Column("family_suffix", sa.String(length=8), nullable=False, server_default="01"),
        sa.Column("family_code", sa.String(length=48), nullable=False, unique=True),
        sa.Column("user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("full_name", sa.String(length=160), nullable=False),
        sa.Column("age", sa.Integer(), nullable=True),
        sa.Column("date_of_birth", sa.Date(), nullable=True),
        sa.Column("gender", sa.String(length=24), nullable=False, server_default="other"),
        sa.Column("address", sa.String(length=500), nullable=True),
        sa.Column("blood_group", sa.String(length=12), nullable=True),
        sa.Column("emergency_contact", sa.String(length=160), nullable=True),
        sa.Column("allergies", sa.JSON(), nullable=False),
        sa.Column("chronic_conditions", sa.JSON(), nullable=False),
        sa.Column("current_medicines", sa.JSON(), nullable=False),
        sa.Column("background_notes", sa.String(length=1000), nullable=True),
    )
    op.create_index("ix_patients_patient_code", "patients", ["patient_code"])
    op.create_index("ix_patients_phone", "patients", ["phone"])
    op.create_index("ix_patients_family_code", "patients", ["family_code"])
    op.create_index("ix_patients_full_name", "patients", ["full_name"])
    op.create_index("ix_patients_is_deleted", "patients", ["is_deleted"])


def downgrade() -> None:
    op.drop_table("patients")
