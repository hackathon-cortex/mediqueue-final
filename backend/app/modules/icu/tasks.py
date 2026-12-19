"""Celery periodic tasks for ICU alarm escalations and monitor staleness watchdog."""

import asyncio

from app.core.db import get_active_session_factory
from app.modules.icu.service import check_stale_monitors, run_icu_escalations
from app.worker import celery_app


async def _check_escalations_async() -> dict[str, int]:
    session_factory = get_active_session_factory()
    async with session_factory() as db:
        return await run_icu_escalations(db)


async def _check_stale_monitors_async() -> dict[str, int]:
    session_factory = get_active_session_factory()
    async with session_factory() as db:
        alarms = await check_stale_monitors(db)
        return {"alarms_created": len(alarms)}


@celery_app.task(name="icu.check_alarm_escalations")
def check_alarm_escalations_task() -> dict[str, int]:
    """Escalate unacknowledged ICU alarms on configured schedule."""
    return asyncio.run(_check_escalations_async())


@celery_app.task(name="icu.check_stale_monitors")
def check_stale_monitors_task() -> dict[str, int]:
    """Detect occupied ICU/monitored beds with stale telemetry and raise critical alarms."""
    return asyncio.run(_check_stale_monitors_async())
