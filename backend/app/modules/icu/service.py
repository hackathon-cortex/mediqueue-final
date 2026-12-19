"""ICU monitoring, threshold alarms, timed escalations, NEWS2 scoring, nursing reports & handovers."""

import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.config import settings
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.modules.ai.ews import default_ews_scorer
from app.modules.beds.service import get_active_admission_by_bed, list_admissions, list_beds
from app.modules.icu.models import (
    IcuAlarm,
    IcuHandover,
    IcuNursingReport,
    IcuReading,
    IcuThresholdConfig,
)
from app.modules.icu.schemas import (
    AlarmAckRequest,
    EmergencyCodeBroadcast,
    HandoverCreate,
    IcuAlarmRead,
    IcuReadingCreate,
    IcuThresholdUpdate,
    NursingReportCreate,
)


def _as_utc(dt: datetime) -> datetime:
    return dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)


async def ensure_icu_thresholds(db: AsyncSession) -> IcuThresholdConfig:
    """Return or seed default admin-configurable ICU thresholds (REQUIRES CLINICAL SIGN-OFF)."""
    cfg = (
        await db.execute(
            select(IcuThresholdConfig).where(
                IcuThresholdConfig.name == "default_icu",
                IcuThresholdConfig.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if cfg is None:
        timing = {
            "escalation_seconds": settings.ICU_ESCALATION_SECONDS,
            "monitor_stale_seconds": settings.ICU_MONITOR_STALE_SECONDS,
            "escalation_repeat_seconds": settings.ICU_ESCALATION_REPEAT_SECONDS,
            "fallback_after_escalations": settings.ICU_FALLBACK_AFTER_ESCALATIONS,
        }
        try:
            from app.modules.admin import service as admin_service

            get_timing = getattr(admin_service, "get_icu_timing_config", None)
            if get_timing is not None:
                loaded = await get_timing(db)
                if isinstance(loaded, dict):
                    timing.update({k: int(v) for k, v in loaded.items() if v is not None})
        except Exception:
            pass
        cfg = IcuThresholdConfig(
            name="default_icu",
            escalation_seconds=timing["escalation_seconds"],
            monitor_stale_seconds=timing["monitor_stale_seconds"],
            escalation_repeat_seconds=timing["escalation_repeat_seconds"],
            fallback_after_escalations=timing["fallback_after_escalations"],
            threshold_status="REQUIRES CLINICAL SIGN-OFF",
        )
        db.add(cfg)
        await db.flush()
    return cfg


async def update_icu_thresholds(
    db: AsyncSession, *, payload: IcuThresholdUpdate, actor: CurrentUser, ip_address: str
) -> IcuThresholdConfig:
    """Admin configures ICU vital alarm limits and escalation interval."""
    cfg = await ensure_icu_thresholds(db)
    before = serialize_model(cfg)
    cfg.hr_min = payload.hr_min
    cfg.hr_max = payload.hr_max
    cfg.spo2_min = payload.spo2_min
    cfg.bp_sys_min = payload.bp_sys_min
    cfg.bp_sys_max = payload.bp_sys_max
    cfg.rr_min = payload.rr_min
    cfg.rr_max = payload.rr_max
    cfg.temp_max = payload.temp_max
    cfg.escalation_seconds = payload.escalation_seconds
    cfg.monitor_stale_seconds = payload.monitor_stale_seconds
    cfg.escalation_repeat_seconds = payload.escalation_repeat_seconds
    cfg.fallback_after_escalations = payload.fallback_after_escalations
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="icu_thresholds",
        entity_id=cfg.id,
        before=before,
        after=serialize_model(cfg),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(cfg)
    return cfg


async def get_active_alarms_snapshot(db: AsyncSession) -> dict[str, Any]:
    """Return persisted active/escalated ICU alarms formatted for /ws/alarms initial snapshot."""
    active = (
        await db.execute(
            select(IcuAlarm)
            .where(
                IcuAlarm.status.in_(["active", "escalated_l1", "escalated_l2"]),
                IcuAlarm.is_deleted.is_(False),
            )
            .order_by(IcuAlarm.triggered_at.desc())
            .limit(50)
        )
    ).scalars().all()
    return {
        "event": "icu_alarm_stream",
        "data": {
            "alarms": [IcuAlarmRead.model_validate(a).model_dump(mode="json") for a in active],
            "timestamp": datetime.now(timezone.utc).isoformat(),
        },
    }


async def _publish_alarms_snapshot(db: AsyncSession, extra: dict[str, Any] | None = None) -> None:
    snapshot = await get_active_alarms_snapshot(db)
    payload = dict(snapshot["data"])
    if extra:
        payload.update(extra)
    await event_bus.publish("icu_alarm_stream", payload, ws_channel="ws:alarms")


async def record_icu_reading(
    db: AsyncSession, *, payload: IcuReadingCreate, actor: CurrentUser, ip_address: str
) -> dict[str, Any]:
    """Save ICU monitor/manual vitals, run NEWS2 score, and raise alarm if threshold crossed."""
    occ = await get_active_admission_by_bed(db, payload.bed_id)
    if occ is None:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Bed has no checked-in inpatient admission",
        )
    cfg = await ensure_icu_thresholds(db)
    now = _as_utc(payload.recorded_at) if payload.recorded_at else datetime.now(timezone.utc)

    ews = default_ews_scorer.score(
        resp_rate=payload.resp_rate,
        spo2=payload.spo2_pct,
        bp_sys=payload.bp_sys,
        pulse_bpm=payload.hr_bpm,
        temp_c=float(payload.temp_c),
        consciousness=payload.consciousness,
        on_supplemental_o2=payload.on_supplemental_o2,
    )

    reading = IcuReading(
        bed_id=payload.bed_id,
        bed_code=str(occ["bed_code"]),
        admission_id=uuid.UUID(str(occ["admission_id"])),
        patient_id=uuid.UUID(str(occ["patient_id"])),
        visit_id=uuid.UUID(str(occ["visit_id"])),
        monitor_id=occ.get("monitor_id"),
        source=payload.source,
        hr_bpm=payload.hr_bpm,
        bp_sys=payload.bp_sys,
        bp_dia=payload.bp_dia,
        spo2_pct=payload.spo2_pct,
        resp_rate=payload.resp_rate,
        temp_c=payload.temp_c,
        consciousness=payload.consciousness,
        on_supplemental_o2=payload.on_supplemental_o2,
        news2_score=ews.total_score,
        news2_risk=ews.risk_level,
        ews_model_version=ews.model_version,
        ews_breakdown=ews.breakdown,
        recorded_by=actor.id,
        recorded_at=now,
    )
    db.add(reading)
    await db.flush()

    breaches: list[str] = []
    if payload.hr_bpm < cfg.hr_min or payload.hr_bpm > cfg.hr_max:
        breaches.append(f"HR={payload.hr_bpm} (limit {cfg.hr_min}-{cfg.hr_max})")
    if payload.spo2_pct < cfg.spo2_min:
        breaches.append(f"SpO2={payload.spo2_pct}% (<{cfg.spo2_min}%)")
    if payload.bp_sys < cfg.bp_sys_min or payload.bp_sys > cfg.bp_sys_max:
        breaches.append(f"BP_SYS={payload.bp_sys} (limit {cfg.bp_sys_min}-{cfg.bp_sys_max})")
    if payload.resp_rate < cfg.rr_min or payload.resp_rate > cfg.rr_max:
        breaches.append(f"RR={payload.resp_rate} (limit {cfg.rr_min}-{cfg.rr_max})")
    if payload.temp_c > cfg.temp_max:
        breaches.append(f"Temp={payload.temp_c}C (>{cfg.temp_max}C)")
    if ews.risk_level == "high":
        breaches.append(f"NEWS2={ews.total_score} (HIGH)")

    alarm: IcuAlarm | None = None
    if breaches:
        alarm = IcuAlarm(
            bed_id=payload.bed_id,
            bed_code=str(occ["bed_code"]),
            patient_id=uuid.UUID(str(occ["patient_id"])),
            patient_code=str(occ["patient_code"]),
            visit_id=uuid.UUID(str(occ["visit_id"])),
            admission_id=uuid.UUID(str(occ["admission_id"])),
            reading_id=reading.id,
            severity="critical" if (payload.spo2_pct < cfg.spo2_min or ews.risk_level == "high") else "warning",
            trigger_reason="; ".join(breaches),
            escalation_level=0,
            status="active",
            escalation_seconds=cfg.escalation_seconds,
            triggered_at=now,
        )
        db.add(alarm)
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="icu_reading",
        entity_id=reading.id,
        after={"bed_code": reading.bed_code, "news2_score": reading.news2_score, "breaches": breaches},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(reading)
    if alarm is not None:
        await db.refresh(alarm)
        await _publish_alarms_snapshot(db)
        await event_bus.publish(
            "icu_alarm_escalation",
            {
                "bed_code": alarm.bed_code,
                "patient_code": alarm.patient_code,
                "level": "L0 Nurse Alert",
                "summary": f"{alarm.bed_code} ({alarm.patient_code}): {alarm.trigger_reason}",
                "alarm_id": str(alarm.id),
            },
        )
    return {"reading": reading, "alarm": alarm}


async def list_icu_alarms(db: AsyncSession, *, status_filter: str | None = None) -> list[IcuAlarm]:
    """List ICU alarms ordered with unacknowledged critical alarms first."""
    stmt = select(IcuAlarm).where(IcuAlarm.is_deleted.is_(False))
    if status_filter:
        stmt = stmt.where(IcuAlarm.status == status_filter)
    return list((await db.execute(stmt.order_by(IcuAlarm.triggered_at.desc()).limit(100))).scalars().all())


async def acknowledge_icu_alarm(
    db: AsyncSession,
    *,
    alarm_id: uuid.UUID,
    payload: AlarmAckRequest,
    actor: CurrentUser,
    ip_address: str,
    now: datetime | None = None,
) -> IcuAlarm:
    """Acknowledge an ICU alarm to stop further escalation."""
    alarm = (
        await db.execute(
            select(IcuAlarm).where(IcuAlarm.id == alarm_id, IcuAlarm.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if alarm is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="ICU alarm not found")

    ack_time = _as_utc(now) if now else datetime.now(timezone.utc)
    before = serialize_model(alarm)
    alarm.status = "acknowledged"
    alarm.acknowledged_by = actor.id
    alarm.acknowledged_at = ack_time
    alarm.acknowledgement_note = payload.note

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="icu_alarm_ack",
        entity_id=alarm.id,
        before=before,
        after=serialize_model(alarm),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(alarm)
    await _publish_alarms_snapshot(db)
    return alarm


async def check_stale_monitors(db: AsyncSession, *, now: datetime | None = None) -> list[IcuAlarm]:
    """Detect occupied ICU/monitored beds with stale vital telemetry and raise monitor_offline alarms."""
    ref_now = _as_utc(now) if now else datetime.now(timezone.utc)
    cfg = await ensure_icu_thresholds(db)
    stale_seconds = max(1, int(cfg.monitor_stale_seconds))

    occupied_beds = await list_beds(db, status_filter="occupied")
    admissions = await list_admissions(db, status_filter="admitted")
    adm_by_id = {a.id: a for a in admissions}

    created: list[IcuAlarm] = []
    for bed in occupied_beds:
        if bed.bed_type not in ("icu", "hdu") and not bed.monitor_id:
            continue
        adm = adm_by_id.get(bed.current_admission_id) if bed.current_admission_id else None
        if adm is None:
            continue

        latest_reading = (
            await db.execute(
                select(IcuReading)
                .where(
                    IcuReading.admission_id == adm.id,
                    IcuReading.is_deleted.is_(False),
                )
                .order_by(IcuReading.recorded_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        last_seen = (
            latest_reading.recorded_at
            if latest_reading is not None
            else (adm.checked_in_at or adm.created_at)
        )
        if last_seen is None:
            continue
        if (ref_now - _as_utc(last_seen)).total_seconds() <= stale_seconds:
            continue

        existing_offline = (
            await db.execute(
                select(IcuAlarm).where(
                    IcuAlarm.bed_id == bed.id,
                    IcuAlarm.admission_id == adm.id,
                    IcuAlarm.alarm_type == "monitor_offline",
                    IcuAlarm.status.in_(["active", "escalated_l1", "escalated_l2"]),
                    IcuAlarm.is_deleted.is_(False),
                )
            )
        ).scalar_one_or_none()
        if existing_offline is not None:
            continue

        monitor_label = bed.monitor_id or adm.monitor_id or bed.bed_code
        alarm = IcuAlarm(
            bed_id=bed.id,
            bed_code=bed.bed_code,
            patient_id=adm.patient_id,
            patient_code=adm.patient_code,
            visit_id=adm.visit_id,
            admission_id=adm.id,
            alarm_type="monitor_offline",
            severity="critical",
            trigger_reason=f"No data from monitor {monitor_label} for >{cfg.monitor_stale_seconds}s",
            escalation_level=0,
            status="active",
            escalation_seconds=cfg.escalation_seconds,
            triggered_at=ref_now,
        )
        db.add(alarm)
        created.append(alarm)

    if created:
        await db.commit()
        for alarm in created:
            await db.refresh(alarm)
        await _publish_alarms_snapshot(db, extra={"monitor_offline": True})
        for alarm in created:
            await event_bus.publish(
                "icu_alarm_escalation",
                {
                    "bed_code": alarm.bed_code,
                    "patient_code": alarm.patient_code,
                    "level": "L0 Monitor Offline",
                    "summary": alarm.trigger_reason,
                    "alarm_id": str(alarm.id),
                },
            )

    return created


async def run_icu_escalations(db: AsyncSession, *, now: datetime | None = None) -> dict[str, int]:
    """Advance unacknowledged ICU alarms: L0 -> L1 -> L2, repeat notifications, and fallback SMS/call."""
    ref_now = _as_utc(now) if now else datetime.now(timezone.utc)
    cfg = await ensure_icu_thresholds(db)
    repeat_interval = max(1, int(cfg.escalation_repeat_seconds))
    fallback_threshold = max(1, int(cfg.fallback_after_escalations))

    pending = (
        await db.execute(
            select(IcuAlarm).where(
                IcuAlarm.status.in_(["active", "escalated_l1", "escalated_l2"]),
                IcuAlarm.is_deleted.is_(False),
            )
        )
    ).scalars().all()

    escalated_l1 = 0
    escalated_l2 = 0
    changed = False
    events_to_emit: list[dict[str, Any]] = []
    fallback_events: list[dict[str, Any]] = []

    for alarm in pending:
        interval = max(alarm.escalation_seconds, 1)
        trig = _as_utc(alarm.triggered_at)
        if alarm.escalation_level == 0 and (ref_now - trig).total_seconds() >= interval:
            alarm.escalation_level = 1
            alarm.status = "escalated_l1"
            alarm.escalated_l1_at = ref_now
            alarm.last_escalated_at = ref_now
            escalated_l1 += 1
            changed = True
            events_to_emit.append(
                {
                    "bed_code": alarm.bed_code,
                    "patient_code": alarm.patient_code,
                    "level": "L1 On-Call Doctor Escalation",
                    "summary": f"ESCALATION L1: Unacknowledged alarm on {alarm.bed_code} ({alarm.patient_code})",
                    "alarm_id": str(alarm.id),
                }
            )
        elif alarm.escalation_level == 1:
            l1_time = _as_utc(alarm.escalated_l1_at) if alarm.escalated_l1_at else trig
            if (ref_now - l1_time).total_seconds() >= interval or (ref_now - trig).total_seconds() >= 2 * interval:
                alarm.escalation_level = 2
                alarm.status = "escalated_l2"
                alarm.emergency_code = alarm.emergency_code or "CODE BLUE"
                alarm.escalated_l2_at = ref_now
                alarm.last_escalated_at = ref_now
                escalated_l2 += 1
                changed = True
                events_to_emit.append(
                    {
                        "bed_code": alarm.bed_code,
                        "patient_code": alarm.patient_code,
                        "level": "L2 Senior Doctor + CODE BLUE",
                        "emergency_code": alarm.emergency_code,
                        "summary": f"{alarm.emergency_code} BROADCAST: {alarm.bed_code} ({alarm.patient_code}) unacknowledged!",
                        "alarm_id": str(alarm.id),
                    }
                )
        elif alarm.status == "escalated_l2":
            last_esc = _as_utc(alarm.last_escalated_at or alarm.escalated_l2_at or trig)
            if (ref_now - last_esc).total_seconds() >= repeat_interval:
                alarm.escalation_repeat_count += 1
                alarm.last_escalated_at = ref_now
                changed = True
                events_to_emit.append(
                    {
                        "bed_code": alarm.bed_code,
                        "patient_code": alarm.patient_code,
                        "level": f"L2 Repeat #{alarm.escalation_repeat_count}",
                        "emergency_code": alarm.emergency_code or "CODE BLUE",
                        "repeat_count": alarm.escalation_repeat_count,
                        "summary": (
                            f"REPEAT ESCALATION #{alarm.escalation_repeat_count}: "
                            f"{alarm.bed_code} ({alarm.patient_code}) still unacknowledged!"
                        ),
                        "alarm_id": str(alarm.id),
                    }
                )
                if alarm.escalation_repeat_count >= fallback_threshold and alarm.fallback_dispatched_at is None:
                    alarm.fallback_dispatched_at = ref_now
                    fallback_events.append(
                        {
                            "bed_code": alarm.bed_code,
                            "patient_code": alarm.patient_code,
                            "emergency_code": alarm.emergency_code or "CODE BLUE",
                            "repeat_count": alarm.escalation_repeat_count,
                            "fallback": True,
                            "summary": (
                                f"FALLBACK ALERT: {alarm.bed_code} ({alarm.patient_code}) "
                                f"unacknowledged after {alarm.escalation_repeat_count} repeat escalations — {alarm.trigger_reason}"
                            ),
                            "alarm_id": str(alarm.id),
                        }
                    )

    if changed:
        await db.commit()
        await _publish_alarms_snapshot(db, extra={"escalated": True})
        for ev in events_to_emit:
            await event_bus.publish("icu_alarm_escalation", ev)
        for fb in fallback_events:
            await event_bus.publish("icu_alarm_fallback", fb)

    return {"escalated_l1": escalated_l1, "escalated_l2": escalated_l2}


async def broadcast_emergency_code(
    db: AsyncSession, *, payload: EmergencyCodeBroadcast, actor: CurrentUser, ip_address: str
) -> IcuAlarm:
    """Manually broadcast an emergency hospital code for a bed/patient."""
    occ = await get_active_admission_by_bed(db, payload.bed_id)
    if occ is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Occupied bed not found")
    cfg = await ensure_icu_thresholds(db)
    now = datetime.now(timezone.utc)
    alarm = IcuAlarm(
        bed_id=payload.bed_id,
        bed_code=str(occ["bed_code"]),
        patient_id=uuid.UUID(str(occ["patient_id"])),
        patient_code=str(occ["patient_code"]),
        visit_id=uuid.UUID(str(occ["visit_id"])),
        admission_id=uuid.UUID(str(occ["admission_id"])),
        alarm_type="emergency_code",
        severity="code",
        trigger_reason=payload.notes,
        escalation_level=2,
        emergency_code=payload.code_name.upper(),
        status="escalated_l2",
        escalation_seconds=cfg.escalation_seconds,
        triggered_at=now,
        escalated_l2_at=now,
        last_escalated_at=now,
    )
    db.add(alarm)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="icu_emergency_code",
        entity_id=alarm.id,
        after=serialize_model(alarm),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(alarm)
    await _publish_alarms_snapshot(db, extra={"emergency_code": alarm.emergency_code})
    await event_bus.publish(
        "icu_alarm_escalation",
        {
            "bed_code": alarm.bed_code,
            "patient_code": alarm.patient_code,
            "level": alarm.emergency_code,
            "summary": f"{alarm.emergency_code}: {alarm.bed_code} — {payload.notes}",
            "alarm_id": str(alarm.id),
        },
    )
    return alarm


async def create_nursing_report(
    db: AsyncSession, *, payload: NursingReportCreate, actor: CurrentUser, ip_address: str
) -> IcuNursingReport:
    """Create structured ICU nursing report and medication log."""
    occ = await get_active_admission_by_bed(db, payload.bed_id)
    if occ is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Occupied bed not found")
    report = IcuNursingReport(
        bed_id=payload.bed_id,
        patient_id=uuid.UUID(str(occ["patient_id"])),
        visit_id=uuid.UUID(str(occ["visit_id"])),
        shift=payload.shift,
        assessment_notes=payload.assessment_notes,
        medication_log=payload.medication_log,
        logged_by=actor.id,
        logged_at=datetime.now(timezone.utc),
    )
    db.add(report)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="icu_nursing_report",
        entity_id=report.id,
        after=serialize_model(report),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(report)
    return report


async def list_nursing_reports(db: AsyncSession, *, bed_id: uuid.UUID | None = None) -> list[IcuNursingReport]:
    """List ICU nursing reports."""
    stmt = select(IcuNursingReport).where(IcuNursingReport.is_deleted.is_(False))
    if bed_id is not None:
        stmt = stmt.where(IcuNursingReport.bed_id == bed_id)
    return list((await db.execute(stmt.order_by(IcuNursingReport.logged_at.desc()).limit(50))).scalars().all())


async def create_handover(
    db: AsyncSession, *, payload: HandoverCreate, actor: CurrentUser, ip_address: str
) -> IcuHandover:
    """Create shift handover note for receiving ICU nurse to acknowledge."""
    occ = await get_active_admission_by_bed(db, payload.bed_id)
    if occ is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Occupied bed not found")
    ho = IcuHandover(
        bed_id=payload.bed_id,
        patient_id=uuid.UUID(str(occ["patient_id"])),
        visit_id=uuid.UUID(str(occ["visit_id"])),
        from_nurse_id=actor.id,
        to_nurse_id=payload.to_nurse_id,
        shift_from=payload.shift_from,
        shift_to=payload.shift_to,
        sbar_summary=payload.sbar_summary,
        pending_tasks=payload.pending_tasks,
        status="pending",
    )
    db.add(ho)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="icu_handover",
        entity_id=ho.id,
        after=serialize_model(ho),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(ho)
    return ho


async def acknowledge_handover(
    db: AsyncSession, *, handover_id: uuid.UUID, actor: CurrentUser, ip_address: str
) -> IcuHandover:
    """Receiving nurse acknowledges ICU shift handover."""
    ho = (
        await db.execute(
            select(IcuHandover).where(IcuHandover.id == handover_id, IcuHandover.is_deleted.is_(False))
        )
    ).scalar_one_or_none()
    if ho is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Handover not found")
    ho.status = "acknowledged"
    ho.acknowledged_by = actor.id
    ho.acknowledged_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="icu_handover_ack",
        entity_id=ho.id,
        after={"status": "acknowledged"},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(ho)
    return ho


async def list_handovers(db: AsyncSession, *, bed_id: uuid.UUID | None = None) -> list[IcuHandover]:
    """List ICU shift handovers."""
    stmt = select(IcuHandover).where(IcuHandover.is_deleted.is_(False))
    if bed_id is not None:
        stmt = stmt.where(IcuHandover.bed_id == bed_id)
    return list((await db.execute(stmt.order_by(IcuHandover.created_at.desc()).limit(50))).scalars().all())


async def get_icu_round_list(db: AsyncSession) -> list[dict[str, Any]]:
    """Build ICU/HDU inpatient round list with latest readings, NEWS2, and active alarms."""
    beds = await list_beds(db)
    icu_beds = [b for b in beds if b.bed_type in ("icu", "hdu") and b.status == "occupied"]
    adms = await list_admissions(db, status_filter="admitted")
    adm_by_id = {a.id: a for a in adms}

    rounds: list[dict[str, Any]] = []
    for b in icu_beds:
        adm = adm_by_id.get(b.current_admission_id) if b.current_admission_id else None
        latest_reading = (
            await db.execute(
                select(IcuReading)
                .where(IcuReading.bed_id == b.id, IcuReading.is_deleted.is_(False))
                .order_by(IcuReading.recorded_at.desc())
                .limit(1)
            )
        ).scalar_one_or_none()
        active_alarms = (
            await db.execute(
                select(IcuAlarm).where(
                    IcuAlarm.bed_id == b.id,
                    IcuAlarm.status.in_(["active", "escalated_l1", "escalated_l2"]),
                    IcuAlarm.is_deleted.is_(False),
                )
            )
        ).scalars().all()
        rounds.append(
            {
                "bed_id": str(b.id),
                "bed_code": b.bed_code,
                "ward_name": b.ward_name,
                "monitor_id": b.monitor_id,
                "admission_code": adm.admission_code if adm else None,
                "patient_code": adm.patient_code if adm else None,
                "diagnosis": adm.diagnosis if adm else None,
                "latest_news2": latest_reading.news2_score if latest_reading else None,
                "latest_risk": latest_reading.news2_risk if latest_reading else None,
                "latest_vitals": {
                    "hr": latest_reading.hr_bpm,
                    "bp": f"{latest_reading.bp_sys}/{latest_reading.bp_dia}",
                    "spo2": latest_reading.spo2_pct,
                }
                if latest_reading
                else None,
                "active_alarms_count": len(active_alarms),
            }
        )
    return rounds


async def relink_patient_records(
    db: AsyncSession,
    *,
    source_patient_id: uuid.UUID,
    target_patient_id: uuid.UUID,
    target_patient_code: str,
) -> dict[str, int]:
    """Relink ICU readings, alarms, nursing reports, and handovers during temporary patient merge."""
    readings = (
        await db.execute(select(IcuReading).where(IcuReading.patient_id == source_patient_id))
    ).scalars().all()
    for row in readings:
        row.patient_id = target_patient_id

    alarms = (
        await db.execute(select(IcuAlarm).where(IcuAlarm.patient_id == source_patient_id))
    ).scalars().all()
    for row in alarms:
        row.patient_id = target_patient_id
        row.patient_code = target_patient_code

    reports = (
        await db.execute(
            select(IcuNursingReport).where(IcuNursingReport.patient_id == source_patient_id)
        )
    ).scalars().all()
    for row in reports:
        row.patient_id = target_patient_id

    handovers = (
        await db.execute(select(IcuHandover).where(IcuHandover.patient_id == source_patient_id))
    ).scalars().all()
    for row in handovers:
        row.patient_id = target_patient_id

    await db.flush()
    return {
        "icu_readings": len(readings),
        "icu_alarms": len(alarms),
        "icu_nursing_reports": len(reports),
        "icu_handovers": len(handovers),
    }
