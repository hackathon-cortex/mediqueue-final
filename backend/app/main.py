"""FastAPI application entrypoint."""

from fastapi import Depends, FastAPI, WebSocket
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import build_audit_router
from app.core.config import settings
from app.core.db import get_db
from app.core.deps import authenticate_websocket, require_permission
from app.core.events import stream_channel_to_websocket
from app.modules.admin.router import router as admin_router
from app.modules.ai.router import router as ai_router
from app.modules.appointments.router import router as appointments_router
from app.modules.auth.router import router as auth_router
from app.modules.beds.router import router as beds_router
from app.modules.billing.router import router as billing_router
from app.modules.clinical.review_service import register_review_handlers
from app.modules.clinical.router import router as clinical_router
from app.modules.icu.router import router as icu_router
from app.modules.icu.service import get_active_alarms_snapshot
from app.modules.lab.router import router as lab_router
from app.modules.notifications.router import router as notifications_router
from app.modules.notifications.service import register_notification_handlers
from app.modules.patients.router import router as patients_router
from app.modules.pharmacy.router import router as pharmacy_router
from app.modules.prescriptions.router import router as prescriptions_router
from app.modules.radiology.router import router as radiology_router
from app.modules.scheduling.router import router as scheduling_router
from app.modules.staff.router import ops_router as staff_ops_router
from app.modules.staff.router import router as staff_router


def create_app() -> FastAPI:
    """Create and configure the FastAPI application."""
    application = FastAPI(
        title=settings.APP_NAME,
        version="0.1.0",
        openapi_url=f"{settings.API_V1_PREFIX}/openapi.json",
        docs_url="/docs",
        redoc_url="/redoc",
    )

    application.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins_list,
        allow_credentials=True,
        allow_methods=["*"],
        allow_headers=["*"],
    )

    @application.get(f"{settings.API_V1_PREFIX}/health", tags=["Health"])
    async def health_check() -> dict[str, str]:
        """Return service health status."""
        return {
            "status": "ok",
            "service": "roshan-hms-backend",
            "environment": settings.APP_ENV,
        }

    api_prefix = settings.API_V1_PREFIX
    application.include_router(auth_router, prefix=api_prefix)
    application.include_router(staff_router, prefix=api_prefix)
    application.include_router(staff_ops_router, prefix=api_prefix)
    application.include_router(patients_router, prefix=api_prefix)
    application.include_router(scheduling_router, prefix=api_prefix)
    application.include_router(appointments_router, prefix=api_prefix)
    application.include_router(billing_router, prefix=api_prefix)
    application.include_router(clinical_router, prefix=api_prefix)
    application.include_router(ai_router, prefix=api_prefix)
    application.include_router(notifications_router, prefix=api_prefix)
    application.include_router(prescriptions_router, prefix=api_prefix)
    application.include_router(pharmacy_router, prefix=api_prefix)
    application.include_router(lab_router, prefix=api_prefix)
    application.include_router(radiology_router, prefix=api_prefix)
    application.include_router(beds_router, prefix=api_prefix)
    application.include_router(icu_router, prefix=api_prefix)
    application.include_router(admin_router, prefix=api_prefix)
    application.include_router(build_audit_router(require_permission), prefix=api_prefix)

    register_notification_handlers()
    register_review_handlers()

    @application.websocket("/ws/queue")
    async def ws_queue(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        """Real-time OPD queue and wait-time stream."""
        user = await authenticate_websocket(websocket, db, ("queue:read",))
        if user is None:
            return
        await stream_channel_to_websocket("ws:queue", websocket, user=user)

    @application.websocket("/ws/beds")
    async def ws_beds(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        """Real-time inpatient bed board stream."""
        user = await authenticate_websocket(websocket, db, ("beds:read",))
        if user is None:
            return
        await stream_channel_to_websocket("ws:beds", websocket, user=user)

    @application.websocket("/ws/alarms")
    async def ws_alarms(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        """Real-time ICU physiological alarm & emergency code stream."""
        user = await authenticate_websocket(websocket, db, ("icu:read",))
        if user is None:
            return
        initial_snapshot = await get_active_alarms_snapshot(db)

        async def _initial() -> dict:
            return initial_snapshot

        await stream_channel_to_websocket(
            "ws:alarms",
            websocket,
            user=user,
            initial_payload_fn=_initial,
        )

    @application.websocket("/ws/admin")
    async def ws_admin(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        """Real-time Admin Command Centre overview stream."""
        user = await authenticate_websocket(websocket, db, ("admin:overview",))
        if user is None:
            return
        await stream_channel_to_websocket("ws:admin", websocket, user=user)

    @application.websocket("/ws/slots")
    async def ws_slots(
        websocket: WebSocket,
        db: AsyncSession = Depends(get_db),
    ) -> None:
        """Real-time doctor schedule slot hold/release/booking stream."""
        user = await authenticate_websocket(
            websocket,
            db,
            ("scheduling:read", "appointments:read", "appointments:read_own"),
        )
        if user is None:
            return
        await stream_channel_to_websocket("ws:slots", websocket, user=user)

    return application


app = create_app()
