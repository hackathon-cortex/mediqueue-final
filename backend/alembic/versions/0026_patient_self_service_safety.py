"""Add patient_reported_updates, patients.preferred_language, and partial unique phone index (BUG-006/BUG-007).

Revision ID: 0026_patient_self_service_safety
Revises: 0025_foreign_keys
Create Date: 2026-12-22 10:15:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0026_patient_self_service_safety"
down_revision: str | None = "0025_foreign_keys"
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
    bind = op.get_bind()
    is_pg = bind.dialect.name == "postgresql"

    # 1. patients.preferred_language
    op.add_column(
        "patients",
        sa.Column(
            "preferred_language",
            sa.String(length=8),
            nullable=False,
            server_default="en",
        ),
    )

    # 2. patient_reported_updates table
    op.create_table(
        "patient_reported_updates",
        *_base_cols(),
        sa.Column(
            "patient_id",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "patients.id",
                name="fk_patient_reported_updates_patient_id",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column(
            "submitted_by",
            sa.Uuid(as_uuid=True),
            sa.ForeignKey(
                "user_accounts.id",
                name="fk_patient_reported_updates_submitted_by",
                ondelete="RESTRICT",
            ),
            nullable=False,
        ),
        sa.Column("payload_json", sa.JSON(), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="pending"),
        sa.Column("reviewed_by", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("reviewed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("review_notes", sa.String(length=500), nullable=True),
    )
    op.create_index(
        "ix_patient_reported_updates_patient_id",
        "patient_reported_updates",
        ["patient_id"],
    )
    op.create_index(
        "ix_patient_reported_updates_submitted_by",
        "patient_reported_updates",
        ["submitted_by"],
    )
    op.create_index(
        "ix_patient_reported_updates_status",
        "patient_reported_updates",
        ["status"],
    )

    # 3. Check for duplicate active phone numbers on user_accounts before adding unique partial index
    if not context.is_offline_mode():
        false_lit = "false" if is_pg else "0"
        dups = bind.execute(
            sa.text(
                f"SELECT phone, COUNT(*) AS cnt FROM user_accounts "
                f"WHERE is_deleted = {false_lit} AND phone IS NOT NULL "
                f"GROUP BY phone HAVING COUNT(*) > 1"
            )
        ).all()
        if dups:
            formatted = ", ".join(f"{row[0]} ({row[1]} rows)" for row in dups)
            raise RuntimeError(
                "Cannot create partial unique index uq_user_accounts_active_phone; "
                f"duplicate active phones exist: {formatted}"
            )

    if is_pg:
        with op.get_context().autocommit_block():
            op.execute(
                sa.text(
                    "CREATE UNIQUE INDEX CONCURRENTLY IF NOT EXISTS uq_user_accounts_active_phone "
                    "ON user_accounts (phone) WHERE is_deleted = false AND phone IS NOT NULL"
                )
            )
    else:
        op.create_index(
            "uq_user_accounts_active_phone",
            "user_accounts",
            ["phone"],
            unique=True,
            sqlite_where=sa.text("is_deleted = 0 AND phone IS NOT NULL"),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        with op.get_context().autocommit_block():
            op.execute(sa.text("DROP INDEX CONCURRENTLY IF EXISTS uq_user_accounts_active_phone"))
    else:
        op.drop_index("uq_user_accounts_active_phone", table_name="user_accounts")

    op.drop_index("ix_patient_reported_updates_status", table_name="patient_reported_updates")
    op.drop_index("ix_patient_reported_updates_submitted_by", table_name="patient_reported_updates")
    op.drop_index("ix_patient_reported_updates_patient_id", table_name="patient_reported_updates")
    op.drop_table("patient_reported_updates")

    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("patients") as batch_op:
            batch_op.drop_column("preferred_language")
    else:
        op.drop_column("patients", "preferred_language")
