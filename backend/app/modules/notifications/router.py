"""Notifications API endpoints."""

import uuid

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import CurrentUser, get_client_ip, require_permission
from app.modules.notifications import service
from app.modules.notifications.schemas import (
    EmailNotifyRequest,
    NotificationMessageRead,
    NotificationTemplateRead,
    NotificationTemplateUpsert,
    WhatsAppNotifyRequest,
)

router = APIRouter(tags=["Notifications"])


@router.post(
    "/notify/whatsapp",
    response_model=NotificationMessageRead,
    status_code=status.HTTP_201_CREATED,
)
async def send_whatsapp(
    payload: WhatsAppNotifyRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("notifications:send")),
    db: AsyncSession = Depends(get_db),
) -> NotificationMessageRead:
    """Send a WhatsApp template message."""
    msg = await service.send_whatsapp_direct(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return NotificationMessageRead.model_validate(msg)


@router.post(
    "/notify/email",
    response_model=NotificationMessageRead,
    status_code=status.HTTP_201_CREATED,
)
async def send_email(
    payload: EmailNotifyRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("notifications:send")),
    db: AsyncSession = Depends(get_db),
) -> NotificationMessageRead:
    """Send an email notification."""
    msg = await service.send_email_direct(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return NotificationMessageRead.model_validate(msg)


@router.get("/notifications", response_model=list[NotificationMessageRead])
async def list_notifications(
    channel: str | None = Query(default=None),
    unread_only: bool = Query(default=False),
    current_user: CurrentUser = Depends(require_permission("notifications:read")),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationMessageRead]:
    """List in-app notifications & delivery logs scoped to the current user/role."""
    rows = await service.list_notifications(
        db, actor=current_user, channel=channel, unread_only=unread_only
    )
    return [NotificationMessageRead.model_validate(r) for r in rows]


@router.patch(
    "/notifications/{notification_id}/read",
    response_model=NotificationMessageRead,
)
async def mark_read(
    notification_id: uuid.UUID,
    current_user: CurrentUser = Depends(require_permission("notifications:read")),
    db: AsyncSession = Depends(get_db),
) -> NotificationMessageRead:
    """Mark a notification as read."""
    msg = await service.mark_notification_read(
        db, notification_id=notification_id, actor=current_user
    )
    return NotificationMessageRead.model_validate(msg)


@router.get("/notifications/templates", response_model=list[NotificationTemplateRead])
async def get_templates(
    _current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> list[NotificationTemplateRead]:
    """List multilingual notification templates."""
    rows = await service.list_templates(db)
    return [NotificationTemplateRead.model_validate(r) for r in rows]


@router.put("/notifications/templates", response_model=NotificationTemplateRead)
async def upsert_template(
    payload: NotificationTemplateUpsert,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> NotificationTemplateRead:
    """Create or update a notification template."""
    tpl = await service.upsert_template(
        db,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return NotificationTemplateRead.model_validate(tpl)
