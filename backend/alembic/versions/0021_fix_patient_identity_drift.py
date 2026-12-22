"""Fix patient_registrations.issued_by and patient_aliases.created_by schema drift (BUG-002).

Revision ID: 0021_fix_patient_identity_drift
Revises: 0020_phase4_realtime_alarms
Create Date: 2026-12-22 08:45:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0021_fix_patient_identity_drift"
down_revision: str | None = "0020_phase4_realtime_alarms"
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
            "ALTER TABLE patient_registrations ADD COLUMN IF NOT EXISTS issued_by UUID NULL"
        )
        op.execute(
            "ALTER TABLE patient_aliases ADD COLUMN IF NOT EXISTS created_by UUID NULL"
        )
        return

    if not _has_column("patient_registrations", "issued_by"):
        op.add_column(
            "patient_registrations",
            sa.Column("issued_by", sa.Uuid(as_uuid=True), nullable=True),
        )
    if not _has_column("patient_aliases", "created_by"):
        op.add_column(
            "patient_aliases",
            sa.Column("created_by", sa.Uuid(as_uuid=True), nullable=True),
        )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        if _has_column("patient_aliases", "created_by"):
            with op.batch_alter_table("patient_aliases") as batch_op:
                batch_op.drop_column("created_by")
        if _has_column("patient_registrations", "issued_by"):
            with op.batch_alter_table("patient_registrations") as batch_op:
                batch_op.drop_column("issued_by")
        return

    if context.is_offline_mode() and bind.dialect.name == "postgresql":
        op.execute("ALTER TABLE patient_aliases DROP COLUMN IF EXISTS created_by")
        op.execute("ALTER TABLE patient_registrations DROP COLUMN IF EXISTS issued_by")
        return

    if _has_column("patient_aliases", "created_by"):
        op.drop_column("patient_aliases", "created_by")
    if _has_column("patient_registrations", "issued_by"):
        op.drop_column("patient_registrations", "issued_by")
