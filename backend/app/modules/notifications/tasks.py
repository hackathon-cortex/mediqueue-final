"""Celery retry tasks for failed external notifications."""

import asyncio
import uuid

from app.core.db import get_active_session_factory
from app.modules.notifications.service import retry_failed_notification
from app.worker import celery_app


async def _retry(notification_id: str) -> str:
    session_factory = get_active_session_factory()
    async with session_factory() as session:
        msg = await retry_failed_notification(session, uuid.UUID(notification_id))
        return msg.status if msg else "missing"


@celery_app.task(
    bind=True,
    name="notifications.retry_delivery",
    max_retries=3,
    default_retry_delay=30,
)
def retry_notification_task(self, notification_id: str) -> str:
    """Retry sending a failed WhatsApp or email notification."""
    result = asyncio.run(_retry(notification_id))
    if result == "failed":
        raise self.retry(exc=RuntimeError("Notification delivery still failing"))
    return result
