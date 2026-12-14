"""Celery tasks for appointment hold expiration."""

import asyncio

from app.core.db import AsyncSessionLocal
from app.modules.appointments.service import expire_held_appointments
from app.worker import celery_app


async def _run_expire_holds() -> int:
    async with AsyncSessionLocal() as session:
        return await expire_held_appointments(session)


@celery_app.task(name="appointments.release_expired_slot_holds")
def release_expired_slot_holds_task() -> int:
    """Periodic Celery task releasing 10-minute slot holds that were not paid in time."""
    return asyncio.run(_run_expire_holds())
