"""Phase 4 Realtime Alarms: ICU monitor staleness and repeated escalation fallback columns.

Revision ID: 0020_phase4_realtime_alarms
Revises: 0019_phase3_safety_concurrency
Create Date: 2026-12-18 09:10:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import context, op

revision: str = "0020_phase4_realtime_alarms"
down_revision: str | None = "0019_phase3_safety_concurrency"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    op.add_column(
        "icu_threshold_configs",
        sa.Column("monitor_stale_seconds", sa.Integer(), nullable=False, server_default="180"),
    )
    op.add_column(
        "icu_threshold_configs",
        sa.Column("escalation_repeat_seconds", sa.Integer(), nullable=False, server_default="120"),
    )
    op.add_column(
        "icu_threshold_configs",
        sa.Column("fallback_after_escalations", sa.Integer(), nullable=False, server_default="2"),
    )

    op.add_column(
        "icu_alarms",
        sa.Column(
            "alarm_type",
            sa.String(length=32),
            nullable=False,
            server_default="physiological",
        ),
    )
    op.add_column(
        "icu_alarms",
        sa.Column(
            "escalation_repeat_count",
            sa.Integer(),
            nullable=False,
            server_default="0",
        ),
    )
    op.add_column(
        "icu_alarms",
        sa.Column("last_escalated_at", sa.DateTime(timezone=True), nullable=True),
    )
    op.add_column(
        "icu_alarms",
        sa.Column("fallback_dispatched_at", sa.DateTime(timezone=True), nullable=True),
    )


def downgrade() -> None:
    bind = op.get_bind()
    if bind.dialect.name == "sqlite" and not context.is_offline_mode():
        with op.batch_alter_table("icu_alarms") as batch_op:
            batch_op.drop_column("fallback_dispatched_at")
            batch_op.drop_column("last_escalated_at")
            batch_op.drop_column("escalation_repeat_count")
            batch_op.drop_column("alarm_type")
        with op.batch_alter_table("icu_threshold_configs") as batch_op:
            batch_op.drop_column("fallback_after_escalations")
            batch_op.drop_column("escalation_repeat_seconds")
            batch_op.drop_column("monitor_stale_seconds")
    else:
        op.drop_column("icu_alarms", "fallback_dispatched_at")
        op.drop_column("icu_alarms", "last_escalated_at")
        op.drop_column("icu_alarms", "escalation_repeat_count")
        op.drop_column("icu_alarms", "alarm_type")
        op.drop_column("icu_threshold_configs", "fallback_after_escalations")
        op.drop_column("icu_threshold_configs", "escalation_repeat_seconds")
        op.drop_column("icu_threshold_configs", "monitor_stale_seconds")
