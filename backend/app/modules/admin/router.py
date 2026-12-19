"""Admin Command Centre, Analytics Dashboards, Exports, Settings & Feedback endpoints."""

import uuid
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, Response, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.admin import service
from app.modules.admin.export import export_analytics_excel, export_analytics_pdf
from app.modules.admin.schemas import (
    FeedbackCreate,
    FeedbackRead,
    FeedbackResolveRequest,
    HospitalSettingRead,
    OperationalLimitsRead,
    OperationalLimitsUpdate,
    ScheduledReportCreate,
    ScheduledReportRead,
    SettingUpsertRequest,
)

router = APIRouter(tags=["Admin Command Centre & Analytics"])


@router.get("/admin/overview")
async def get_admin_overview(
    current_user: CurrentUser = Depends(require_permission("admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Live hospital command centre metrics across OPD, beds, ICU, labs, pharmacy, and doctors."""
    return await service.get_live_overview(db, actor=current_user)


@router.get("/analytics/{dashboard}")
async def get_analytics_dashboard(
    dashboard: str,
    current_user: CurrentUser = Depends(require_permission("admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Return KPIs and chart series for any of the 10 dashboards (enforcing admin_level visibility)."""
    return await service.get_analytics_dashboard(db, dashboard=dashboard, actor=current_user)


@router.get("/analytics/{dashboard}/export")
async def export_analytics_dashboard(
    dashboard: str,
    format_type: str = Query(default="pdf", alias="format", pattern="^(pdf|excel)$"),
    current_user: CurrentUser = Depends(require_permission("admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> Response:
    """Export an analytics dashboard to PDF or Excel (.xlsx)."""
    data = await service.get_analytics_dashboard(db, dashboard=dashboard, actor=current_user)
    if format_type == "excel":
        xlsx = export_analytics_excel(dashboard, data)
        return Response(
            content=xlsx,
            media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            headers={"Content-Disposition": f'attachment; filename="{dashboard}.xlsx"'},
        )
    pdf_bytes = export_analytics_pdf(dashboard, data)
    return Response(
        content=pdf_bytes,
        media_type="application/pdf",
        headers={"Content-Disposition": f'inline; filename="{dashboard}.pdf"'},
    )


@router.post("/reports/schedule", response_model=ScheduledReportRead, status_code=status.HTTP_201_CREATED)
async def schedule_report(
    payload: ScheduledReportCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("admin:overview", "admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> ScheduledReportRead:
    """Create a recurring daily/weekly/monthly scheduled report."""
    rep = await service.create_scheduled_report(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return ScheduledReportRead.model_validate(rep)


@router.get("/reports/schedule", response_model=list[ScheduledReportRead])
async def get_scheduled_reports(
    _current_user: CurrentUser = Depends(require_permission("admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> list[ScheduledReportRead]:
    """List scheduled analytics reports."""
    rows = await service.list_scheduled_reports(db)
    return [ScheduledReportRead.model_validate(r) for r in rows]


@router.get("/settings", response_model=list[HospitalSettingRead])
async def get_settings_list(
    _current_user: CurrentUser = Depends(require_any_permission("admin:settings", "admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> list[HospitalSettingRead]:
    """List hospital configurable policy & clinical threshold settings."""
    rows = await service.list_settings(db)
    return [HospitalSettingRead.model_validate(r) for r in rows]


@router.put("/settings", response_model=HospitalSettingRead)
async def update_setting(
    payload: SettingUpsertRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> HospitalSettingRead:
    """Create or update a configurable hospital setting."""
    row = await service.upsert_setting(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return HospitalSettingRead.model_validate(row)


@router.get("/settings/operational", response_model=OperationalLimitsRead)
async def get_operational_settings(
    _current_user: CurrentUser = Depends(require_any_permission("admin:overview", "admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> OperationalLimitsRead:
    """Return consolidated operational and clinical-timing configuration limits."""
    return await service.get_operational_limits(db)


@router.put("/settings/operational", response_model=OperationalLimitsRead)
async def update_operational_settings(
    payload: OperationalLimitsUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> OperationalLimitsRead:
    """Update hospital operational and clinical-timing limits with audit logging."""
    return await service.update_operational_limits(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )


@router.post("/feedback", response_model=FeedbackRead, status_code=status.HTTP_201_CREATED)
async def submit_feedback(
    payload: FeedbackCreate,
    request: Request,
    current_user: CurrentUser = Depends(
        require_any_permission("patients:write_own", "patients:write", "admin:overview")
    ),
    db: AsyncSession = Depends(get_db),
) -> FeedbackRead:
    """Submit patient feedback or complaint."""
    fb = await service.submit_feedback(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return FeedbackRead.model_validate(fb)


@router.get("/feedback", response_model=list[FeedbackRead])
async def list_feedback(
    current_user: CurrentUser = Depends(require_any_permission("admin:overview", "patients:read_own")),
    db: AsyncSession = Depends(get_db),
) -> list[FeedbackRead]:
    """List patient feedback and complaints (patients see only own items)."""
    rows = await service.list_feedback(db, actor=current_user)
    return [FeedbackRead.model_validate(r) for r in rows]


@router.put("/feedback/{feedback_id}/resolve", response_model=FeedbackRead)
async def resolve_feedback(
    feedback_id: uuid.UUID,
    payload: FeedbackResolveRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:overview")),
    db: AsyncSession = Depends(get_db),
) -> FeedbackRead:
    """Admin marks a patient feedback or complaint as in_review or resolved."""
    fb = await service.resolve_feedback(
        db,
        feedback_id=feedback_id,
        payload=payload,
        actor=current_user,
        ip_address=get_client_ip(request),
    )
    return FeedbackRead.model_validate(fb)
