"""Phase 3 tests: bed double-booking protection and late-payment handling after slot expiry."""

import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import utc_now
from app.modules.appointments.models import Appointment
from app.modules.appointments.service import confirm_appointment_payment, expire_held_appointments
from app.modules.beds.models import Admission
from app.modules.scheduling.models import AppointmentSlot


async def _waiting_admission(
    client: AsyncClient, front_desk: dict, doctor: dict, doctor_id: str, phone: str, name: str
) -> dict:
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": phone, "full_name": name, "gender": "male", "age": 50},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doctor_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    res = await client.post(
        "/api/v1/admissions",
        headers=doctor,
        json={"visit_id": visit["id"], "requested_bed_type": "general", "diagnosis": "Observation"},
    )
    assert res.status_code in (200, 201), res.text
    return res.json()


@pytest.mark.asyncio
async def test_same_bed_cannot_be_reserved_twice(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """Second reservation of an occupied bed fails, and the database blocks two active admissions per bed."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    beds = (await client.get("/api/v1/beds", headers=bed_mgr)).json()
    bed = next(b for b in beds if b["bed_type"] == "general" and b["status"] == "available")

    adm1 = await _waiting_admission(client, front_desk, doctor, doc_id, "+919866000001", "Bed Patient One")
    adm2 = await _waiting_admission(client, front_desk, doctor, doc_id, "+919866000002", "Bed Patient Two")

    first = await client.post(
        f"/api/v1/beds/{bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm1["id"]}
    )
    assert first.status_code == 200, first.text

    # Same bed, different patient: rejected.
    second = await client.post(
        f"/api/v1/beds/{bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm2["id"]}
    )
    assert second.status_code == 409

    # Same patient cannot hold a second bed at once.
    other_bed = next(
        b for b in beds if b["bed_type"] == "general" and b["status"] == "available" and b["id"] != bed["id"]
    )
    again = await client.post(
        f"/api/v1/beds/{other_bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm1["id"]}
    )
    assert again.status_code == 409

    # Database-level guard: forcing a second active admission onto the bed violates the unique index.
    row = (await db_session.execute(select(Admission).where(Admission.id == uuid.UUID(adm2["id"])))).scalar_one()
    row.bed_id = uuid.UUID(bed["id"])
    row.status = "reserved"
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


async def _book_held_slot(client: AsyncClient, front_desk: dict, doctor_id: str, phone: str, slot_index: int):
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": phone, "full_name": f"Late Pay {slot_index}", "gender": "female"},
        )
    ).json()
    day = date.today() + timedelta(days=2)
    slots = (
        await client.get(f"/api/v1/doctors/{doctor_id}/slots?date={day.isoformat()}", headers=front_desk)
    ).json()
    res = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": patient["id"], "doctor_id": doctor_id, "slot_id": slots[slot_index]["id"]},
    )
    assert res.status_code == 201, res.text
    return res.json(), slots[slot_index]["id"]


async def _expire_hold(db_session: AsyncSession, appointment_id: str) -> None:
    appt = (await db_session.execute(select(Appointment).where(Appointment.id == uuid.UUID(appointment_id)))).scalar_one()
    past = utc_now() - timedelta(minutes=1)
    appt.hold_expires_at = past
    slot = (
        await db_session.execute(select(AppointmentSlot).where(AppointmentSlot.id == appt.slot_id))
    ).scalar_one()
    slot.held_until = past
    await db_session.commit()
    released = await expire_held_appointments(db_session)
    await db_session.commit()
    assert released >= 1


@pytest.mark.asyncio
async def test_late_payment_rebooks_when_slot_still_free(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """Payment after the hold expired re-confirms the booking if nobody else took the slot."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    booked, slot_id = await _book_held_slot(client, front_desk, doc_id, "+919866000011", 0)
    await _expire_hold(db_session, booked["appointment"]["id"])

    result = await confirm_appointment_payment(db_session, visit_id=uuid.UUID(booked["visit"]["id"]))
    await db_session.commit()

    assert result.status == "rebooked"
    slot = (await db_session.execute(select(AppointmentSlot).where(AppointmentSlot.id == uuid.UUID(slot_id)))).scalar_one()
    assert slot.state == "booked"


@pytest.mark.asyncio
async def test_late_payment_flags_refund_when_slot_was_taken(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """Payment after expiry flags a refund, not a double booking, if another patient took the slot."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    first, slot_id = await _book_held_slot(client, front_desk, doc_id, "+919866000021", 1)
    await _expire_hold(db_session, first["appointment"]["id"])

    # Another patient grabs the freed slot.
    other = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000022", "full_name": "Slot Taker", "gender": "male"},
        )
    ).json()
    taken = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": other["id"], "doctor_id": doc_id, "slot_id": slot_id},
    )
    assert taken.status_code == 201, taken.text

    result = await confirm_appointment_payment(db_session, visit_id=uuid.UUID(first["visit"]["id"]))
    await db_session.commit()

    assert result.status == "refund_required"
    # The slot still belongs to the second patient only.
    slot = (await db_session.execute(select(AppointmentSlot).where(AppointmentSlot.id == uuid.UUID(slot_id)))).scalar_one()
    assert str(slot.held_by_visit_id) == taken.json()["visit"]["id"]


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_postgres_two_sessions_race_for_one_bed(client: AsyncClient, auth_headers_for) -> None:
    """Two simultaneous requests for the same bed: exactly one wins (needs PostgreSQL row locks)."""
    import asyncio

    from app.core.config import settings
    from app.core.db import get_active_session_factory, get_db
    from app.main import app

    if not (settings.TEST_DATABASE_URL or "").startswith("postgresql"):
        pytest.skip("Postgres-only concurrency test skipped on SQLite")

    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    beds = (await client.get("/api/v1/beds", headers=bed_mgr)).json()
    bed = next(b for b in beds if b["bed_type"] == "general" and b["status"] == "available")
    adm1 = await _waiting_admission(client, front_desk, doctor, doc_id, "+919866000031", "Race One")
    adm2 = await _waiting_admission(client, front_desk, doctor, doc_id, "+919866000032", "Race Two")

    # Each request gets its own database session so the two really run in parallel.
    factory = get_active_session_factory()

    async def _fresh_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _fresh_session

    results = await asyncio.gather(
        client.post(f"/api/v1/beds/{bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm1["id"]}),
        client.post(f"/api/v1/beds/{bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm2["id"]}),
    )
    assert sorted(r.status_code for r in results) == [200, 409]


@pytest.mark.asyncio
async def test_same_slot_cannot_be_booked_twice_and_db_unique(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """Two bookings cannot hold/book the same appointment slot, enforced at both API and DB index."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    day = date.today() + timedelta(days=3)
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={day.isoformat()}", headers=front_desk)
    ).json()
    slot_id = slots[0]["id"]

    p1 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000041", "full_name": "Slot Patient One", "gender": "female"},
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000042", "full_name": "Slot Patient Two", "gender": "male"},
        )
    ).json()

    r1 = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": p1["id"], "doctor_id": doc_id, "slot_id": slot_id},
    )
    assert r1.status_code == 201
    r2 = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": p2["id"], "doctor_id": doc_id, "slot_id": slot_id},
    )
    assert r2.status_code == 409

    # DB partial unique index guard
    from app.modules.appointments.models import Visit

    dup_visit = Visit(
        visit_code=f"VIS-DUP-{uuid.uuid4().hex[:6].upper()}",
        patient_id=uuid.UUID(p2["id"]),
        doctor_id=uuid.UUID(doc_id),
        visit_type="OPD",
        booking_mode="online",
        status="hold",
    )
    db_session.add(dup_visit)
    await db_session.flush()

    dup_appt = Appointment(
        visit_id=dup_visit.id,
        patient_id=uuid.UUID(p2["id"]),
        doctor_id=uuid.UUID(doc_id),
        slot_id=uuid.UUID(slot_id),
        scheduled_date=day,
        status="held",
    )
    db_session.add(dup_appt)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()


@pytest.mark.asyncio
async def test_duplicate_webhook_late_payment_refund_and_double_pay_blocked(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """Duplicate webhooks are idempotent, paid bills cannot be paid twice, and late payment flags refund."""
    import hashlib
    import hmac
    import json

    from app.core.config import settings
    from app.modules.billing.models import PaymentTransaction, RefundRequest

    def _sign(body: bytes) -> str:
        secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.MOCK_WEBHOOK_SECRET
        return hmac.new(secret.encode("utf-8"), body, hashlib.sha256).hexdigest()

    front_desk = await auth_headers_for("front_desk")
    billing = await auth_headers_for("billing")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    # 1. Duplicate webhook + double payment block
    b1, _ = await _book_held_slot(client, front_desk, doc_id, "+919866000051", 2)
    visit1 = b1["visit"]["id"]
    ord1 = (
        await client.post(
            "/api/v1/payments/create-order",
            headers=front_desk,
            json={"visit_id": visit1, "payment_mode": "upi"},
        )
    ).json()
    wh1 = json.dumps(
        {
            "event": "payment.captured",
            "gateway_order_id": ord1["gateway_order_id"],
            "gateway_payment_id": "pay_dup_001",
            "idempotency_key": "idem_dup_001",
        }
    ).encode()
    res_wh1 = await client.post(
        "/api/v1/payments/webhook",
        content=wh1,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": _sign(wh1)},
    )
    assert res_wh1.status_code == 200
    assert res_wh1.json()["status"] == "paid"

    res_wh2 = await client.post(
        "/api/v1/payments/webhook",
        content=wh1,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": _sign(wh1)},
    )
    assert res_wh2.status_code == 200
    assert res_wh2.json()["status"] == "idempotent_ok"

    # Bill is now paid -> creating another non-advance order or counter payment is blocked (409)
    dup_ord = await client.post(
        "/api/v1/payments/create-order",
        headers=front_desk,
        json={"visit_id": visit1, "payment_mode": "upi"},
    )
    assert dup_ord.status_code == 409

    dup_cash = await client.post(
        "/api/v1/payments/cash",
        headers=billing,
        json={"visit_id": visit1, "payment_mode": "cash", "amount": "500.00"},
    )
    assert dup_cash.status_code == 409

    # 2. Late payment webhook after expiry when slot was taken -> payment saved + flagged for refund
    b2, slot_id2 = await _book_held_slot(client, front_desk, doc_id, "+919866000052", 3)
    ord2 = (
        await client.post(
            "/api/v1/payments/create-order",
            headers=front_desk,
            json={"visit_id": b2["visit"]["id"], "payment_mode": "upi"},
        )
    ).json()
    await _expire_hold(db_session, b2["appointment"]["id"])

    taker = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000053", "full_name": "Late Taker", "gender": "male"},
        )
    ).json()
    assert (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": taker["id"], "doctor_id": doc_id, "slot_id": slot_id2},
        )
    ).status_code == 201

    wh2 = json.dumps(
        {
            "event": "payment.captured",
            "gateway_order_id": ord2["gateway_order_id"],
            "gateway_payment_id": "pay_late_002",
        }
    ).encode()
    res_late = await client.post(
        "/api/v1/payments/webhook",
        content=wh2,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": _sign(wh2)},
    )
    assert res_late.status_code == 200
    tx_row = (
        await db_session.execute(
            select(PaymentTransaction).where(PaymentTransaction.gateway_order_id == ord2["gateway_order_id"])
        )
    ).scalar_one()
    assert tx_row.late_payment_action == "refund_required"
    assert tx_row.refund_flagged_at is not None

    ref_row = (
        await db_session.execute(select(RefundRequest).where(RefundRequest.payment_id == tx_row.id))
    ).scalar_one()
    assert ref_row.status == "pending_refund"


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_postgres_two_sessions_race_for_one_slot(client: AsyncClient, auth_headers_for) -> None:
    """Two simultaneous bookings for the same slot: exactly one wins (needs PostgreSQL row locks)."""
    import asyncio

    from app.core.config import settings
    from app.core.db import get_active_session_factory, get_db
    from app.main import app

    if not (settings.TEST_DATABASE_URL or "").startswith("postgresql"):
        pytest.skip("Postgres-only concurrency test skipped on SQLite")

    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    day = date.today() + timedelta(days=4)
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={day.isoformat()}", headers=front_desk)
    ).json()
    slot_id = slots[0]["id"]

    p1 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000061", "full_name": "Slot Race One", "gender": "female"},
        )
    ).json()
    p2 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866000062", "full_name": "Slot Race Two", "gender": "male"},
        )
    ).json()

    factory = get_active_session_factory()

    async def _fresh_session():
        async with factory() as session:
            yield session

    app.dependency_overrides[get_db] = _fresh_session

    results = await asyncio.gather(
        client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p1["id"], "doctor_id": doc_id, "slot_id": slot_id},
        ),
        client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p2["id"], "doctor_id": doc_id, "slot_id": slot_id},
        ),
    )
    assert sorted(r.status_code for r in results) == [201, 409]