"""Celery application configuration and beat schedule."""

from celery import Celery

from app.core.config import settings

celery_app = Celery(
    "roshan_hms",
    broker=settings.CELERY_BROKER_URL,
    backend=settings.CELERY_RESULT_BACKEND,
    include=[
        "app.modules.appointments.tasks",
        "app.modules.notifications.tasks",
        "app.modules.beds.tasks",
        "app.modules.icu.tasks",
    ],
)

celery_app.conf.update(
    timezone="UTC",
    enable_utc=True,
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    task_track_started=True,
    beat_schedule={
        "release-expired-slot-holds": {
            "task": "appointments.release_expired_slot_holds",
            "schedule": 60.0,
        },
        "bill-daily-bed-charges": {
            "task": "beds.bill_daily_bed_charges",
            "schedule": 86400.0,
        },
        "check-icu-alarm-escalations": {
            "task": "icu.check_alarm_escalations",
            "schedule": 30.0,
        },
        "check-stale-icu-monitors": {
            "task": "icu.check_stale_monitors",
            "schedule": 30.0,
        },
    },
)
