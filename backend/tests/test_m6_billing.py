"""M6 Billing & Payments tests: tariffs, bills, discounts, invoices, webhooks, shifts, accounting."""

import hashlib
import hmac
import json
import uuid
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.modules.appointments.models import Appointment
from app.modules.scheduling.models import AppointmentSlot


def _sign_webhook(body_bytes: bytes) -> str:
    secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.MOCK_WEBHOOK_SECRET
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_online_payment_webhook_confirms_and_failure_releases_slot(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify signed idempotent webhook confirms booking on capture and releases slot on failure."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Pay Patient", "gender": "male"},
        )
    ).json()
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")

    day = date.today() + timedelta(days=3)
    slots = (
        await client.get(f"/api/v1/doctors/{doc_id}/slots?date={day.isoformat()}", headers=front_desk)
    ).json()
    slot_ok_id = slots[0]["id"]
    slot_fail_id = slots[1]["id"]

    # Book slot 0 (held)
    b1 = (
        await client.post(
            "/api/v1/appointments",
            headers=patient_headers,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "slot_id": slot_ok_id},
        )
    ).json()
    v1_id = b1["visit"]["id"]

    # Permission denied on create-order
    assert (
        await client.post(
            "/api/v1/payments/create-order",
            headers=housekeeping,
            json={"visit_id": v1_id},
        )
    ).status_code == 403

    order1 = await client.post(
        "/api/v1/payments/create-order",
        headers=patient_headers,
        json={"visit_id": v1_id, "payment_mode": "upi"},
    )
    assert order1.status_code == 201
    o1 = order1.json()

    # Invalid signature rejected
    bad_wh = json.dumps(
        {
            "event": "payment.captured",
            "gateway_order_id": o1["gateway_order_id"],
            "gateway_payment_id": "pay_mock_001",
        }
    ).encode()
    assert (
        await client.post(
            "/api/v1/payments/webhook",
            content=bad_wh,
            headers={"Content-Type": "application/json", "X-Webhook-Signature": "bad"},
        )
    ).status_code == 401

    # Valid signature confirms appointment and slot
    sig1 = _sign_webhook(bad_wh)
    wh1 = await client.post(
        "/api/v1/payments/webhook",
        content=bad_wh,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig1},
    )
    assert wh1.status_code == 200
    assert wh1.json()["status"] == "paid"

    # Idempotent replay
    wh1_dup = await client.post(
        "/api/v1/payments/webhook",
        content=bad_wh,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": sig1},
    )
    assert wh1_dup.status_code == 200
    assert wh1_dup.json()["status"] == "idempotent_ok"

    appt1 = (
        await db_session.execute(select(Appointment).where(Appointment.visit_id == uuid.UUID(v1_id)))
    ).scalar_one()
    assert appt1.status == "confirmed"
    assert appt1.payment_verified is True

    # Failed payment releases held slot 1
    b2 = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "slot_id": slot_fail_id},
        )
    ).json()
    v2_id = b2["visit"]["id"]
    o2 = (
        await client.post(
            "/api/v1/payments/create-order",
            headers=front_desk,
            json={"visit_id": v2_id},
        )
    ).json()
    fail_body = json.dumps(
        {
            "event": "payment.failed",
            "gateway_order_id": o2["gateway_order_id"],
            "gateway_payment_id": "pay_mock_fail_002",
        }
    ).encode()
    wh2 = await client.post(
        "/api/v1/payments/webhook",
        content=fail_body,
        headers={"Content-Type": "application/json", "X-Webhook-Signature": _sign_webhook(fail_body)},
    )
    assert wh2.status_code == 200
    assert wh2.json()["status"] == "failed"

    slot_fail_row = await db_session.get(AppointmentSlot, uuid.UUID(slot_fail_id))
    assert slot_fail_row is not None and slot_fail_row.state == "free"


@pytest.mark.asyncio
async def test_billing_tariffs_discounts_invoices_counter_refund_shift_and_sync(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify full billing lifecycle and RBAC enforcement on every endpoint."""
    admin = await auth_headers_for("admin")
    billing = await auth_headers_for("billing")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    housekeeping = await auth_headers_for("housekeeping")
    patient_headers = await auth_headers_for("patient")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919844444444", "full_name": "Bill Lifecycle Patient", "gender": "female"},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    visit_id = visit["id"]

    # Tariff master CRUD + permission denied
    assert (
        await client.post(
            "/api/v1/tariffs",
            headers=billing,
            json={"code": "TAR-1", "name": "ECG", "item_type": "procedure", "unit_price": "300.00"},
        )
    ).status_code == 403
    tar_res = await client.post(
        "/api/v1/tariffs",
        headers=admin,
        json={
            "code": "TAR-ECG",
            "name": "ECG 12 Lead",
            "item_type": "procedure",
            "unit_price": "400.00",
            "tax_percent": "5.00",
            "discount_allowed": True,
        },
    )
    assert tar_res.status_code == 201
    assert (await client.get("/api/v1/tariffs", headers=housekeeping)).status_code == 403
    assert (await client.get("/api/v1/tariffs", headers=billing)).status_code == 200

    # Open cashier shift + counter part-payment creates bill
    assert (await client.post("/api/v1/shifts/open", headers=housekeeping)).status_code == 403
    assert (await client.post("/api/v1/shifts/open", headers=billing)).status_code == 201

    assert (
        await client.post(
            "/api/v1/payments/cash",
            headers=housekeeping,
            json={"visit_id": visit_id, "amount": "200.00", "payment_mode": "cash"},
        )
    ).status_code == 403
    pay1 = await client.post(
        "/api/v1/payments/cash",
        headers=billing,
        json={"visit_id": visit_id, "amount": "200.00", "payment_mode": "cash", "is_advance": True},
    )
    assert pay1.status_code == 201
    bill_id = pay1.json()["bill_id"]

    # List & get bill + permission denied
    assert (await client.get("/api/v1/bills", headers=housekeeping)).status_code == 403
    assert (await client.get(f"/api/v1/bills/{bill_id}", headers=patient_headers)).status_code == 403
    bills_res = await client.get(f"/api/v1/bills?visit_id={visit_id}", headers=billing)
    assert bills_res.status_code == 200
    assert len(bills_res.json()) == 1

    # Add tariff item + implant item
    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/items",
            headers=housekeeping,
            json={"source": "procedure", "description": "ECG", "unit_price": "400.00"},
        )
    ).status_code == 403
    add_res = await client.post(
        f"/api/v1/bills/{bill_id}/items",
        headers=billing,
        json={
            "source": "procedure",
            "tariff_code": "TAR-ECG",
            "description": "ECG 12 Lead",
            "unit_price": "400.00",
        },
    )
    assert add_res.status_code == 201
    assert float(add_res.json()["bill"]["tax_total"]) == 20.0

    # Discount request -> pending -> admin approval
    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/discounts",
            headers=patient_headers,
            json={"discount_type": "amount", "requested_value": "50.00", "reason": "Senior citizen"},
        )
    ).status_code == 403
    disc_req = await client.post(
        f"/api/v1/bills/{bill_id}/discounts",
        headers=front_desk,
        json={"discount_type": "amount", "requested_value": "50.00", "reason": "Senior citizen"},
    )
    assert disc_req.status_code == 201
    disc_id = disc_req.json()["id"]

    # Discount is NOT applied before approval
    bill_before = (await client.get(f"/api/v1/bills/{bill_id}", headers=billing)).json()["bill"]
    assert float(bill_before["discount_total"]) == 0.0

    assert (await client.get("/api/v1/admin/approvals", headers=billing)).status_code == 403
    approvals = await client.get("/api/v1/admin/approvals", headers=admin)
    assert approvals.status_code == 200
    assert len(approvals.json()) == 1

    assert (
        await client.put(
            f"/api/v1/discounts/{disc_id}/decision",
            headers=billing,
            json={"decision": "approve"},
        )
    ).status_code == 403
    dec = await client.put(
        f"/api/v1/discounts/{disc_id}/decision",
        headers=admin,
        json={"decision": "approve", "remarks": "Approved"},
    )
    assert dec.status_code == 200
    assert dec.json()["status"] == "approved"

    bill_after = (await client.get(f"/api/v1/bills/{bill_id}", headers=billing)).json()["bill"]
    assert float(bill_after["discount_total"]) == 50.0

    # Immutable invoice + PDF + post-invoice credit note
    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/invoice",
            headers=housekeeping,
            json={"invoice_type": "OPD"},
        )
    ).status_code == 403
    inv_res = await client.post(
        f"/api/v1/bills/{bill_id}/invoice",
        headers=billing,
        json={"invoice_type": "OPD", "finalize": True},
    )
    assert inv_res.status_code == 201
    inv = inv_res.json()
    assert inv["invoice_number"].startswith("INV-")

    # Cannot add item to finalized bill directly
    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/items",
            headers=billing,
            json={"source": "procedure", "description": "Late charge", "unit_price": "100.00"},
        )
    ).status_code == 409

    # Credit note works post-finalization
    cn_res = await client.post(
        f"/api/v1/bills/{bill_id}/invoice",
        headers=billing,
        json={
            "invoice_type": "credit_note",
            "parent_invoice_id": inv["id"],
            "credit_amount": "50.00",
            "notes": "Post-invoice adjustment",
        },
    )
    assert cn_res.status_code == 201

    # Invoice PDF download + permission denied
    assert (await client.get(f"/api/v1/invoices/{inv['id']}/pdf", headers=housekeeping)).status_code == 403
    pdf_res = await client.get(f"/api/v1/invoices/{inv['id']}/pdf", headers=billing)
    assert pdf_res.status_code == 200
    assert pdf_res.content.startswith(b"%PDF")

    # Refund + permission denied
    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/refund",
            headers=front_desk,
            json={"amount": "50.00", "reason": "Overpayment"},
        )
    ).status_code == 403
    ref_res = await client.post(
        f"/api/v1/bills/{bill_id}/refund",
        headers=billing,
        json={"amount": "50.00", "reason": "Overpayment"},
    )
    assert ref_res.status_code == 201

    # Close shift + mismatch calculation
    assert (
        await client.post("/api/v1/shifts/close", headers=housekeeping, json={"declared_cash": "200.00"})
    ).status_code == 403
    shift_close = await client.post(
        "/api/v1/shifts/close",
        headers=billing,
        json={"declared_cash": "190.00", "notes": "Short by 10"},
    )
    assert shift_close.status_code == 200
    assert float(shift_close.json()["expected_cash"]) == 200.0
    assert float(shift_close.json()["mismatch_amount"]) == -10.0

    assert (await client.get("/api/v1/shifts", headers=housekeeping)).status_code == 403
    assert (await client.get("/api/v1/shifts", headers=billing)).status_code == 200

    # Accounting sync: simulate failure then retry
    assert (
        await client.post(
            "/api/v1/accounting/sync",
            headers=housekeeping,
            json={"target_system": "tally"},
        )
    ).status_code == 403
    sync_fail = await client.post(
        "/api/v1/accounting/sync",
        headers=billing,
        json={"target_system": "tally", "bill_id": bill_id, "simulate_failure": True},
    )
    assert sync_fail.status_code == 200
    assert sync_fail.json()[0]["status"] == "failed"

    sync_retry = await client.post(
        "/api/v1/accounting/sync",
        headers=billing,
        json={"target_system": "tally", "retry_failed": True, "simulate_failure": False},
    )
    assert sync_retry.status_code == 200
    assert any(row["status"] == "synced" and row["attempts"] >= 2 for row in sync_retry.json())
