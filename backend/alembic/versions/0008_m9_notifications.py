"""M9 Notifications: notification_templates and notification_messages tables.

Revision ID: 0008_m9_notifications
Revises: 0007_m8_ai_triage
Create Date: 2026-12-15 01:20:00.000000
"""

from collections.abc import Sequence

import sqlalchemy as sa

from alembic import op

revision: str = "0008_m9_notifications"
down_revision: str | None = "0007_m8_ai_triage"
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
    op.create_table(
        "notification_templates",
        *_base_cols(),
        sa.Column("event_key", sa.String(length=80), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("subject", sa.String(length=200), nullable=True),
        sa.Column("body_template", sa.String(length=1000), nullable=False),
        sa.Column("provider_template_name", sa.String(length=120), nullable=True),
        sa.UniqueConstraint("event_key", "channel", "language", name="uq_notif_tpl_event_chan_lang"),
    )
    op.create_table(
        "notification_messages",
        *_base_cols(),
        sa.Column("recipient_user_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("recipient_role", sa.String(length=64), nullable=True),
        sa.Column("recipient_patient_id", sa.Uuid(as_uuid=True), nullable=True),
        sa.Column("recipient_contact", sa.String(length=255), nullable=True),
        sa.Column("event_key", sa.String(length=80), nullable=False),
        sa.Column("channel", sa.String(length=24), nullable=False),
        sa.Column("language", sa.String(length=8), nullable=False, server_default="en"),
        sa.Column("title", sa.String(length=200), nullable=False),
        sa.Column("body", sa.String(length=1500), nullable=False),
        sa.Column("status", sa.String(length=24), nullable=False, server_default="sent"),
        sa.Column("attempts", sa.Integer(), nullable=False, server_default="1"),
        sa.Column("error_message", sa.String(length=500), nullable=True),
        sa.Column("provider_message_id", sa.String(length=128), nullable=True),
        sa.Column("is_read", sa.Boolean(), nullable=False, server_default=sa.text("false")),
        sa.Column("read_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("metadata_json", sa.JSON(), nullable=False),
    )
    op.create_index("ix_notification_messages_recipient_role", "notification_messages", ["recipient_role"])
    op.create_index("ix_notification_messages_event_key", "notification_messages", ["event_key"])


def downgrade() -> None:
    op.drop_table("notification_messages")
    op.drop_table("notification_templates")
