"""M5 Appointments & Queue tests: slot holds, timeout job, check-in, priority queue, emergency, /ws/queue."""

import uuid
from datetime import date, datetime, timedelta, timezone

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.events import LocalWebSocketHub
from app.main import app
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import expire_held_appointments
from app.modules.scheduling.models import AppointmentSlot
from tests.ws_helpers import asgi_ws_connect


@pytest.mark.asyncio
async def test_appointment_hold_cancel_check_in_and_priority_queue(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify booking, permission checks, priority queue sorting, check-in, and next-patient."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    housekeeping = await auth_headers_for("housekeeping")
    patient_headers = await auth_headers_for("patient")

    # Fetch doctor ID
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    # Register 3 patients (one linked to seeded patient user via verified claim)
    p_own = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Fresh Patient", "gender": "male"},
        )
    ).json()
    await claim_patient_for(patient_headers, p_own["patient_code"], "+919800000014")
    p_review = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855555551", "full_name": "Report Review Patient", "gender": "female"},
        )
    ).json()
    p_crit = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855555552", "full_name": "Critical Emergency Patient", "gender": "male"},
        )
    ).json()

    today = date.today()
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={today.isoformat()}", headers=front_desk)
    ).json()
    slot_0_id = slots[0]["id"]
    slot_1_id = slots[1]["id"]

    # Permission-denied checks for all M5 endpoints
    assert (
        await client.post(
            "/api/v1/appointments",
            headers=housekeeping,
            json={"patient_id": p_own["id"], "doctor_id": doc_id, "slot_id": slot_0_id},
        )
    ).status_code == 403
    assert (
        await client.post(
            "/api/v1/appointments",
            headers=patient_headers,
            json={"patient_id": p_review["id"], "doctor_id": doc_id, "slot_id": slot_0_id},
        )
    ).status_code == 403
    assert (await client.get(f"/api/v1/queue?doctor={doc_id}", headers=housekeeping)).status_code == 403
    assert (
        await client.post(f"/api/v1/doctors/{doc_id}/next-patient", headers=patient_headers)
    ).status_code == 403

    # 1. Patient books online slot -> 10-min hold
    book1 = await client.post(
        "/api/v1/appointments",
        headers=patient_headers,
        json={"patient_id": p_own["id"], "doctor_id": doc_id, "slot_id": slot_0_id},
    )
    assert book1.status_code == 201
    b1 = book1.json()
    assert b1["visit"]["visit_code"].startswith("VIS-")
    assert b1["appointment"]["status"] == "held"
    assert b1["appointment"]["hold_expires_at"] is not None

    # Double-booking same held slot returns 409
    dup = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": p_review["id"], "doctor_id": doc_id, "slot_id": slot_0_id},
    )
    assert dup.status_code == 409

    # Check-in permission denied for patient, allowed for front_desk
    v1_id = b1["visit"]["id"]
    assert (
        await client.post(f"/api/v1/visits/{v1_id}/check-in", headers=patient_headers)
    ).status_code == 403
    ci1 = await client.post(f"/api/v1/visits/{v1_id}/check-in", headers=front_desk)
    assert ci1.status_code == 200
    assert ci1.json()["visit"]["status"] == "checked_in"
    assert ci1.json()["token"]["queue_type"] == "fresh"

    # 2. Walk-in report-review return (arrives AFTER fresh patient)
    book2 = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={
            "patient_id": p_review["id"],
            "doctor_id": doc_id,
            "scheduled_date": today.isoformat(),
            "booking_mode": "walk_in",
            "queue_type": "report_review",
        },
    )
    assert book2.status_code == 201
    assert book2.json()["token"]["queue_type"] == "report_review"

    # 3. Emergency bypass (arrives LAST, must be FIRST in queue!)
    book3 = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={
            "patient_id": p_crit["id"],
            "doctor_id": doc_id,
            "scheduled_date": today.isoformat(),
            "booking_mode": "emergency",
            "urgency": "critical",
            "symptoms": ["chest pain"],
        },
    )
    assert book3.status_code == 201
    b3 = book3.json()
    assert b3["visit"]["visit_type"] == "EMERGENCY"
    assert b3["visit"]["status"] == "emergency_er"

    # Live queue order: critical -> report_review -> fresh
    q_res = await client.get(f"/api/v1/queue?doctor={doc_id}&date={today.isoformat()}", headers=doctor)
    assert q_res.status_code == 200
    items = q_res.json()["items"]
    assert len(items) == 3
    assert [i["patient_id"] for i in items] == [p_crit["id"], p_review["id"], p_own["id"]]

    # Call next patient twice: critical first, then report_review
    n1 = await client.post(
        f"/api/v1/doctors/{doc_id}/next-patient?date={today.isoformat()}",
        headers=doctor,
    )
    assert n1.status_code == 200
    assert n1.json()["patient_id"] == p_crit["id"]

    n2 = await client.post(
        f"/api/v1/doctors/{doc_id}/next-patient?date={today.isoformat()}",
        headers=doctor,
    )
    assert n2.status_code == 200
    assert n2.json()["patient_id"] == p_review["id"]

    # Cancel appointment test (book slot_1 then cancel -> slot returns to free)
    book_cancel = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": p_own["id"], "doctor_id": doc_id, "slot_id": slot_1_id},
    )
    assert book_cancel.status_code == 201
    appt_cancel_id = book_cancel.json()["appointment"]["id"]

    assert (
        await client.post(
            f"/api/v1/appointments/{appt_cancel_id}/cancel",
            headers=housekeeping,
            json={"reason": "No reason"},
        )
    ).status_code == 403

    cancel_res = await client.post(
        f"/api/v1/appointments/{appt_cancel_id}/cancel",
        headers=patient_headers,
        json={"reason": "Cannot make it"},
    )
    assert cancel_res.status_code == 200
    assert cancel_res.json()["status"] == "cancelled"

    slot1_after = await db_session.get(AppointmentSlot, uuid.UUID(slot_1_id))
    assert slot1_after is not None and slot1_after.state == "free"

    # Patient history now includes visit
    hist = await client.get(f"/api/v1/patients/{p_own['id']}/history", headers=patient_headers)
    assert hist.status_code == 200
    assert len(hist.json()["visits"]) >= 1

    # GET /visits happy-path + permission-denied
    assert (await client.get("/api/v1/visits", headers=housekeeping)).status_code == 403
    visits_res = await client.get(f"/api/v1/visits?visit_code={b1['visit']['visit_code']}", headers=front_desk)
    assert visits_res.status_code == 200
    assert len(visits_res.json()) == 1


@pytest.mark.asyncio
async def test_slot_hold_timeout_expiration_releases_slot(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify expired 10-minute slot holds are released by the timeout job."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866666666", "full_name": "Timeout Patient", "gender": "female"},
        )
    ).json()

    tomorrow = date.today() + timedelta(days=1)
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={tomorrow.isoformat()}", headers=front_desk)
    ).json()
    slot_id = slots[0]["id"]

    book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": patient["id"], "doctor_id": doc_id, "slot_id": slot_id},
    )
    assert book.status_code == 201
    appt_id = uuid.UUID(book.json()["appointment"]["id"])

    # Fast-forward hold expiration into the past
    past = datetime.now(timezone.utc) - timedelta(minutes=1)
    slot_row = await db_session.get(AppointmentSlot, uuid.UUID(slot_id))
    appt_row = (
        await db_session.execute(select(Appointment).where(Appointment.id == appt_id))
    ).scalar_one()
    assert slot_row is not None
    slot_row.held_until = past
    appt_row.hold_expires_at = past
    await db_session.commit()

    expired_count = await expire_held_appointments(db_session)
    assert expired_count >= 1

    await db_session.refresh(slot_row)
    await db_session.refresh(appt_row)
    assert slot_row.state == "free"
    assert appt_row.status == "expired"


@pytest.mark.asyncio
async def test_ws_queue_receives_broadcast(client: AsyncClient, auth_headers_for) -> None:
    """Verify /ws/queue accepts an authenticated connection and receives queue broadcasts."""
    token = (await auth_headers_for("doctor"))["Authorization"].split()[1]

    async with asgi_ws_connect(app, f"/ws/queue?token={token}") as ws:
        await LocalWebSocketHub.broadcast(
            "ws:queue",
            {"event": "queue_updated", "data": {"items": []}},
        )
        msg = await ws.receive_json()
        assert msg["event"] == "queue_updated"


@pytest.mark.asyncio
async def test_cancel_visit_soft_deletes_and_hides_from_list(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """POST /visits/{visit_id}/cancel soft-deletes visit/appointment, frees slot, and validates errors."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    p_own = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Cancel Test Patient", "gender": "male"},
        )
    ).json()
    await claim_patient_for(patient_headers, p_own["patient_code"], "+919800000014")

    today = date.today()
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={today.isoformat()}", headers=front_desk)
    ).json()
    slot_id = slots[0]["id"]

    book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": p_own["id"], "doctor_id": doc_id, "slot_id": slot_id},
    )
    assert book.status_code == 201
    visit_id = book.json()["visit"]["id"]
    appt_id = book.json()["appointment"]["id"]

    # GET /visits enriches VisitRead with appointment metadata
    visits_before = await client.get("/api/v1/visits", headers=patient_headers)
    assert visits_before.status_code == 200
    matched = [v for v in visits_before.json() if v["id"] == visit_id]
    assert len(matched) == 1
    assert matched[0]["appointment_id"] == appt_id
    assert matched[0]["scheduled_date"] == today.isoformat()
    assert matched[0]["hold_expires_at"] is not None

    # 1-char reason -> 422
    bad_reason = await client.post(
        f"/api/v1/visits/{visit_id}/cancel",
        headers=patient_headers,
        json={"reason": "x"},
    )
    assert bad_reason.status_code == 422

    # Unauthenticated -> 401
    unauth = await client.post(
        f"/api/v1/visits/{visit_id}/cancel",
        json={"reason": "Patient requested cancellation"},
    )
    assert unauth.status_code == 401

    # Valid cancel -> 200, soft-deleted, slot freed, hidden from GET /visits
    cancel_ok = await client.post(
        f"/api/v1/visits/{visit_id}/cancel",
        headers=patient_headers,
        json={"reason": "Patient requested cancellation"},
    )
    assert cancel_ok.status_code == 200
    assert cancel_ok.json()["status"] == "cancelled"

    appt_row = await db_session.get(Appointment, uuid.UUID(appt_id))
    assert appt_row is not None and appt_row.is_deleted is True
    slot_row = await db_session.get(AppointmentSlot, uuid.UUID(slot_id))
    assert slot_row is not None and slot_row.state == "free"

    visits_after = await client.get("/api/v1/visits", headers=patient_headers)
    assert visits_after.status_code == 200
    assert all(v["id"] != visit_id for v in visits_after.json())

    # Second cancel on already-cancelled/soft-deleted visit -> 409 Conflict (idempotent)
    cancel_again = await client.post(
        f"/api/v1/visits/{visit_id}/cancel",
        headers=patient_headers,
        json={"reason": "Duplicate cancel"},
    )
    assert cancel_again.status_code == 409