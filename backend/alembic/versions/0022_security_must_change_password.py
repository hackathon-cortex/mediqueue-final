"""Add user_accounts.must_change_password flag for seeded/reset accounts (BUG-003).

Revision ID: 0022_security_must_change_password
Revises: 0021_fix_patient_identity_drift
Create Date: 2026-12-22 09:05:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0022_security_must_change_password"
down_revision: str | None = "0021_fix_patient_identity_drift"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def _has_column(table_name: str, column_name: str) -> bool:
    if context.is_offline_mode():
        return False
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        row = bind.execute(
            sa.text(
                "SELECT 1 FROM information_schema.columns "
                "WHERE table_schema = current_schema() "
                "AND table_name = :table_name AND column_name = :column_name"
            ),
            {"table_name": table_name, "column_name": column_name},
        ).first()
        return row is not None
    inspector = sa.inspect(bind)
    return any(col["name"] == column_name for col in inspector.get_columns(table_name))


def upgrade() -> None:
    bind = op.get_bind()
    if context.is_offline_mode() and bind.dialect.name == "postgresql":
        op.execute(
            "ALTER TABLE user_accounts ADD COLUMN IF NOT EXISTS "
            "must_change_password BOOLEAN NOT NULL DEFAULT false"
        )
        return

    if not _has_column("user_accounts", "must_change_password"):
        op.add_column(
            "user_accounts",
            sa.Column(
                "must_change_password",
                sa.Boolean(),
                nullable=False,
                server_default=sa.text("false"),
            ),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        if _has_column("user_accounts", "must_change_password"):
            with op.batch_alter_table("user_accounts") as batch_op:
                batch_op.drop_column("must_change_password")
        return

    if context.is_offline_mode() and bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE user_accounts DROP COLUMN IF EXISTS must_change_password")
        return

    if _has_column("user_accounts", "must_change_password"):
        op.drop_column("user_accounts", "must_change_password")
