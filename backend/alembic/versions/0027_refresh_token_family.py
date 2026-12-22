"""Add refresh_tokens.family_id and replaced_by_jti for reuse detection (BUG-021).

Revision ID: 0027_refresh_token_family
Revises: 0026_patient_self_service_safety
Create Date: 2026-12-22 10:40:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0027_refresh_token_family"
down_revision: str | None = "0026_patient_self_service_safety"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    op.add_column("refresh_tokens", sa.Column("family_id", sa.Uuid(as_uuid=True), nullable=True))
    op.add_column("refresh_tokens", sa.Column("replaced_by_jti", sa.String(length=64), nullable=True))

    if not context.is_offline_mode():
        op.execute(sa.text("UPDATE refresh_tokens SET family_id = id WHERE family_id IS NULL"))

    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("refresh_tokens") as batch_op:
            batch_op.alter_column("family_id", existing_type=sa.Uuid(as_uuid=True), nullable=False)
    else:
        op.alter_column("refresh_tokens", "family_id", existing_type=sa.Uuid(as_uuid=True), nullable=False)

    op.create_index("ix_refresh_tokens_family_id", "refresh_tokens", ["family_id"])


def downgrade() -> None:
    op.drop_index("ix_refresh_tokens_family_id", table_name="refresh_tokens")
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("refresh_tokens") as batch_op:
            batch_op.drop_column("replaced_by_jti")
            batch_op.drop_column("family_id")
    else:
        op.drop_column("refresh_tokens", "replaced_by_jti")
        op.drop_column("refresh_tokens", "family_id")
