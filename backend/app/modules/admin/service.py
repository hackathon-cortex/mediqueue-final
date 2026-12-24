"""Admin command centre service: live overview, 10 analytics dashboards, admin-level RBAC, reports, settings, feedback."""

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
from app.modules.admin.models import HospitalSetting, PatientFeedback, ScheduledReport
from app.modules.admin.schemas import (
    BedStayBillingPolicyConfig,
    CancellationPolicyConfig,
    FeedbackCreate,
    FeedbackResolveRequest,
    IcuTimingConfig,
    OperationalLimitsRead,
    OperationalLimitsUpdate,
    QueueAgingConfig,
    ScheduledReportCreate,
    SettingUpsertRequest,
)
from app.modules.ai.forecaster import default_forecaster, serialize_forecast
from app.modules.appointments.service import get_opd_flow_summary
from app.modules.beds.service import get_bed_metrics, list_beds
from app.modules.billing.service import get_finance_analytics_summary
from app.modules.icu.service import get_icu_round_list, list_icu_alarms
from app.modules.lab.service import list_lab_orders
from app.modules.pharmacy.service import get_inventory_stock
from app.modules.radiology.service import list_radiology_orders
from app.modules.scheduling.service import get_doctor_schedule_status
from app.modules.staff.ops_service import get_attendance_report, list_leave_requests
from app.modules.staff.service import list_doctors_dto

ALL_DASHBOARDS = {
    "patient_flow",
    "doctors",
    "beds",
    "icu",
    "lab_radiology",
    "pharmacy",
    "finance",
    "staff",
    "patient_experience",
    "predictive",
}

ADMIN_LEVEL_ALLOWED_DASHBOARDS: dict[str, set[str]] = {
    "super_admin": ALL_DASHBOARDS,
    "medical_director": {
        "patient_flow",
        "doctors",
        "beds",
        "icu",
        "lab_radiology",
        "pharmacy",
        "patient_experience",
        "predictive",
    },
    "operations_manager": {
        "patient_flow",
        "doctors",
        "beds",
        "icu",
        "lab_radiology",
        "pharmacy",
        "staff",
        "patient_experience",
        "predictive",
    },
    "finance_head": {
        "finance",
        "pharmacy",
        "lab_radiology",
        "beds",
        "predictive",
    },
    "department_head": {
        "patient_flow",
        "doctors",
        "lab_radiology",
        "staff",
        "patient_experience",
    },
}


def _check_dashboard_visibility(dashboard: str, actor: CurrentUser) -> None:
    if dashboard not in ALL_DASHBOARDS:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Unknown analytics dashboard")
    level = actor.admin_level or "super_admin"
    allowed = ADMIN_LEVEL_ALLOWED_DASHBOARDS.get(level, ALL_DASHBOARDS)
    if dashboard not in allowed:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail=f"Admin level '{level}' cannot access '{dashboard}' dashboard",
        )


async def get_live_overview(db: AsyncSession, *, actor: CurrentUser) -> dict[str, Any]:
    """Build real-time Command Centre snapshot across OPD, beds, ICU, diagnostics, pharmacy, doctors."""
    opd = await get_opd_flow_summary(db)
    bed_metrics = await get_bed_metrics(db)
    alarms = await list_icu_alarms(db)
    active_alarms = [a for a in alarms if a.status in ("active", "escalated_l1", "escalated_l2")]
    unack_escalations = [a for a in alarms if a.status in ("escalated_l1", "escalated_l2")]

    labs = await list_lab_orders(db, actor=actor)
    rads = await list_radiology_orders(db, actor=actor)
    delayed_reports = sum(1 for o in labs if o.status in ("ordered", "sample_collected", "raw_entered")) + sum(
        1 for o in rads if o.status in ("ordered", "scheduled", "arrived", "scanned")
    )

    stock = await get_inventory_stock(db)
    low_stock_count = sum(1 for s in stock if s.low_stock)
    near_expiry_count = sum(1 for s in stock if len(s.near_expiry_batches) > 0)

    doctors = await list_doctors_dto(db)
    on_duty_count = 0
    for d in doctors:
        st = await get_doctor_schedule_status(db, doctor_id=d.id)
        if st["duty_status"] in ("on_duty", "on_call"):
            on_duty_count += 1

    overview = {
        "patients_today_by_state": opd["by_state"],
        "waiting_queue_count": opd["waiting_queue_count"],
        "longest_wait_minutes": opd["longest_wait_minutes"],
        "beds_total": bed_metrics.total_beds,
        "beds_available": bed_metrics.available_beds,
        "beds_occupied": bed_metrics.occupied_beds,
        "bed_occupancy_pct": bed_metrics.occupancy_rate_pct,
        "icu_active_alarms": len(active_alarms),
        "unacknowledged_escalations": len(unack_escalations),
        "delayed_reports": delayed_reports,
        "low_stock_count": low_stock_count,
        "near_expiry_count": near_expiry_count,
        "doctors_on_duty": on_duty_count,
        "timestamp": datetime.now(timezone.utc).isoformat(),
    }
    await event_bus.publish("admin_overview_updated", overview, ws_channel="ws:admin")
    return overview


async def get_analytics_dashboard(
    db: AsyncSession, *, dashboard: str, actor: CurrentUser
) -> dict[str, Any]:
    """Compute metrics and Recharts-ready time/category series for any of the 10 analytics dashboards."""
    _check_dashboard_visibility(dashboard, actor)

    if dashboard == "patient_flow":
        opd = await get_opd_flow_summary(db)
        series = [{"label": k, "value": v} for k, v in opd["by_state"].items()]
        return {"dashboard": dashboard, "kpis": opd, "series": series}

    if dashboard == "doctors":
        docs = await list_doctors_dto(db)
        series = []
        for d in docs:
            st = await get_doctor_schedule_status(db, doctor_id=d.id)
            series.append({"label": d.full_name, "department": d.department, "value": 1 if st["duty_status"] != "off_duty" else 0, "duty_status": st["duty_status"]})
        return {"dashboard": dashboard, "kpis": {"total_doctors": len(docs)}, "series": series}

    if dashboard == "beds":
        bm = await get_bed_metrics(db)
        beds = await list_beds(db)
        by_type: dict[str, int] = {}
        for b in beds:
            by_type[b.bed_type] = by_type.get(b.bed_type, 0) + (1 if b.status == "occupied" else 0)
        return {
            "dashboard": dashboard,
            "kpis": bm.model_dump(),
            "series": [{"label": k, "value": v} for k, v in by_type.items()],
        }

    if dashboard == "icu":
        rounds = await get_icu_round_list(db)
        alarms = await list_icu_alarms(db)
        return {
            "dashboard": dashboard,
            "kpis": {
                "occupied_icu_beds": len(rounds),
                "total_alarms": len(alarms),
                "escalated_l2": sum(1 for a in alarms if a.status == "escalated_l2"),
            },
            "series": [
                {"label": r["bed_code"], "value": r["latest_news2"] or 0, "alarms": r["active_alarms_count"]}
                for r in rounds
            ],
        }

    if dashboard == "lab_radiology":
        labs = await list_lab_orders(db, actor=actor)
        rads = await list_radiology_orders(db, actor=actor)
        return {
            "dashboard": dashboard,
            "kpis": {
                "lab_orders": len(labs),
                "lab_published": sum(1 for o in labs if o.status == "published"),
                "radiology_orders": len(rads),
                "radiology_published": sum(1 for o in rads if o.status == "published"),
            },
            "series": [
                {"label": "Lab Total", "value": len(labs)},
                {"label": "Lab Published", "value": sum(1 for o in labs if o.status == "published")},
                {"label": "Rad Total", "value": len(rads)},
                {"label": "Rad Published", "value": sum(1 for o in rads if o.status == "published")},
            ],
        }

    if dashboard == "pharmacy":
        stock = await get_inventory_stock(db)
        return {
            "dashboard": dashboard,
            "kpis": {
                "medicines_count": len(stock),
                "low_stock_items": sum(1 for s in stock if s.low_stock),
                "near_expiry_batches": sum(len(s.near_expiry_batches) for s in stock),
            },
            "series": [
                {"label": s.medicine.code, "value": s.total_available, "reorder_level": s.medicine.reorder_level}
                for s in stock[:20]
            ],
        }

    if dashboard == "finance":
        fin = await get_finance_analytics_summary(db)
        return {
            "dashboard": dashboard,
            "kpis": fin,
            "series": [{"label": k, "value": v} for k, v in fin["revenue_by_source"].items()],
        }

    if dashboard == "staff":
        att = await get_attendance_report(db)
        leaves = await list_leave_requests(db)
        return {
            "dashboard": dashboard,
            "kpis": {
                "attendance_events": att["total_events"],
                "pending_leaves": sum(1 for lv in leaves if lv.status == "pending"),
                "approved_leaves": sum(1 for lv in leaves if lv.status == "approved"),
            },
            "series": [
                {"label": r["staff_code"], "value": r["worked_minutes"], "overtime": r["overtime_minutes"]}
                for r in att["summary_by_staff"][:20]
            ],
        }

    if dashboard == "patient_experience":
        fb_rows = (
            await db.execute(select(PatientFeedback).where(PatientFeedback.is_deleted.is_(False)))
        ).scalars().all()
        avg_rating = round(sum(f.rating for f in fb_rows) / len(fb_rows), 2) if fb_rows else 5.0
        open_complaints = sum(1 for f in fb_rows if f.category == "complaint" and f.status != "resolved")
        return {
            "dashboard": dashboard,
            "kpis": {
                "total_feedback": len(fb_rows),
                "average_rating": avg_rating,
                "open_complaints": open_complaints,
            },
            "series": [
                {"label": f"{r} Stars", "value": sum(1 for f in fb_rows if f.rating == r)}
                for r in range(1, 6)
            ],
        }

    # predictive
    opd = await get_opd_flow_summary(db)
    bm = await get_bed_metrics(db)
    points = default_forecaster.forecast(
        baseline_opd=opd["total_visits"],
        baseline_occ_pct=bm.occupancy_rate_pct,
        days_ahead=7,
    )
    series = serialize_forecast(points)
    return {
        "dashboard": "predictive",
        "kpis": {
            "model_version": default_forecaster.model_version,
            "days_ahead": 7,
            "peak_predicted_opd": max((p.predicted_opd_visits for p in points), default=0),
        },
        "series": [
            {"label": item["date"], "value": item["opd_visits"], "bed_occ": item["bed_occupancy_pct"]}
            for item in series
        ],
    }


async def _upsert_setting_row(
    db: AsyncSession,
    *,
    key: str,
    category: str,
    value_json: dict[str, Any],
    threshold_status: str,
    actor: CurrentUser,
    ip_address: str,
) -> HospitalSetting:
    """Create or update a HospitalSetting row and write an audit log entry without committing."""
    normalized_key = key.strip().lower()
    row = (
        await db.execute(
            select(HospitalSetting).where(
                HospitalSetting.key == normalized_key, HospitalSetting.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    before = serialize_model(row) if row else None
    if row is None:
        row = HospitalSetting(
            key=normalized_key,
            category=category,
            value_json=value_json,
            threshold_status=threshold_status,
            updated_by=actor.id,
        )
        db.add(row)
        await db.flush()
    else:
        row.category = category
        row.value_json = value_json
        row.threshold_status = threshold_status
        row.updated_by = actor.id
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create" if before is None else "update",
        entity_type="hospital_setting",
        entity_id=row.id,
        before=before,
        after=serialize_model(row),
        ip_address=ip_address,
    )
    return row


async def upsert_setting(
    db: AsyncSession, *, payload: SettingUpsertRequest, actor: CurrentUser, ip_address: str
) -> HospitalSetting:
    """Create or update hospital configuration setting (thresholds marked REQUIRES CLINICAL SIGN-OFF)."""
    row = await _upsert_setting_row(
        db,
        key=payload.key,
        category=payload.category,
        value_json=payload.value_json,
        threshold_status=payload.threshold_status,
        actor=actor,
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(row)
    return row


async def list_settings(db: AsyncSession) -> list[HospitalSetting]:
    """List hospital configurable settings."""
    return list(
        (
            await db.execute(
                select(HospitalSetting)
                .where(HospitalSetting.is_deleted.is_(False))
                .order_by(HospitalSetting.key)
            )
        )
        .scalars()
        .all()
    )


async def get_setting_value(
    db: AsyncSession, key: str, default: dict[str, Any]
) -> dict[str, Any]:
    """Fetch active HospitalSetting value_json by normalized key, or return default."""
    normalized_key = key.strip().lower()
    row = (
        await db.execute(
            select(HospitalSetting).where(
                HospitalSetting.key == normalized_key,
                HospitalSetting.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if row is None:
        return default
    return row.value_json


async def get_registration_validity_months(db: AsyncSession) -> int:
    """Return configured patient registration validity period in months (minimum 1)."""
    val = await get_setting_value(db, "registration_validity_months", {"months": 6})
    months = val.get("months", 6)
    if months is None:
        months = 6
    return max(1, int(months))


async def get_slot_hold_minutes(db: AsyncSession) -> int:
    """Return configured appointment slot hold duration in minutes (minimum 1)."""
    val = await get_setting_value(
        db, "slot_hold_minutes", {"minutes": settings.SLOT_HOLD_MINUTES}
    )
    minutes = val.get("minutes", settings.SLOT_HOLD_MINUTES)
    if minutes is None:
        minutes = settings.SLOT_HOLD_MINUTES
    return max(1, int(minutes))


async def get_queue_aging_config(db: AsyncSession) -> dict[str, int]:
    """Return configured OPD queue aging and consultation timing parameters."""
    defaults = {
        "aging_step_minutes": 20,
        "max_boost": 2,
        "avg_consult_minutes": 12,
    }
    val = await get_setting_value(db, "queue_aging_config", defaults)
    return {
        "aging_step_minutes": max(
            1,
            int(
                val["aging_step_minutes"]
                if val.get("aging_step_minutes") is not None
                else defaults["aging_step_minutes"]
            ),
        ),
        "max_boost": max(
            0,
            int(val["max_boost"] if val.get("max_boost") is not None else defaults["max_boost"]),
        ),
        "avg_consult_minutes": max(
            1,
            int(
                val["avg_consult_minutes"]
                if val.get("avg_consult_minutes") is not None
                else defaults["avg_consult_minutes"]
            ),
        ),
    }


async def get_icu_timing_config(db: AsyncSession) -> dict[str, int]:
    """Return configured ICU alarm escalation and stale-monitor timing parameters."""
    defaults = {
        "escalation_seconds": settings.ICU_ESCALATION_SECONDS,
        "escalation_repeat_seconds": 120,
        "monitor_stale_seconds": 180,
        "fallback_after_escalations": 2,
    }
    val = await get_setting_value(db, "icu_timing_config", defaults)
    return {
        "escalation_seconds": max(
            1,
            int(
                val["escalation_seconds"]
                if val.get("escalation_seconds") is not None
                else defaults["escalation_seconds"]
            ),
        ),
        "escalation_repeat_seconds": max(
            1,
            int(
                val["escalation_repeat_seconds"]
                if val.get("escalation_repeat_seconds") is not None
                else defaults["escalation_repeat_seconds"]
            ),
        ),
        "monitor_stale_seconds": max(
            1,
            int(
                val["monitor_stale_seconds"]
                if val.get("monitor_stale_seconds") is not None
                else defaults["monitor_stale_seconds"]
            ),
        ),
        "fallback_after_escalations": max(
            1,
            int(
                val["fallback_after_escalations"]
                if val.get("fallback_after_escalations") is not None
                else defaults["fallback_after_escalations"]
            ),
        ),
    }


async def get_cancellation_policy_config(db: AsyncSession) -> dict[str, int]:
    """Return configured appointment cancellation policy (REQUIRES HOSPITAL DECISION)."""
    defaults = {
        "refund_cutoff_hours": 24,
        "refund_percent_before_cutoff": 100,
        "refund_percent_after_cutoff": 50,
    }
    val = await get_setting_value(db, "cancellation_policy", defaults)
    return {
        "refund_cutoff_hours": max(
            0,
            int(
                val["refund_cutoff_hours"]
                if val.get("refund_cutoff_hours") is not None
                else defaults["refund_cutoff_hours"]
            ),
        ),
        "refund_percent_before_cutoff": min(
            100,
            max(
                0,
                int(
                    val["refund_percent_before_cutoff"]
                    if val.get("refund_percent_before_cutoff") is not None
                    else defaults["refund_percent_before_cutoff"]
                ),
            ),
        ),
        "refund_percent_after_cutoff": min(
            100,
            max(
                0,
                int(
                    val["refund_percent_after_cutoff"]
                    if val.get("refund_percent_after_cutoff") is not None
                    else defaults["refund_percent_after_cutoff"]
                ),
            ),
        ),
    }


async def get_bed_stay_billing_policy(db: AsyncSession) -> dict[str, Any]:
    """Return configured IPD/ICU bed-stay day counting policy (REQUIRES HOSPITAL DECISION)."""
    defaults: dict[str, Any] = {
        "counting_mode": "24h_block",
        "grace_hours": 2,
    }
    val = await get_setting_value(db, "bed_stay_billing_policy", defaults)
    mode = str(val.get("counting_mode") or defaults["counting_mode"])
    if mode not in ("24h_block", "calendar_day"):
        mode = "24h_block"
    grace = val.get("grace_hours")
    grace_hours = max(0, min(12, int(grace if grace is not None else defaults["grace_hours"])))
    return {"counting_mode": mode, "grace_hours": grace_hours}


async def get_operational_limits(db: AsyncSession) -> OperationalLimitsRead:
    """Return consolidated hospital operational and clinical-timing configuration."""
    reg_months = await get_registration_validity_months(db)
    slot_hold = await get_slot_hold_minutes(db)
    queue_aging = await get_queue_aging_config(db)
    icu_timing = await get_icu_timing_config(db)
    cancel_policy = await get_cancellation_policy_config(db)
    bed_policy = await get_bed_stay_billing_policy(db)

    clinical_rows = (
        await db.execute(
            select(HospitalSetting).where(
                HospitalSetting.key.in_(
                    [
                        "queue_aging_config",
                        "icu_timing_config",
                        "cancellation_policy",
                        "bed_stay_billing_policy",
                    ]
                ),
                HospitalSetting.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    status_by_key = {row.key: row.threshold_status for row in clinical_rows}

    return OperationalLimitsRead(
        registration_validity_months=reg_months,
        slot_hold_minutes=slot_hold,
        queue_aging_config=QueueAgingConfig(**queue_aging),
        icu_timing_config=IcuTimingConfig(**icu_timing),
        cancellation_policy=CancellationPolicyConfig(**cancel_policy),
        bed_stay_billing_policy=BedStayBillingPolicyConfig(**bed_policy),
        queue_aging_threshold_status=status_by_key.get(
            "queue_aging_config", "REQUIRES CLINICAL SIGN-OFF"
        ),
        icu_timing_threshold_status=status_by_key.get(
            "icu_timing_config", "REQUIRES CLINICAL SIGN-OFF"
        ),
        cancellation_policy_status=status_by_key.get(
            "cancellation_policy", "REQUIRES HOSPITAL DECISION"
        ),
        bed_stay_billing_policy_status=status_by_key.get(
            "bed_stay_billing_policy", "REQUIRES HOSPITAL DECISION"
        ),
    )


async def update_operational_limits(
    db: AsyncSession,
    *,
    payload: OperationalLimitsUpdate,
    actor: CurrentUser,
    ip_address: str,
) -> OperationalLimitsRead:
    """Update operational and clinical-timing settings in HospitalSetting with audit entries."""
    if payload.threshold_status is not None and payload.threshold_status.strip():
        clinical_threshold_status = payload.threshold_status.strip()
    elif payload.clinical_signed_off:
        clinical_threshold_status = "CLINICALLY SIGNED OFF"
    else:
        clinical_threshold_status = "REQUIRES CLINICAL SIGN-OFF"

    updated = False
    if payload.registration_validity_months is not None:
        await _upsert_setting_row(
            db,
            key="registration_validity_months",
            category="operational",
            value_json={"months": payload.registration_validity_months},
            threshold_status="ACTIVE",
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if payload.slot_hold_minutes is not None:
        await _upsert_setting_row(
            db,
            key="slot_hold_minutes",
            category="operational",
            value_json={"minutes": payload.slot_hold_minutes},
            threshold_status="ACTIVE",
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if payload.queue_aging_config is not None:
        current_queue = await get_queue_aging_config(db)
        merged_queue = current_queue | payload.queue_aging_config.model_dump(exclude_unset=True)
        await _upsert_setting_row(
            db,
            key="queue_aging_config",
            category="clinical",
            value_json=merged_queue,
            threshold_status=clinical_threshold_status,
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if payload.icu_timing_config is not None:
        current_icu = await get_icu_timing_config(db)
        merged_icu = current_icu | payload.icu_timing_config.model_dump(exclude_unset=True)
        await _upsert_setting_row(
            db,
            key="icu_timing_config",
            category="clinical",
            value_json=merged_icu,
            threshold_status=clinical_threshold_status,
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if payload.cancellation_policy is not None:
        current_policy = await get_cancellation_policy_config(db)
        merged_policy = current_policy | payload.cancellation_policy.model_dump(exclude_unset=True)
        await _upsert_setting_row(
            db,
            key="cancellation_policy",
            category="operational",
            value_json=merged_policy,
            threshold_status=(
                payload.threshold_status.strip()
                if payload.threshold_status and payload.threshold_status.strip()
                else "REQUIRES HOSPITAL DECISION"
            ),
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if payload.bed_stay_billing_policy is not None:
        current_bed_policy = await get_bed_stay_billing_policy(db)
        merged_bed_policy = current_bed_policy | payload.bed_stay_billing_policy.model_dump(
            exclude_unset=True
        )
        await _upsert_setting_row(
            db,
            key="bed_stay_billing_policy",
            category="operational",
            value_json=merged_bed_policy,
            threshold_status=(
                payload.threshold_status.strip()
                if payload.threshold_status and payload.threshold_status.strip()
                else "REQUIRES HOSPITAL DECISION"
            ),
            actor=actor,
            ip_address=ip_address,
        )
        updated = True

    if updated:
        await db.commit()

    return await get_operational_limits(db)


async def create_scheduled_report(
    db: AsyncSession, *, payload: ScheduledReportCreate, actor: CurrentUser, ip_address: str
) -> ScheduledReport:
    """Schedule a recurring PDF or Excel dashboard report and trigger immediate delivery event."""
    _check_dashboard_visibility(payload.dashboard, actor)
    rep = ScheduledReport(
        report_name=payload.report_name,
        dashboard=payload.dashboard,
        frequency=payload.frequency,
        export_format=payload.export_format,
        recipients=payload.recipients,
        last_run_at=datetime.now(timezone.utc),
        created_by=actor.id,
    )
    db.add(rep)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="scheduled_report",
        entity_id=rep.id,
        after=serialize_model(rep),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(rep)
    await event_bus.publish(
        "scheduled_reports",
        {
            "report_name": rep.report_name,
            "dashboard": rep.dashboard,
            "frequency": rep.frequency,
            "format": rep.export_format,
            "summary": f"Scheduled {rep.frequency} {rep.export_format.upper()} report '{rep.report_name}' configured.",
        },
    )
    return rep


async def list_scheduled_reports(db: AsyncSession) -> list[ScheduledReport]:
    """List active scheduled report configurations."""
    return list(
        (
            await db.execute(
                select(ScheduledReport)
                .where(ScheduledReport.is_deleted.is_(False))
                .order_by(ScheduledReport.created_at.desc())
            )
        )
        .scalars()
        .all()
    )


async def submit_feedback(
    db: AsyncSession, *, payload: FeedbackCreate, actor: CurrentUser, ip_address: str
) -> PatientFeedback:
    """Record patient feedback or complaint."""
    target_patient = (
        (actor.patient_id or payload.patient_id or actor.id)
        if actor.role == "patient"
        else (payload.patient_id or actor.id)
    )
    if target_patient is None:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="patient_id required")
    fb = PatientFeedback(
        patient_id=target_patient,
        visit_id=payload.visit_id,
        category=payload.category,
        rating=payload.rating,
        department=payload.department,
        comment=payload.comment,
        status="open",
    )
    db.add(fb)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="create",
        entity_type="patient_feedback",
        entity_id=fb.id,
        after=serialize_model(fb),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(fb)
    return fb


async def list_feedback(db: AsyncSession, *, actor: CurrentUser) -> list[PatientFeedback]:
    """List feedback items (patients see only their own)."""
    stmt = select(PatientFeedback).where(PatientFeedback.is_deleted.is_(False))
    if actor.role == "patient":
        stmt = stmt.where(PatientFeedback.patient_id == (actor.patient_id or actor.id))
    return list((await db.execute(stmt.order_by(PatientFeedback.created_at.desc()).limit(100))).scalars().all())


async def resolve_feedback(
    db: AsyncSession,
    *,
    feedback_id: uuid.UUID,
    payload: FeedbackResolveRequest,
    actor: CurrentUser,
    ip_address: str,
) -> PatientFeedback:
    """Admin resolves a patient feedback or complaint."""
    fb = (
        await db.execute(
            select(PatientFeedback).where(
                PatientFeedback.id == feedback_id, PatientFeedback.is_deleted.is_(False)
            )
        )
    ).scalar_one_or_none()
    if fb is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Feedback record not found")
    fb.status = payload.status
    fb.resolution_notes = payload.resolution_notes
    fb.resolved_by = actor.id
    fb.resolved_at = datetime.now(timezone.utc)
    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="patient_feedback",
        entity_id=fb.id,
        after={"status": fb.status, "resolution_notes": fb.resolution_notes},
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(fb)
    return fb
