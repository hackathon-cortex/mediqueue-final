"""Pydantic schemas for notifications and templates."""

import uuid
from datetime import datetime
from typing import Any

from pydantic import BaseModel, ConfigDict, EmailStr, Field


class WhatsAppNotifyRequest(BaseModel):
    """Send a WhatsApp template notification."""

    phone: str = Field(min_length=6, max_length=32)
    template_name: str = Field(min_length=2, max_length=120)
    language: str = Field(default="en", pattern="^(en|hi|gu)$")
    params: dict[str, Any] = Field(default_factory=dict)
    event_key: str = Field(default="manual_whatsapp", max_length=80)
    simulate_failure: bool = False


class EmailNotifyRequest(BaseModel):
    """Send an email notification."""

    to_email: EmailStr
    subject: str = Field(min_length=2, max_length=200)
    body: str = Field(min_length=2, max_length=1500)
    language: str = Field(default="en", pattern="^(en|hi|gu)$")
    event_key: str = Field(default="manual_email", max_length=80)
    simulate_failure: bool = False


class NotificationTemplateUpsert(BaseModel):
    """Create or update a notification template."""

    event_key: str = Field(min_length=2, max_length=80)
    channel: str = Field(pattern="^(in_app|email|whatsapp|sms|call)$")
    language: str = Field(default="en", pattern="^(en|hi|gu)$")
    subject: str | None = Field(default=None, max_length=200)
    body_template: str = Field(min_length=2, max_length=1000)
    provider_template_name: str | None = Field(default=None, max_length=120)


class NotificationTemplateRead(BaseModel):
    """Notification template schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    event_key: str
    channel: str
    language: str
    subject: str | None
    body_template: str
    provider_template_name: str | None


class NotificationMessageRead(BaseModel):
    """Notification delivery / in-app alert schema."""

    model_config = ConfigDict(from_attributes=True)

    id: uuid.UUID
    recipient_user_id: uuid.UUID | None
    recipient_role: str | None
    recipient_patient_id: uuid.UUID | None
    recipient_contact: str | None
    event_key: str
    channel: str
    language: str
    title: str
    body: str
    status: str
    attempts: int
    error_message: str | None
    provider_message_id: str | None
    is_read: bool
    read_at: datetime | None
    metadata_json: dict[str, Any]
    created_at: datetime
