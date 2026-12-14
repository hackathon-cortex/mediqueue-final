"""Section 9 review scheduling service: event-driven routing, review queue, and longitudinal trends."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.db import get_active_session_factory
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.modules.appointments.service import (
    get_visit_dto,
    promote_visit_in_queue,
    schedule_auto_follow_up,
)
from app.modules.clinical.models import ReportReview
from app.modules.clinical.schemas import ReportTrendResponse
from app.modules.lab.service import list_patient_lab_reports_summary
from app.modules.radiology.service import list_patient_radiology_reports_summary
from app.modules.scheduling.service import get_doctor_schedule_status, suggest_covering_doctors

logger = logging.getLogger("hms.review")
_REGISTERED = False


async def apply_section9_rules(db: AsyncSession, payload: dict[str, Any]) -> ReportReview | None:
    """Apply Section 9 post-publication review routing rules for a report_published event."""
    report_id_str = payload.get("report_id")
    visit_id_str = payload.get("visit_id")
    if not report_id_str or not visit_id_str:
        return None

    report_id = uuid.UUID(str(report_id_str))
    existing = (
        await db.execute(
            select(ReportReview).where(
                ReportReview.report_id == report_id,
                ReportReview.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is not None:
        return existing

    visit = await get_visit_dto(db, uuid.UUID(str(visit_id_str)))
    orig_doc_id = (
        uuid.UUID(str(payload["doctor_id"])) if payload.get("doctor_id") else visit.doctor_id
    )
    if orig_doc_id is None:
        return None

    is_critical = bool(payload.get("is_critical"))
    critical_flags = [str(f) for f in (payload.get("critical_flags") or [])]
    sched_info = await get_doctor_schedule_status(db, doctor_id=orig_doc_id)
    duty_status = str(sched_info["duty_status"])
    today = datetime.now(timezone.utc).date()

    assigned_doctor_id = orig_doc_id
    follow_up_visit_id: uuid.UUID | None = None
    follow_up_date = None
    routing_outcome = "queued_report_review"

    if visit.visit_type == "IPD" or visit.status == "admitted":
        routing_outcome = "admitted_round_list"
    elif visit.status in ("hold", "confirmed", "checked_in", "vitals_ready", "in_consultation"):
        # Patient still in OPD -> promote back into consultation queue ahead of fresh patients
        if duty_status == "off_duty" and is_critical:
            covering = await suggest_covering_doctors(db, doctor_id=orig_doc_id, target_date=today)
            if covering:
                assigned_doctor_id = covering[0].doctor_id
                routing_outcome = "routed_covering_on_call"
        await promote_visit_in_queue(
            db,
            visit_id=visit.id,
            urgency="critical" if is_critical else None,
            queue_type="report_review",
        )
    else:
        # Patient has left OPD -> follow-up scheduling & off-duty routing
        if duty_status == "off_duty":
            if is_critical:
                covering = await suggest_covering_doctors(db, doctor_id=orig_doc_id, target_date=today)
                if covering:
                    assigned_doctor_id = covering[0].doctor_id
                routing_outcome = "routed_covering_on_call"
                follow_up_date = today
            else:
                routing_outcome = "routed_next_on_duty"
                follow_up_date = sched_info["next_on_duty_date"]
        else:
            routing_outcome = "auto_follow_up"
            follow_up_date = sched_info["next_on_duty_date"]

        fu = await schedule_auto_follow_up(
            db,
            patient_id=visit.patient_id,
            doctor_id=assigned_doctor_id,
            follow_up_date=follow_up_date,
            urgency="critical" if is_critical else "routine",
            reason=f"Review {payload.get('order_code', '')}",
        )
        follow_up_visit_id = uuid.UUID(str(fu["visit_id"]))

    if is_critical and routing_outcome == "queued_report_review":
        routing_outcome = "critical_alert"

    review = ReportReview(
        patient_id=visit.patient_id,
        visit_id=visit.id,
        report_id=report_id,
        report_type=str(payload.get("report_type", "lab")),
        order_code=str(payload.get("order_code", "")),
        doctor_id=assigned_doctor_id,
        original_doctor_id=orig_doc_id,
        routing_outcome=routing_outcome,
        is_critical=is_critical,
        critical_flags=critical_flags,
        follow_up_visit_id=follow_up_visit_id,
        follow_up_date=follow_up_date,
        status="pending",
    )
    db.add(review)
    await db.flush()
    await write_audit(
        db,
        user_id=None,
        user_role="system",
        action="create",
        entity_type="report_review",
        entity_id=review.id,
        after=serialize_model(review),
        ip_address="event_bus",
    )
    await db.commit()
    await db.refresh(review)

    if follow_up_date is not None:
        await event_bus.publish(
            "follow_up_reminder",
            {
                "patient_id": str(visit.patient_id),
                "phone": payload.get("phone"),
                "visit_id": str(follow_up_visit_id) if follow_up_visit_id else str(visit.id),
                "follow_up_date": follow_up_date.isoformat(),
                "order_code": review.order_code,
            },
        )
    return review


async def _on_report_published(_event_name: str, payload: dict[str, Any]) -> None:
    session_factory = get_active_session_factory()
    async with session_factory() as db:
        try:
            await apply_section9_rules(db, payload)
        except Exception as exc:  # pragma: no cover - defensive event handler
            logger.exception("Failed to apply Section 9 review routing: %s", exc)


def register_review_handlers() -> None:
    """Attach Section 9 report_published listener once at startup."""
    global _REGISTERED
    if _REGISTERED:
        return
    event_bus.subscribe("report_published", _on_report_published)
    _REGISTERED = True


async def list_review_queue(
    db: AsyncSession,
    *,
    doctor_id: uuid.UUID | None = None,
    status_filter: str | None = None,
) -> list[ReportReview]:
    """List doctor review queue items ordered with critical reports first."""
    stmt = select(ReportReview).where(ReportReview.is_deleted.is_(False))
    if doctor_id is not None:
        stmt = stmt.where(ReportReview.doctor_id == doctor_id)
    if status_filter:
        stmt = stmt.where(ReportReview.status == status_filter)
    stmt = stmt.order_by(ReportReview.is_critical.desc(), ReportReview.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


async def mark_report_reviewed(
    db: AsyncSession,
    *,
    report_id: uuid.UUID,
    review_notes: str | None,
    actor: CurrentUser,
    ip_address: str,
) -> ReportReview:
    """Doctor marks a published report as reviewed."""
    if actor.role not in ("doctor", "admin"):
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Only doctors may mark reports as reviewed",
        )
    review = (
        await db.execute(
            select(ReportReview).where(
                ReportReview.report_id == report_id,
                ReportReview.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if review is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Report review item not found")

    before = serialize_model(review)
    review.status = "reviewed"
    review.review_notes = review_notes
    review.reviewed_by = actor.id
    review.reviewed_at = datetime.now(timezone.utc)

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="report_review",
        entity_id=review.id,
        before=before,
        after=serialize_model(review),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(review)
    return review


async def compare_patient_report_trends(
    db: AsyncSession, *, patient_id: uuid.UUID
) -> ReportTrendResponse:
    """Compute longitudinal parameter series and deltas across published lab & radiology reports."""
    labs = await list_patient_lab_reports_summary(db, patient_id)
    rads = await list_patient_radiology_reports_summary(db, patient_id)

    lab_series = sorted(labs, key=lambda item: str(item.get("created_at", "")))
    rad_series = sorted(rads, key=lambda item: str(item.get("created_at", "")))

    history_by_param: dict[str, list[dict[str, Any]]] = {}
    for ord_item in lab_series:
        res = ord_item.get("result") or {}
        final_vals = res.get("final_values") or {}
        ts = res.get("published_at") or ord_item.get("created_at")
        for key, val in final_vals.items():
            if isinstance(val, (int, float)):
                history_by_param.setdefault(key, []).append(
                    {"order_code": ord_item.get("order_code"), "value": float(val), "timestamp": ts}
                )

    numeric_deltas: dict[str, dict[str, Any]] = {}
    for param, pts in history_by_param.items():
        latest = pts[-1]["value"]
        prev = pts[-2]["value"] if len(pts) >= 2 else None
        delta = round(latest - prev, 2) if prev is not None else None
        numeric_deltas[param] = {
            "latest": latest,
            "previous": prev,
            "delta": delta,
            "points": pts,
        }

    return ReportTrendResponse(
        patient_id=patient_id,
        lab_series=lab_series,
        radiology_series=rad_series,
        numeric_deltas=numeric_deltas,
    )
