"""ICU API endpoints: readings, configurable thresholds, alarms, escalations, nursing & handovers."""

import uuid
from datetime import datetime
from typing import Any

from fastapi import APIRouter, Depends, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_db
from app.core.deps import (
    CurrentUser,
    get_client_ip,
    require_any_permission,
    require_permission,
)
from app.modules.icu import service
from app.modules.icu.schemas import (
    AlarmAckRequest,
    EmergencyCodeBroadcast,
    HandoverCreate,
    HandoverRead,
    IcuAlarmRead,
    IcuReadingCreate,
    IcuReadingRead,
    IcuThresholdRead,
    IcuThresholdUpdate,
    NursingReportCreate,
    NursingReportRead,
)

router = APIRouter(tags=["ICU & Critical Care"])


@router.get("/icu/thresholds", response_model=IcuThresholdRead)
async def get_thresholds(
    _current_user: CurrentUser = Depends(require_any_permission("icu:read", "admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> IcuThresholdRead:
    """Get admin-configurable ICU alarm thresholds & escalation timings."""
    cfg = await service.ensure_icu_thresholds(db)
    await db.commit()
    return IcuThresholdRead.model_validate(cfg)


@router.put("/icu/thresholds", response_model=IcuThresholdRead)
async def put_thresholds(
    payload: IcuThresholdUpdate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("admin:settings")),
    db: AsyncSession = Depends(get_db),
) -> IcuThresholdRead:
    """Update ICU alarm thresholds and escalation interval."""
    cfg = await service.update_icu_thresholds(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return IcuThresholdRead.model_validate(cfg)


@router.post("/icu/readings", status_code=status.HTTP_201_CREATED)
async def create_reading(
    payload: IcuReadingCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("icu:write")),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Record bedside ICU vitals, calculate NEWS2 score, and trigger alarm if threshold crossed."""
    out = await service.record_icu_reading(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return {
        "reading": IcuReadingRead.model_validate(out["reading"]).model_dump(mode="json"),
        "alarm": IcuAlarmRead.model_validate(out["alarm"]).model_dump(mode="json")
        if out["alarm"]
        else None,
    }


@router.get("/icu/alerts", response_model=list[IcuAlarmRead])
async def list_alerts(
    status_filter: str | None = Query(default=None, alias="status"),
    _current_user: CurrentUser = Depends(require_any_permission("icu:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> list[IcuAlarmRead]:
    """List ICU physiological alarms and emergency codes."""
    rows = await service.list_icu_alarms(db, status_filter=status_filter)
    return [IcuAlarmRead.model_validate(a) for a in rows]


@router.post("/icu/alerts/{alarm_id}/ack", response_model=IcuAlarmRead)
async def ack_alert(
    alarm_id: uuid.UUID,
    payload: AlarmAckRequest,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("icu:write", "clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> IcuAlarmRead:
    """Acknowledge an ICU alarm and halt escalation."""
    alarm = await service.acknowledge_icu_alarm(
        db, alarm_id=alarm_id, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return IcuAlarmRead.model_validate(alarm)


@router.post("/icu/alarms/check-escalations")
async def trigger_escalations(
    now: datetime | None = Query(default=None),
    _current_user: CurrentUser = Depends(
        require_any_permission("icu:write", "admin:settings", "clinical:write")
    ),
    db: AsyncSession = Depends(get_db),
) -> dict[str, int]:
    """Run ICU escalation sweep (accepts controllable clock `now` for automated verification)."""
    return await service.run_icu_escalations(db, now=now)


@router.post("/icu/monitors/check-stale", response_model=list[IcuAlarmRead])
async def check_stale_monitors(
    now: datetime | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_permission("icu:write")),
    db: AsyncSession = Depends(get_db),
) -> list[IcuAlarmRead]:
    """Run ICU monitor staleness watchdog and raise critical alarms for silent monitors."""
    alarms = await service.check_stale_monitors(db, now=now)
    return [IcuAlarmRead.model_validate(a) for a in alarms]


@router.post("/icu/emergency-codes", response_model=IcuAlarmRead, status_code=status.HTTP_201_CREATED)
async def trigger_code(
    payload: EmergencyCodeBroadcast,
    request: Request,
    current_user: CurrentUser = Depends(require_any_permission("icu:write", "clinical:write")),
    db: AsyncSession = Depends(get_db),
) -> IcuAlarmRead:
    """Broadcast a hospital emergency code (e.g. CODE BLUE) over /ws/alarms and notifications."""
    alarm = await service.broadcast_emergency_code(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return IcuAlarmRead.model_validate(alarm)


@router.post("/nursing/reports", response_model=NursingReportRead, status_code=status.HTTP_201_CREATED)
async def create_nursing_report(
    payload: NursingReportCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("icu:write")),
    db: AsyncSession = Depends(get_db),
) -> NursingReportRead:
    """Save ICU nursing assessment report and medication administration entries."""
    rep = await service.create_nursing_report(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return NursingReportRead.model_validate(rep)


@router.get("/nursing/reports", response_model=list[NursingReportRead])
async def list_nursing_reports(
    bed_id: uuid.UUID | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_any_permission("icu:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> list[NursingReportRead]:
    """List ICU nursing care reports."""
    rows = await service.list_nursing_reports(db, bed_id=bed_id)
    return [NursingReportRead.model_validate(r) for r in rows]


@router.post("/handover", response_model=HandoverRead, status_code=status.HTTP_201_CREATED)
async def create_handover(
    payload: HandoverCreate,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("icu:write")),
    db: AsyncSession = Depends(get_db),
) -> HandoverRead:
    """Create SBAR shift handover note."""
    ho = await service.create_handover(
        db, payload=payload, actor=current_user, ip_address=get_client_ip(request)
    )
    return HandoverRead.model_validate(ho)


@router.get("/handover", response_model=list[HandoverRead])
async def list_handovers(
    bed_id: uuid.UUID | None = Query(default=None),
    _current_user: CurrentUser = Depends(require_any_permission("icu:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> list[HandoverRead]:
    """List ICU shift handovers."""
    rows = await service.list_handovers(db, bed_id=bed_id)
    return [HandoverRead.model_validate(h) for h in rows]


@router.post("/handover/{handover_id}/ack", response_model=HandoverRead)
async def ack_handover(
    handover_id: uuid.UUID,
    request: Request,
    current_user: CurrentUser = Depends(require_permission("icu:write")),
    db: AsyncSession = Depends(get_db),
) -> HandoverRead:
    """Acknowledge receipt of ICU shift handover."""
    ho = await service.acknowledge_handover(
        db, handover_id=handover_id, actor=current_user, ip_address=get_client_ip(request)
    )
    return HandoverRead.model_validate(ho)


@router.get("/icu/rounds")
async def get_rounds(
    _current_user: CurrentUser = Depends(require_any_permission("icu:read", "clinical:read")),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    """Return ICU/HDU inpatient round list with latest NEWS2, vitals, and active alarms."""
    return await service.get_icu_round_list(db)
