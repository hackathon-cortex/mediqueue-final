"""Notification templates and delivery log ORM models."""

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import (
    JSON,
    Boolean,
    DateTime,
    ForeignKey,
    Index,
    Integer,
    String,
    UniqueConstraint,
    Uuid,
    text,
)
from sqlalchemy.orm import Mapped, mapped_column

from app.core.db import Base, BaseModelMixin


class NotificationTemplate(Base, BaseModelMixin):
    """Multilingual notification template per event, channel, and language."""

    __tablename__ = "notification_templates"
    __table_args__ = (
        UniqueConstraint("event_key", "channel", "language", name="uq_notif_tpl_event_chan_lang"),
    )

    event_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(24), nullable=False)  # in_app, email, whatsapp
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    subject: Mapped[str | None] = mapped_column(String(200), nullable=True)
    body_template: Mapped[str] = mapped_column(String(1000), nullable=False)
    provider_template_name: Mapped[str | None] = mapped_column(String(120), nullable=True)


class NotificationMessage(Base, BaseModelMixin):
    """Notification delivery record (in-app, email, WhatsApp) with retry & read tracking."""

    __tablename__ = "notification_messages"
    __table_args__ = (
        Index(
            "ix_notification_messages_active_user_read",
            "recipient_user_id",
            "is_read",
            sqlite_where=text("is_deleted = 0"),
            postgresql_where=text("is_deleted = false"),
        ),
    )

    recipient_user_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "user_accounts.id",
            name="fk_notification_messages_recipient_user_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    recipient_role: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    recipient_patient_id: Mapped[uuid.UUID | None] = mapped_column(
        Uuid(as_uuid=True),
        ForeignKey(
            "patients.id",
            name="fk_notification_messages_recipient_patient_id",
            ondelete="RESTRICT",
        ),
        nullable=True,
        index=True,
    )
    recipient_contact: Mapped[str | None] = mapped_column(String(255), nullable=True)

    event_key: Mapped[str] = mapped_column(String(80), nullable=False, index=True)
    channel: Mapped[str] = mapped_column(String(24), nullable=False, index=True)
    language: Mapped[str] = mapped_column(String(8), nullable=False, default="en")
    title: Mapped[str] = mapped_column(String(200), nullable=False)
    body: Mapped[str] = mapped_column(String(1500), nullable=False)

    status: Mapped[str] = mapped_column(String(24), nullable=False, default="sent", index=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=1)
    error_message: Mapped[str | None] = mapped_column(String(500), nullable=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)

    is_read: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, index=True)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    metadata_json: Mapped[dict[str, Any]] = mapped_column(JSON, nullable=False, default=dict)
