"""Phase 2 Queue and Referrals: queue_tokens aging/return columns and patient_referrals table.

Revision ID: 0018_phase2_queue_referrals
Revises: 0017_phase1_patient_identity
Create Date: 2026-12-18 09:00:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0018_phase2_queue_referrals"
down_revision: str | None = "0017_phase1_patient_identity"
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
    op.add_column("queue_tokens", sa.Column("wait_started_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("queue_tokens", sa.Column("returned_reason", sa.String(length=500), nullable=True))
    op.add_column(
        "queue_tokens",
        sa.Column("returned_from_doctor_id", sa.Uuid(as_uuid=True), nullable=True),
    )
    op.add_column("queue_tokens", sa.Column("referral_id", sa.Uuid(as_uuid=True), nullable=True))

    op.create_table(
        "patient_referrals",
        *_base_cols(),
        sa.Column("visit_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("patient_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("from_doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("to_doctor_id", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("to_department", sa.String(length=80), nullable=True),
        sa.Column("reason", sa.String(length=500), nullable=False),
        sa.Column("urgency", sa.String(length=24), nullable=False, server_default="routine"),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="active"),
        sa.Column("new_token_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("referred_by", sa.Uuid(as_uuid=True), nullable=False),
        sa.Column("referred_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_patient_referrals_visit_id", "patient_referrals", ["visit_id"])
    op.create_index("ix_patient_referrals_patient_id", "patient_referrals", ["patient_id"])
    op.create_index("ix_patient_referrals_from_doctor_id", "patient_referrals", ["from_doctor_id"])
    op.create_index("ix_patient_referrals_to_doctor_id", "patient_referrals", ["to_doctor_id"])
    op.create_index("ix_patient_referrals_is_deleted", "patient_referrals", ["is_deleted"])


def downgrade() -> None:
    op.drop_index("ix_patient_referrals_is_deleted", table_name="patient_referrals")
    op.drop_index("ix_patient_referrals_to_doctor_id", table_name="patient_referrals")
    op.drop_index("ix_patient_referrals_from_doctor_id", table_name="patient_referrals")
    op.drop_index("ix_patient_referrals_patient_id", table_name="patient_referrals")
    op.drop_index("ix_patient_referrals_visit_id", table_name="patient_referrals")
    op.drop_table("patient_referrals")

    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("queue_tokens") as batch_op:
            batch_op.drop_column("referral_id")
            batch_op.drop_column("returned_from_doctor_id")
            batch_op.drop_column("returned_reason")
            batch_op.drop_column("wait_started_at")
    else:
        op.drop_column("queue_tokens", "referral_id")
        op.drop_column("queue_tokens", "returned_from_doctor_id")
        op.drop_column("queue_tokens", "returned_reason")
        op.drop_column("queue_tokens", "wait_started_at")
