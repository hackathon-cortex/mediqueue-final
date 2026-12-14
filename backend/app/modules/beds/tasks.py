"""Celery scheduled task for daily inpatient bed charges."""

import asyncio

from app.core.db import get_active_session_factory
from app.modules.beds.service import bill_daily_bed_charges
from app.worker import celery_app


async def _run_daily_bed_charges_async() -> int:
    session_factory = get_active_session_factory()
    async with session_factory() as db:
        return await bill_daily_bed_charges(db)


@celery_app.task(name="beds.bill_daily_bed_charges")
def bill_daily_bed_charges_task() -> int:
    """Bill daily bed occupancy rates for active inpatient admissions."""
    return asyncio.run(_run_daily_bed_charges_async())
