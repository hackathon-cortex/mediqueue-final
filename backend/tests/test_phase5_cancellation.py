"""Phase 5 cascading appointment/visit cancellation tests."""

import uuid
from datetime import date, datetime, timedelta, timezone
from decimal import Decimal
from unittest.mock import AsyncMock, patch

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.appointments.models import Appointment
from app.modules.billing.models import Bill, DiscountRequest, Invoice, PaymentTransaction
from app.modules.lab.models import LabOrder
from app.modules.scheduling.models import AppointmentSlot


async def _setup_patient_and_doctor(client: AsyncClient, front_desk: dict, doctor: dict, phone: str):
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": phone, "full_name": "Cancel Flow Patient", "gender": "male"},
        )
    ).json()
    return patient, doc_id


async def _book_visit(
    client: AsyncClient,
    front_desk: dict,
    patient_id: str,
    doctor_id: str,
    target_date: date,
    slot_idx: int = 0,
):
    slots = (
        await client.get(
            f"/api/v1/doctors/{doctor_id}/slots?date={target_date.isoformat()}",
            headers=front_desk,
        )
    ).json()
    slot_id = slots[slot_idx]["id"]
    book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": patient_id, "doctor_id": doctor_id, "slot_id": slot_id},
    )
    assert book.status_code == 201, book.text
    return book.json(), slot_id


@pytest.mark.asyncio
async def test_unpaid_cancel_voids_bill_and_isolates_other_visit(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Unpaid cancel voids only the cancelled visit's bill/discount and leaves a second visit untouched."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    patient, doc_id = await _setup_patient_and_doctor(client, front_desk, doctor, "+919800000014")
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")
    future_date = date.today() + timedelta(days=3)

    b1, slot_1 = await _book_visit(client, front_desk, patient["id"], doc_id, future_date, slot_idx=0)
    b2, slot_2 = await _book_visit(client, front_desk, patient["id"], doc_id, future_date, slot_idx=1)
    v1_id = b1["visit"]["id"]
    v2_id = b2["visit"]["id"]

    # Create bill + pending discount on BOTH visits
    for vid in (v1_id, v2_id):
        bill = Bill(
            bill_code=f"BILL-{uuid.uuid4().hex[:6].upper()}",
            visit_id=uuid.UUID(vid),
            patient_id=uuid.UUID(patient["id"]),
            status="open",
            subtotal=Decimal("500.00"),
            tax_total=Decimal("0.00"),
            discount_total=Decimal("0.00"),
            net_total=Decimal("500.00"),
            paid_total=Decimal("0.00"),
            refunded_total=Decimal("0.00"),
            balance_due=Decimal("500.00"),
        )
        db_session.add(bill)
        await db_session.flush()
        disc = DiscountRequest(
            bill_id=bill.id,
            visit_id=uuid.UUID(vid),
            patient_id=uuid.UUID(patient["id"]),
            requested_by=uuid.uuid4(),
            requested_role="front_desk",
            discount_type="amount",
            requested_value=Decimal("50.00"),
            reason="Test discount",
            status="pending",
        )
        db_session.add(disc)
    await db_session.commit()

    # Check preview before cancelling
    prev = await client.get(f"/api/v1/visits/{v1_id}/cancellation-preview", headers=patient_headers)
    assert prev.status_code == 200
    assert prev.json()["can_cancel"] is True
    assert Decimal(str(prev.json()["refund_amount"])) == Decimal("0.00")

    res = await client.post(
        f"/api/v1/visits/{v1_id}/cancel",
        headers=patient_headers,
        json={"reason": "Cannot attend visit 1"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    assert body["appointment_status"] == "cancelled"
    assert body["slot_released"] is True
    assert body["bill_status"] == "void"
    assert Decimal(str(body["refund_amount"])) == Decimal("0.00")
    assert body["discounts_cancelled"] == 1

    # Slot 1 freed, Slot 2 untouched
    s1 = await db_session.get(AppointmentSlot, uuid.UUID(slot_1))
    s2 = await db_session.get(AppointmentSlot, uuid.UUID(slot_2))
    assert s1 is not None and s1.state == "free"
    assert s2 is not None and s2.state != "free"

    # Visit 1 bill void & discount cancelled; Visit 2 bill open & discount STILL pending
    bill1 = (await db_session.execute(select(Bill).where(Bill.visit_id == uuid.UUID(v1_id)))).scalar_one()
    bill2 = (await db_session.execute(select(Bill).where(Bill.visit_id == uuid.UUID(v2_id)))).scalar_one()
    assert bill1.status == "void"
    assert bill2.status == "open"

    disc1 = (
        await db_session.execute(select(DiscountRequest).where(DiscountRequest.visit_id == uuid.UUID(v1_id)))
    ).scalar_one()
    disc2 = (
        await db_session.execute(select(DiscountRequest).where(DiscountRequest.visit_id == uuid.UUID(v2_id)))
    ).scalar_one()
    assert disc1.status == "cancelled"
    assert disc2.status == "pending"

    # Repeat cancel returns 409 and changes nothing
    dup = await client.post(
        f"/api/v1/visits/{v1_id}/cancel",
        headers=patient_headers,
        json={"reason": "Repeat cancel"},
    )
    assert dup.status_code == 409


@pytest.mark.asyncio
async def test_paid_online_before_and_after_cutoff_and_invoice_credit_note(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Paid online before cutoff gets 100% refund request; after cutoff uses policy %; invoice gets credit note."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    patient, doc_id = await _setup_patient_and_doctor(client, front_desk, doctor, "+919800000014")
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")

    # 1. Before cutoff (+5 days -> default 100%)
    far_date = date.today() + timedelta(days=5)
    b_far, _ = await _book_visit(client, front_desk, patient["id"], doc_id, far_date, slot_idx=0)
    v_far = uuid.UUID(b_far["visit"]["id"])
    bill_far = Bill(
        bill_code=f"BILL-{uuid.uuid4().hex[:6].upper()}",
        visit_id=v_far,
        patient_id=uuid.UUID(patient["id"]),
        status="paid",
        subtotal=Decimal("500.00"),
        net_total=Decimal("500.00"),
        paid_total=Decimal("500.00"),
        balance_due=Decimal("0.00"),
    )
    db_session.add(bill_far)
    await db_session.flush()
    pay_far = PaymentTransaction(
        bill_id=bill_far.id,
        visit_id=v_far,
        patient_id=uuid.UUID(patient["id"]),
        channel="online",
        payment_mode="upi",
        amount=Decimal("500.00"),
        status="paid",
        provider="mock",
    )
    inv_far = Invoice(
        invoice_number=f"INV-{uuid.uuid4().hex[:6].upper()}",
        bill_id=bill_far.id,
        visit_id=v_far,
        patient_id=uuid.UUID(patient["id"]),
        invoice_type="OPD",
        subtotal=Decimal("500.00"),
        tax_total=Decimal("0.00"),
        discount_total=Decimal("0.00"),
        net_total=Decimal("500.00"),
        issued_by=uuid.uuid4(),
        issued_at=datetime.now(timezone.utc),
        is_finalized=True,
    )
    db_session.add_all([pay_far, inv_far])
    await db_session.commit()

    res_far = await client.post(
        f"/api/v1/visits/{v_far}/cancel",
        headers=patient_headers,
        json={"reason": "Cancelling early"},
    )
    assert res_far.status_code == 200, res_far.text
    d_far = res_far.json()
    assert Decimal(str(d_far["refund_amount"])) == Decimal("500.00")
    assert d_far["refund_status"] == "pending"
    assert d_far["credit_note_number"] is not None

    # Original invoice untouched; credit note created
    await db_session.refresh(inv_far)
    assert inv_far.invoice_type == "OPD"
    assert inv_far.net_total == Decimal("500.00")
    cn = (
        await db_session.execute(
            select(Invoice).where(Invoice.parent_invoice_id == inv_far.id)
        )
    ).scalar_one()
    assert cn.invoice_type == "credit_note"

    # 2. After cutoff (today -> default 50%)
    b_near, _ = await _book_visit(client, front_desk, patient["id"], doc_id, date.today(), slot_idx=0)
    v_near = uuid.UUID(b_near["visit"]["id"])
    bill_near = Bill(
        bill_code=f"BILL-{uuid.uuid4().hex[:6].upper()}",
        visit_id=v_near,
        patient_id=uuid.UUID(patient["id"]),
        status="paid",
        subtotal=Decimal("500.00"),
        net_total=Decimal("500.00"),
        paid_total=Decimal("500.00"),
        balance_due=Decimal("0.00"),
    )
    db_session.add(bill_near)
    await db_session.flush()
    pay_near = PaymentTransaction(
        bill_id=bill_near.id,
        visit_id=v_near,
        patient_id=uuid.UUID(patient["id"]),
        channel="online",
        payment_mode="upi",
        amount=Decimal("500.00"),
        status="paid",
        provider="mock",
    )
    db_session.add(pay_near)
    await db_session.commit()

    res_near = await client.post(
        f"/api/v1/visits/{v_near}/cancel",
        headers=patient_headers,
        json={"reason": "Late cancellation"},
    )
    assert res_near.status_code == 200, res_near.text
    assert Decimal(str(res_near.json()["refund_amount"])) == Decimal("250.00")
    assert res_near.json()["refund_percent"] == 50


@pytest.mark.asyncio
async def test_lab_orders_cancel_unstarted_keep_collected(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Unstarted lab order is cancelled; collected-sample lab order stays and is reported."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    patient, doc_id = await _setup_patient_and_doctor(client, front_desk, doctor, "+919800000014")
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")
    b1, _ = await _book_visit(client, front_desk, patient["id"], doc_id, date.today() + timedelta(days=2), slot_idx=0)
    vid = uuid.UUID(b1["visit"]["id"])

    o_unstarted = LabOrder(
        order_code=f"LAB-{uuid.uuid4().hex[:6].upper()}",
        patient_id=uuid.UUID(patient["id"]),
        patient_code=patient["patient_code"],
        visit_id=vid,
        doctor_id=uuid.UUID(doc_id),
        status="ordered",
    )
    o_collected = LabOrder(
        order_code=f"LAB-{uuid.uuid4().hex[:6].upper()}",
        patient_id=uuid.UUID(patient["id"]),
        patient_code=patient["patient_code"],
        visit_id=vid,
        doctor_id=uuid.UUID(doc_id),
        status="sample_collected",
        sample_collected_at=datetime.now(timezone.utc),
    )
    db_session.add_all([o_unstarted, o_collected])
    await db_session.commit()

    res = await client.post(
        f"/api/v1/visits/{vid}/cancel",
        headers=patient_headers,
        json={"reason": "Cancel with labs"},
    )
    assert res.status_code == 200, res.text
    body = res.json()
    cancelled_codes = {o["code"] for o in body["orders_cancelled"]}
    kept_codes = {o["code"] for o in body["orders_not_cancelled"]}
    assert o_unstarted.order_code in cancelled_codes
    assert o_collected.order_code in kept_codes


@pytest.mark.asyncio
async def test_patient_cannot_cancel_other_patient_and_billing_error_rolls_back(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Patient gets 403 on another patient's visit; billing error rolls back entire transaction."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    other_patient, doc_id = await _setup_patient_and_doctor(client, front_desk, doctor, "+919877777771")
    b_other, _ = await _book_visit(
        client, front_desk, other_patient["id"], doc_id, date.today() + timedelta(days=4), slot_idx=0
    )
    v_other_id = b_other["visit"]["id"]

    # Patient cannot cancel another patient's visit
    forbidden = await client.post(
        f"/api/v1/visits/{v_other_id}/cancel",
        headers=patient_headers,
        json={"reason": "Trying to cancel someone else"},
    )
    assert forbidden.status_code == 403

    # If billing step raises an error, appointment stays active (atomic rollback)
    with patch(
        "app.modules.billing.service.cancel_visit_billing",
        new=AsyncMock(side_effect=RuntimeError("Simulated billing failure")),
    ):
        with pytest.raises(RuntimeError, match="Simulated billing failure"):
            await client.post(
                f"/api/v1/visits/{v_other_id}/cancel",
                headers=front_desk,
                json={"reason": "Should rollback"},
            )

    appt_after = await db_session.get(Appointment, uuid.UUID(b_other["appointment"]["id"]))
    assert appt_after is not None
    assert appt_after.status != "cancelled"
    assert appt_after.is_deleted is False
