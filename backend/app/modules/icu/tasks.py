"""Celery periodic task for checking unacknowledged ICU alarms and escalating them."""

import asyncio

from app.core.db import get_active_session_factory
from app.modules.icu.service import run_icu_escalations
from app.worker import celery_app


async def _check_escalations_async() -> dict[str, int]:
    session_factory = get_active_session_factory()
    async with session_factory() as db:
        return await run_icu_escalations(db)


@celery_app.task(name="icu.check_alarm_escalations")
def check_alarm_escalations_task() -> dict[str, int]:
    """Escalate unacknowledged ICU alarms on configured schedule."""
    return asyncio.run(_check_escalations_async())
