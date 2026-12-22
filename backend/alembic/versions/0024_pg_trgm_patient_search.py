"""Add pg_trgm extension and GIN trigram indexes for patient search (BUG-004).

Revision ID: 0024_pg_trgm_patient_search
Revises: 0023_missing_indexes
Create Date: 2026-12-22 09:30:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0024_pg_trgm_patient_search"
down_revision: str | None = "0023_missing_indexes"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

_TRGM_INDEXES: tuple[tuple[str, str, str], ...] = (
    ("ix_patients_full_name_trgm", "patients", "full_name"),
    ("ix_patients_patient_code_trgm", "patients", "patient_code"),
    ("ix_patients_phone_trgm", "patients", "phone"),
    ("ix_patient_aliases_alias_code_trgm", "patient_aliases", "alias_code"),
)


def upgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    op.execute(sa.text("CREATE EXTENSION IF NOT EXISTS pg_trgm"))
    with op.get_context().autocommit_block():
        for idx_name, table, col in _TRGM_INDEXES:
            op.execute(
                sa.text(
                    f'CREATE INDEX CONCURRENTLY IF NOT EXISTS "{idx_name}" '
                    f'ON "{table}" USING gin ("{col}" gin_trgm_ops)'
                )
            )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return

    with op.get_context().autocommit_block():
        for idx_name, _table, _col in reversed(_TRGM_INDEXES):
            op.execute(sa.text(f'DROP INDEX CONCURRENTLY IF EXISTS "{idx_name}"'))
