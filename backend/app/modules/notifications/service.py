"""Notifications service: Section 16 routing, templates (en/hi/gu), retries, and event listeners."""

import logging
import uuid
from datetime import datetime, timezone
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.audit import serialize_model, write_audit
from app.core.db import get_active_session_factory
from app.core.deps import CurrentUser
from app.core.events import event_bus
from app.modules.notifications.models import NotificationMessage, NotificationTemplate
from app.modules.notifications.providers import (
    get_email_provider,
    get_sms_provider,
    get_voice_call_provider,
    get_whatsapp_provider,
)
from app.modules.notifications.schemas import (
    EmailNotifyRequest,
    NotificationTemplateUpsert,
    WhatsAppNotifyRequest,
)
from app.modules.staff.service import list_staff

logger = logging.getLogger("hms.notifications")

# Exact recipient & channel mapping per Section 16 of HMS_Workflow_and_Architecture.pdf
SECTION_16_RULES: dict[str, dict[str, Any]] = {
    "booking_confirmed": {
        "recipients": ["patient"],
        "channels": ["whatsapp", "email", "in_app"],
        "title": "Booking Confirmed",
        "body": "Appointment confirmed for visit {visit_code}. Token: {token_display}.",
    },
    "queue_turn_approaching": {
        "recipients": ["patient"],
        "channels": ["whatsapp", "in_app"],
        "title": "Queue Turn Approaching",
        "body": "Your turn is approaching for token {token_display}.",
    },
    "report_published": {
        "recipients": ["patient", "doctor"],
        "channels": ["whatsapp", "email", "in_app"],
        "title": "Verified Report Published",
        "body": "Verified report {order_code} has been published.",
    },
    "follow_up_reminder": {
        "recipients": ["patient"],
        "channels": ["whatsapp", "email"],
        "title": "Follow-up Reminder",
        "body": "Follow-up scheduled on {follow_up_date}.",
    },
    "payment_receipt": {
        "recipients": ["patient"],
        "channels": ["whatsapp", "email"],
        "title": "Payment Receipt",
        "body": "Payment of INR {amount} received for {bill_code}.",
    },
    "patient_ready_after_vitals": {
        "recipients": ["doctor"],
        "channels": ["in_app"],
        "title": "Patient Ready After Vitals",
        "body": "Vitals recorded for visit {visit_id}; patient is ready.",
    },
    "critical_lab_or_radiology": {
        "recipients": ["doctor", "opd_nurse"],
        "channels": ["in_app", "whatsapp"],
        "title": "CRITICAL Clinical Alert",
        "body": "Critical finding on {entity}: {summary}",
    },
    "critical_vitals_alert": {
        "recipients": ["doctor", "opd_nurse"],
        "channels": ["in_app", "whatsapp"],
        "title": "CRITICAL Vitals Alert",
        "body": "Critical vitals detected on visit {visit_id}: {critical_flags}",
    },
    "icu_alarm_escalation": {
        "recipients": ["icu_nurse", "doctor"],
        "channels": ["in_app", "whatsapp"],
        "title": "ICU Alarm Escalation",
        "body": "ICU alarm for bed {bed_code}: {summary}",
    },
    "icu_alarm_fallback": {
        "recipients": ["icu_nurse", "doctor"],
        "channels": ["in_app", "whatsapp", "sms", "call"],
        "title": "ICU Alarm Fallback Alert",
        "body": "URGENT ICU FALLBACK ({bed_code}): {summary}",
    },
    "payment_refund_required": {
        "recipients": ["billing", "admin"],
        "channels": ["in_app", "email"],
        "title": "Payment Refund Required",
        "body": "Refund review required: {summary}",
    },
    "low_stock_near_expiry": {
        "recipients": ["pharmacist", "admin"],
        "channels": ["in_app", "email"],
        "title": "Pharmacy Stock Alert",
        "body": "Inventory alert: {summary}",
    },
    "discount_pending_approval": {
        "recipients": ["admin"],
        "channels": ["in_app", "whatsapp"],
        "title": "Discount Pending Approval",
        "body": "Discount request {discount_id} awaits admin approval.",
    },
    "cleaning_transport_task": {
        "recipients": ["housekeeping"],
        "channels": ["in_app"],
        "title": "Housekeeping / Transport Task",
        "body": "New task for bed {bed_code}: {task_type}",
    },
    "scheduled_reports": {
        "recipients": ["admin"],
        "channels": ["whatsapp", "email"],
        "title": "Scheduled Hospital Report",
        "body": "Scheduled report {report_name} is ready.",
    },
    "patient_checked_in": {
        "recipients": ["opd_nurse"],
        "channels": ["in_app"],
        "title": "Patient Checked In",
        "body": "Patient arrived for visit {visit_code}; ready for vitals.",
    },
    "emergency_bypass": {
        "recipients": ["doctor", "opd_nurse", "icu_nurse", "bed_manager"],
        "channels": ["in_app", "whatsapp"],
        "title": "EMERGENCY BYPASS",
        "body": "Emergency case {visit_code} routed directly to ER/ICU.",
    },
    "appointment_cancelled": {
        "recipients": ["patient"],
        "channels": ["in_app", "whatsapp", "email"],
        "title": "Appointment Cancelled",
        "body": "Visit {visit_code} cancelled. Refund: INR {refund_amount} ({refund_status}).",
    },
    "admission_reservation_released": {
        "recipients": ["bed_manager"],
        "channels": ["in_app"],
        "title": "Bed Reservation Released",
        "body": "Reservation released for cancelled visit {visit_code}. Beds: {released_beds}.",
    },
}

DEFAULT_TRANSLATIONS: dict[str, dict[str, str]] = {
    "hi": {
        "Booking Confirmed": "बुकिंग की पुष्टि हुई",
        "Patient Checked In": "रोगी चेक-इन हुआ",
        "Patient Ready After Vitals": "वाइटल्स के बाद रोगी तैयार है",
        "CRITICAL Vitals Alert": "गंभीर वाइटल्स अलर्ट",
        "Verified Report Published": "सत्यापित रिपोर्ट प्रकाशित हुई",
    },
    "gu": {
        "Booking Confirmed": "બુકિંગ કન્ફર્મ થયું",
        "Patient Checked In": "દર્દી ચેક-ઇન થયા",
        "Patient Ready After Vitals": "વાઇટલ્સ પછી દર્દી તૈયાર છે",
        "CRITICAL Vitals Alert": "ગંભીર વાઇટલ્સ એલર્ટ",
        "Verified Report Published": "ચકાસાયેલ રિપોર્ટ પ્રકાશિત થયો",
    },
}


class _SafeDict(dict):
    def __missing__(self, key: str) -> str:
        return ""


async def _render_message(
    db: AsyncSession,
    *,
    event_key: str,
    channel: str,
    language: str,
    context: dict[str, Any],
) -> tuple[str, str, str]:
    tpl = (
        await db.execute(
            select(NotificationTemplate).where(
                NotificationTemplate.event_key == event_key,
                NotificationTemplate.channel == channel,
                NotificationTemplate.language == language,
                NotificationTemplate.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if tpl is not None:
        title = tpl.subject or event_key
        body = tpl.body_template.format_map(_SafeDict(context))
        wa_tpl = tpl.provider_template_name or f"hms_{event_key}_{language}"
        return title, body, wa_tpl

    rule = SECTION_16_RULES.get(event_key, {})
    raw_title = str(rule.get("title", event_key.replace("_", " ").title()))
    title = DEFAULT_TRANSLATIONS.get(language, {}).get(raw_title, raw_title)
    body_tpl = str(rule.get("body", "{summary}"))
    body = body_tpl.format_map(_SafeDict(context))
    return title, body, f"hms_{event_key}_{language}"


async def send_whatsapp_direct(
    db: AsyncSession,
    *,
    payload: WhatsAppNotifyRequest,
    actor: CurrentUser | None,
    ip_address: str,
) -> NotificationMessage:
    """Send a WhatsApp template message via provider interface and persist delivery log."""
    title, body, wa_tpl = await _render_message(
        db,
        event_key=payload.event_key,
        channel="whatsapp",
        language=payload.language,
        context=payload.params,
    )
    if body == "" and payload.params:
        body = ", ".join(f"{k}={v}" for k, v in payload.params.items())

    res = await get_whatsapp_provider().send_template(
        phone=payload.phone,
        template_name=payload.template_name or wa_tpl,
        language=payload.language,
        body_text=body or payload.template_name,
        simulate_failure=payload.simulate_failure,
    )
    msg = NotificationMessage(
        recipient_contact=payload.phone,
        event_key=payload.event_key,
        channel="whatsapp",
        language=payload.language,
        title=title,
        body=body or payload.template_name,
        status="sent" if res.success else "failed",
        attempts=1,
        error_message=res.error_message,
        provider_message_id=res.provider_message_id,
        metadata_json={"template_name": payload.template_name, "params": payload.params},
    )
    db.add(msg)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id if actor else None,
        user_role=actor.role if actor else "system",
        action="create",
        entity_type="notification_whatsapp",
        entity_id=msg.id,
        after=serialize_model(msg),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(msg)
    return msg


async def send_email_direct(
    db: AsyncSession,
    *,
    payload: EmailNotifyRequest,
    actor: CurrentUser | None,
    ip_address: str,
) -> NotificationMessage:
    """Send an email via SMTP/mock provider interface and persist delivery log."""
    res = await get_email_provider().send_email(
        to_email=str(payload.to_email),
        subject=payload.subject,
        body_text=payload.body,
        simulate_failure=payload.simulate_failure,
    )
    msg = NotificationMessage(
        recipient_contact=str(payload.to_email),
        event_key=payload.event_key,
        channel="email",
        language=payload.language,
        title=payload.subject,
        body=payload.body,
        status="sent" if res.success else "failed",
        attempts=1,
        error_message=res.error_message,
        provider_message_id=res.provider_message_id,
    )
    db.add(msg)
    await db.flush()
    await write_audit(
        db,
        user_id=actor.id if actor else None,
        user_role=actor.role if actor else "system",
        action="create",
        entity_type="notification_email",
        entity_id=msg.id,
        after=serialize_model(msg),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(msg)
    return msg


async def dispatch_event_notifications(
    db: AsyncSession,
    *,
    event_key: str,
    payload: dict[str, Any],
    language: str = "en",
) -> list[NotificationMessage]:
    """Dispatch notifications per Section 16 recipient & channel matrix."""
    rule = SECTION_16_RULES.get(event_key)
    if rule is None:
        return []

    context: dict[str, Any] = dict(payload)
    if "summary" in context and "message" not in context:
        context["message"] = context["summary"]
    elif "message" in context and "summary" not in context:
        context["summary"] = context["message"]
    if event_key == "payment_refund_required" and not context.get("summary"):
        ref = context.get("appointment_id") or context.get("bill_id") or context.get("visit_id") or "N/A"
        amt = context.get("amount", "N/A")
        summary_text = f"Refund review required for {ref} (amount={amt})."
        context["summary"] = summary_text
        context["message"] = summary_text

    recipients: list[str] = list(rule["recipients"])
    channels: list[str] = list(rule["channels"])
    if (event_key == "icu_alarm_escalation" and context.get("fallback")) or event_key == "icu_alarm_fallback":
        for fallback_ch in ("sms", "call"):
            if fallback_ch not in channels:
                channels.append(fallback_ch)

    created: list[NotificationMessage] = []
    patient_uuid = (
        uuid.UUID(str(context["patient_id"])) if context.get("patient_id") else None
    )

    for role in recipients:
        if event_key in ("icu_alarm_escalation", "icu_alarm_fallback"):
            if context.get("phone"):
                role_phones = [str(context["phone"])]
            else:
                staff_rows = await list_staff(db, role=role, status_filter="active")
                role_phones = list(dict.fromkeys(s.phone for s in staff_rows if s.phone))
        else:
            role_phones = [str(context["phone"])] if context.get("phone") else []

        for channel in channels:
            title, body, wa_tpl = await _render_message(
                db,
                event_key=event_key,
                channel=channel,
                language=language,
                context=context,
            )

            if channel == "in_app":
                contacts: list[str | None] = [None]
            elif channel == "email":
                contacts = [str(context["email"])] if context.get("email") else [None]
            else:
                contacts = list(role_phones) if role_phones else [None]

            for contact in contacts:
                status_val = "sent"
                provider_id = None
                err = None

                if channel == "whatsapp" and contact:
                    res = await get_whatsapp_provider().send_template(
                        phone=contact,
                        template_name=wa_tpl,
                        language=language,
                        body_text=body,
                    )
                    status_val = "sent" if res.success else "failed"
                    provider_id = res.provider_message_id
                    err = res.error_message
                elif channel == "email" and contact:
                    res = await get_email_provider().send_email(
                        to_email=contact,
                        subject=title,
                        body_text=body,
                    )
                    status_val = "sent" if res.success else "failed"
                    provider_id = res.provider_message_id
                    err = res.error_message
                elif channel == "sms":
                    if contact:
                        res = await get_sms_provider().send_sms(
                            phone=contact,
                            body_text=body,
                        )
                        status_val = "sent" if res.success else "failed"
                        provider_id = res.provider_message_id
                        err = res.error_message
                    else:
                        status_val = "failed"
                        err = "No recipient phone available"
                elif channel == "call":
                    if contact:
                        res = await get_voice_call_provider().place_call(
                            phone=contact,
                            message_text=body,
                        )
                        status_val = "sent" if res.success else "failed"
                        provider_id = res.provider_message_id
                        err = res.error_message
                    else:
                        status_val = "failed"
                        err = "No recipient phone available"

                msg = NotificationMessage(
                    recipient_role=role,
                    recipient_patient_id=patient_uuid if role == "patient" else None,
                    recipient_contact=contact,
                    event_key=event_key,
                    channel=channel,
                    language=language,
                    title=title,
                    body=body,
                    status=status_val,
                    attempts=1,
                    error_message=err,
                    provider_message_id=provider_id,
                    metadata_json=context,
                )
                db.add(msg)
                created.append(msg)

    await db.commit()
    return created


async def retry_failed_notification(db: AsyncSession, notification_id: uuid.UUID) -> NotificationMessage | None:
    """Retry a failed WhatsApp, email, SMS, or voice call notification (called by Celery retry task)."""
    msg = await db.get(NotificationMessage, notification_id)
    if msg is None or msg.status == "sent":
        return msg

    if msg.channel == "whatsapp" and msg.recipient_contact:
        res = await get_whatsapp_provider().send_template(
            phone=msg.recipient_contact,
            template_name=f"hms_{msg.event_key}_{msg.language}",
            language=msg.language,
            body_text=msg.body,
        )
    elif msg.channel == "email" and msg.recipient_contact:
        res = await get_email_provider().send_email(
            to_email=msg.recipient_contact,
            subject=msg.title,
            body_text=msg.body,
        )
    elif msg.channel == "sms" and msg.recipient_contact:
        res = await get_sms_provider().send_sms(
            phone=msg.recipient_contact,
            body_text=msg.body,
        )
    elif msg.channel == "call" and msg.recipient_contact:
        res = await get_voice_call_provider().place_call(
            phone=msg.recipient_contact,
            message_text=msg.body,
        )
    else:
        return msg

    msg.attempts += 1
    msg.status = "sent" if res.success else "failed"
    msg.error_message = res.error_message
    msg.provider_message_id = res.provider_message_id
    await db.commit()
    await db.refresh(msg)
    return msg


async def list_notifications(
    db: AsyncSession,
    *,
    actor: CurrentUser,
    channel: str | None = None,
    unread_only: bool = False,
) -> list[NotificationMessage]:
    """Return notifications visible to the current user (patients see only own)."""
    stmt = select(NotificationMessage).where(NotificationMessage.is_deleted.is_(False))
    if actor.role == "patient":
        if actor.patient_id is None:
            return []
        stmt = stmt.where(NotificationMessage.recipient_patient_id == actor.patient_id)
    elif actor.role != "admin":
        stmt = stmt.where(
            or_(
                NotificationMessage.recipient_user_id == actor.id,
                NotificationMessage.recipient_role == actor.role,
            )
        )
    if channel:
        stmt = stmt.where(NotificationMessage.channel == channel)
    if unread_only:
        stmt = stmt.where(NotificationMessage.is_read.is_(False))
    stmt = stmt.order_by(NotificationMessage.created_at.desc()).limit(100)
    return list((await db.execute(stmt)).scalars().all())


async def mark_notification_read(
    db: AsyncSession,
    *,
    notification_id: uuid.UUID,
    actor: CurrentUser,
) -> NotificationMessage:
    """Mark an in-app notification as read."""
    msg = (
        await db.execute(
            select(NotificationMessage).where(
                NotificationMessage.id == notification_id,
                NotificationMessage.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if msg is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Notification not found")
    if actor.role == "patient" and (
        actor.patient_id is None or msg.recipient_patient_id != actor.patient_id
    ):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Access denied")
    msg.is_read = True
    msg.read_at = datetime.now(timezone.utc)
    await db.commit()
    await db.refresh(msg)
    return msg


async def upsert_template(
    db: AsyncSession,
    *,
    payload: NotificationTemplateUpsert,
    actor: CurrentUser,
    ip_address: str,
) -> NotificationTemplate:
    """Create or update a notification template."""
    existing = (
        await db.execute(
            select(NotificationTemplate).where(
                NotificationTemplate.event_key == payload.event_key,
                NotificationTemplate.channel == payload.channel,
                NotificationTemplate.language == payload.language,
                NotificationTemplate.is_deleted.is_(False),
            )
        )
    ).scalar_one_or_none()
    if existing is None:
        tpl = NotificationTemplate(
            event_key=payload.event_key,
            channel=payload.channel,
            language=payload.language,
            subject=payload.subject,
            body_template=payload.body_template,
            provider_template_name=payload.provider_template_name,
        )
        db.add(tpl)
        await db.flush()
    else:
        tpl = existing
        tpl.subject = payload.subject
        tpl.body_template = payload.body_template
        tpl.provider_template_name = payload.provider_template_name
        await db.flush()

    await write_audit(
        db,
        user_id=actor.id,
        user_role=actor.role,
        action="update",
        entity_type="notification_template",
        entity_id=tpl.id,
        after=serialize_model(tpl),
        ip_address=ip_address,
    )
    await db.commit()
    await db.refresh(tpl)
    return tpl


async def list_templates(db: AsyncSession) -> list[NotificationTemplate]:
    """List configured notification templates."""
    return list(
        (
            await db.execute(
                select(NotificationTemplate)
                .where(NotificationTemplate.is_deleted.is_(False))
                .order_by(NotificationTemplate.event_key, NotificationTemplate.language)
            )
        ).scalars().all()
    )


async def cancel_visit_reminders(
    db: AsyncSession,
    *,
    visit_id: uuid.UUID,
    actor: CurrentUser,
    ip_address: str,
) -> int:
    """Cancel queued reminder notifications specifically linked to visit_id (no commit)."""
    visit_str = str(visit_id)
    rows = (
        await db.execute(
            select(NotificationMessage).where(
                NotificationMessage.event_key.in_(["follow_up_reminder", "queue_turn_approaching"]),
                NotificationMessage.status.in_(["queued", "pending"]),
                NotificationMessage.is_deleted.is_(False),
            )
        )
    ).scalars().all()
    now = datetime.now(timezone.utc)
    count = 0
    for msg in rows:
        meta = msg.metadata_json or {}
        if str(meta.get("visit_id", "")) != visit_str:
            continue
        before = serialize_model(msg)
        msg.status = "cancelled"
        msg.is_deleted = True
        msg.deleted_at = now
        msg.deleted_by = actor.id
        await write_audit(
            db,
            user_id=actor.id,
            user_role=actor.role,
            action="delete",
            entity_type="notification_message",
            entity_id=msg.id,
            before=before,
            after=serialize_model(msg),
            ip_address=ip_address,
        )
        count += 1
    await db.flush()
    return count


async def _handle_domain_event(event_name: str, payload: dict[str, Any]) -> None:
    """EventBus listener routing domain events to Section 16 notifications."""
    if event_name not in SECTION_16_RULES:
        return
    try:
        factory = get_active_session_factory()
        async with factory() as session:
            await dispatch_event_notifications(
                session,
                event_key=event_name,
                payload=payload,
                language=str(payload.get("language", "en")),
            )
    except Exception:
        logger.exception("Failed handling notification event %s", event_name)


_handlers_registered = False


def register_notification_handlers() -> None:
    """Subscribe Section 16 event handlers on the global EventBus (idempotent)."""
    global _handlers_registered
    if _handlers_registered:
        return
    for event_key in SECTION_16_RULES:
        event_bus.subscribe(event_key, _handle_domain_event)
    _handlers_registered = True
