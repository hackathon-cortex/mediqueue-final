"""M9 Notifications tests: WhatsApp/email endpoints, templates, retries, Section 16 event routing."""

import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.notifications.service import retry_failed_notification


@pytest.mark.asyncio
async def test_notifications_endpoints_templates_retries_and_section16(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify /notify/whatsapp, /notify/email, /notifications, templates, retries, and Section 16."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    opd_nurse = await auth_headers_for("opd_nurse")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    # Permission-denied checks
    assert (
        await client.post(
            "/api/v1/notify/whatsapp",
            headers=patient_headers,
            json={"phone": "+919800000014", "template_name": "hms_booking", "language": "en"},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/notify/email",
            headers=front_desk,
            json={"to_email": "p@example.com", "subject": "Hi", "body": "Test"},
        )
    ).status_code == 403
    assert (
        await client.put(
            "/api/v1/notifications/templates",
            headers=doctor,
            json={
                "event_key": "booking_confirmed",
                "channel": "whatsapp",
                "language": "gu",
                "body_template": "Test",
            },
        )
    ).status_code == 403

    # Template upsert (Gujarati)
    tpl_res = await client.put(
        "/api/v1/notifications/templates",
        headers=admin,
        json={
            "event_key": "booking_confirmed",
            "channel": "whatsapp",
            "language": "gu",
            "subject": "બુકિંગ કન્ફર્મ",
            "body_template": "મુલાકાત {visit_code} કન્ફર્મ થઈ.",
            "provider_template_name": "hms_booking_gu",
        },
    )
    assert tpl_res.status_code == 200
    assert len((await client.get("/api/v1/notifications/templates", headers=admin)).json()) >= 1

    # Direct WhatsApp send (success + simulated failure -> retry success)
    wa_ok = await client.post(
        "/api/v1/notify/whatsapp",
        headers=admin,
        json={
            "phone": "+919800000014",
            "template_name": "hms_booking_gu",
            "language": "gu",
            "event_key": "booking_confirmed",
            "params": {"visit_code": "VIS-000001"},
        },
    )
    assert wa_ok.status_code == 201
    assert wa_ok.json()["status"] == "sent"
    assert "VIS-000001" in wa_ok.json()["body"]

    wa_fail = await client.post(
        "/api/v1/notify/whatsapp",
        headers=admin,
        json={
            "phone": "+919800000014",
            "template_name": "hms_booking_en",
            "language": "en",
            "simulate_failure": True,
        },
    )
    assert wa_fail.status_code == 201
    assert wa_fail.json()["status"] == "failed"

    retried = await retry_failed_notification(db_session, uuid.UUID(wa_fail.json()["id"]))
    assert retried is not None and retried.status == "sent" and retried.attempts == 2

    # Direct email send
    em_res = await client.post(
        "/api/v1/notify/email",
        headers=admin,
        json={
            "to_email": "patient@example.com",
            "subject": "Lab Report Ready",
            "body": "Your verified report is ready.",
        },
    )
    assert em_res.status_code == 201
    assert em_res.json()["status"] == "sent"

    # Trigger Section 16 events: check-in -> opd_nurse; critical vitals -> doctor + opd_nurse
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Notify Patient", "gender": "male"},
        )
    ).json()
    visit_id = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]["id"]

    await client.post(f"/api/v1/visits/{visit_id}/check-in", headers=front_desk)
    await client.post(
        f"/api/v1/visits/{visit_id}/vitals",
        headers=opd_nurse,
        json={"bp_systolic": 195, "bp_diastolic": 120, "pulse_bpm": 135, "temperature_c": "38.0", "spo2_pct": 88},
    )

    nurse_notifs = (await client.get("/api/v1/notifications", headers=opd_nurse)).json()
    assert any(n["event_key"] == "patient_checked_in" for n in nurse_notifs)
    assert any(n["event_key"] == "critical_vitals_alert" for n in nurse_notifs)

    doc_notifs = (await client.get("/api/v1/notifications", headers=doctor)).json()
    assert any(n["event_key"] == "patient_ready_after_vitals" for n in doc_notifs)
    assert any(n["event_key"] == "critical_vitals_alert" for n in doc_notifs)

    # Mark read
    first_id = doc_notifs[0]["id"]
    read_res = await client.patch(f"/api/v1/notifications/{first_id}/read", headers=doctor)
    assert read_res.status_code == 200
    assert read_res.json()["is_read"] is True

    # Patient isolation: patient cannot mark doctor's notification read
    assert (
        await client.patch(f"/api/v1/notifications/{first_id}/read", headers=patient_headers)
    ).status_code == 403
