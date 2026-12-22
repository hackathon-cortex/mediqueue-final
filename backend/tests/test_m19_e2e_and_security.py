"""M19 Integration & Security tests: demo seed, full end-to-end patient journey, permission matrix, rate limits."""

import hashlib
import hmac
import json
from datetime import date, datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from seed.seed_demo import seed_demo_data


def _sign(body_bytes: bytes) -> str:
    secret = settings.RAZORPAY_WEBHOOK_SECRET or settings.MOCK_WEBHOOK_SECRET
    return hmac.new(secret.encode("utf-8"), body_bytes, hashlib.sha256).hexdigest()


@pytest.mark.asyncio
async def test_demo_seed_idempotent_with_50_patients_and_catalogs(
    db_session: AsyncSession,
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify seed_demo creates 50 patients, doctors + rosters, medicines + stock, beds, tests, and is idempotent."""
    first = await seed_demo_data(db_session)
    assert first["patients_created"] == 50
    assert first["doctors"] >= 4
    assert first["medicines_created"] >= 10

    second = await seed_demo_data(db_session)
    assert second["patients_created"] == 0
    assert second["medicines_created"] == 0

    admin = await auth_headers_for("admin")
    assert (await client.get("/api/v1/patients", headers=admin)).status_code == 422
    pats_res = await client.get("/api/v1/patients?patient_code=PAT-&limit=100", headers=admin)
    assert pats_res.status_code == 200
    assert int(pats_res.headers["X-Total-Count"]) >= 50
    pats = pats_res.json()
    assert len(pats) >= 50
    assert len((await client.get("/api/v1/beds", headers=admin)).json()) >= 8
    assert len((await client.get("/api/v1/lab/catalog", headers=admin)).json()) >= 4


@pytest.mark.asyncio
async def test_full_patient_journey_e2e(
    db_session: AsyncSession,
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Complete end-to-end journey: register -> triage -> book -> pay -> vitals -> consult -> rx/dispense -> lab/AI/verify/publish -> review -> admit -> ICU alarm/escalate/ack -> transfer -> clean verify -> final invoice PDF -> discharge."""
    await seed_demo_data(db_session)

    front_desk = await auth_headers_for("front_desk")
    nurse = await auth_headers_for("opd_nurse")
    doctor = await auth_headers_for("doctor")
    pharmacist = await auth_headers_for("pharmacist")
    lab_staff = await auth_headers_for("lab_staff")
    lab_doctor = await auth_headers_for("lab_doctor")
    bed_mgr = await auth_headers_for("bed_manager")
    icu_nurse = await auth_headers_for("icu_nurse")
    housekeeping = await auth_headers_for("housekeeping")
    billing = await auth_headers_for("billing")
    admin = await auth_headers_for("admin")

    # 1. Register patient (PAT-)
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={
                "phone": "+919988776655",
                "full_name": "E2E Journey Patient",
                "gender": "male",
                "age": 58,
            },
        )
    ).json()
    assert pat["patient_code"].startswith("PAT-")

    # 2. AI Triage
    tri = (
        await client.post(
            "/api/v1/ai/triage",
            headers=front_desk,
            json={"patient_id": pat["id"], "symptoms": ["fever", "breathlessness"], "age": 58},
        )
    ).json()
    await client.patch(
        f"/api/v1/triage/{tri['id']}/override",
        headers=front_desk,
        json={"decision": "confirm"},
    )

    # 3. Book slot (VIS-) & pay online via signed webhook -> confirmed!
    doc_id = (await client.get("/api/v1/doctors", headers=front_desk)).json()[0]["id"]
    # Pick the first upcoming day that has a free slot (rosters may skip weekends).
    slots: list[dict] = []
    for offset in range(1, 8):
        book_date = (date.today() + timedelta(days=offset)).isoformat()
        slots = (await client.get(f"/api/v1/doctors/{doc_id}/slots?date={book_date}", headers=front_desk)).json()
        if any(s["state"] == "free" for s in slots):
            break
    slot_id = next(s["id"] for s in slots if s["state"] == "free")

    booked = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={
                "patient_id": pat["id"],
                "doctor_id": doc_id,
                "slot_id": slot_id,
                "booking_mode": "online",
                "urgency": "urgent",
            },
        )
    ).json()
    visit_id = booked["visit"]["id"]
    assert booked["visit"]["visit_code"].startswith("VIS-")

    pay_ord = (
        await client.post(
            "/api/v1/payments/create-order",
            headers=front_desk,
            json={"visit_id": visit_id, "payment_mode": "upi"},
        )
    ).json()
    wh_body = json.dumps(
        {
            "event": "payment.captured",
            "gateway_order_id": pay_ord["gateway_order_id"],
            "gateway_payment_id": "pay_e2e_001",
        }
    ).encode()
    assert (
        await client.post(
            "/api/v1/payments/webhook",
            content=wh_body,
            headers={"Content-Type": "application/json", "X-Webhook-Signature": _sign(wh_body)},
        )
    ).status_code == 200

    # 4. Check-in & Nurse vitals
    checkin = await client.post(f"/api/v1/visits/{visit_id}/check-in", headers=front_desk)
    assert checkin.status_code == 200
    vitals = await client.post(
        f"/api/v1/visits/{visit_id}/vitals",
        headers=nurse,
        json={"bp_systolic": 134, "bp_diastolic": 84, "pulse_bpm": 92, "temperature_c": "38.2", "spo2_pct": 95},
    )
    assert vitals.status_code == 201

    # 5. Doctor consultation
    consult = await client.post(
        "/api/v1/consultations",
        headers=doctor,
        json={
            "visit_id": visit_id,
            "diagnosis": "Community-acquired pneumonia with AKI risk",
            "clinical_notes": "Prescribe Paracetamol, RFT lab, admit to ICU",
            "disposition": "admit",
        },
    )
    assert consult.status_code == 201

    # 6. Prescription (RX-) & Pharmacy FEFO dispense
    stock = (await client.get("/api/v1/inventory/stock?q=Paracetamol", headers=pharmacist)).json()
    para_id = stock[0]["medicine"]["id"]
    rx = (
        await client.post(
            "/api/v1/prescriptions",
            headers=doctor,
            json={
                "visit_id": visit_id,
                "items": [{"medicine_id": para_id, "medicine_name": "Paracetamol 500mg", "dose": "500mg", "frequency": "TID", "quantity_prescribed": 6}],
            },
        )
    ).json()
    assert rx["prescription_code"].startswith("RX-")
    rx_item_id = rx["items"][0]["id"]
    disp = await client.post(
        f"/api/v1/prescriptions/{rx['id']}/dispense",
        headers=pharmacist,
        json={"lines": [{"item_id": rx_item_id, "quantity": 6}]},
    )
    assert disp.status_code == 200

    # 7. Lab order -> sample -> raw -> AI calc -> verify -> publish
    lab_ord = (
        await client.post(
            "/api/v1/lab/orders",
            headers=doctor,
            json={"visit_id": visit_id, "priority": "STAT", "test_codes": ["LAB-RFT"]},
        )
    ).json()
    assert lab_ord["order_code"].startswith("LAB-")
    await client.post(f"/api/v1/lab/orders/{lab_ord['id']}/sample", headers=lab_staff, json={})
    await client.post(
        f"/api/v1/lab/orders/{lab_ord['id']}/results",
        headers=lab_staff,
        json={"raw_values": {"creatinine_mg_dl": 1.9}},
    )
    calc = (
        await client.post("/api/v1/ai/results/calculate", headers=lab_staff, json={"lab_order_id": lab_ord["id"]})
    ).json()
    assert "egfr_ml_min" in calc["result"]["ai_outputs"]
    await client.post(f"/api/v1/lab/orders/{lab_ord['id']}/verify", headers=lab_doctor, json={"action": "approve"})
    pub = await client.post(f"/api/v1/lab/orders/{lab_ord['id']}/publish", headers=lab_doctor)
    assert pub.status_code == 200

    # 8. Section 9 Review Queue & Doctor review sign-off
    rq = (await client.get("/api/v1/review-queue", headers=doctor)).json()
    assert any(r["report_id"] == lab_ord["id"] for r in rq)
    rev = await client.post(
        f"/api/v1/reports/{lab_ord['id']}/review",
        headers=doctor,
        json={"review_notes": "Mildly reduced eGFR; monitor hydration"},
    )
    assert rev.status_code == 200

    # 9. Admit -> ICU check-in -> Alarm escalation -> Ack -> Transfer -> Clean verify
    icu_bed = (await client.get("/api/v1/beds/suggest?bed_type=icu", headers=bed_mgr)).json()[0]
    gen_bed = (await client.get("/api/v1/beds/suggest?bed_type=general", headers=bed_mgr)).json()[0]
    adm = (
        await client.post(
            "/api/v1/admissions",
            headers=doctor,
            json={"visit_id": visit_id, "requested_bed_type": "icu", "diagnosis": "Pneumonia"},
        )
    ).json()
    assert adm["admission_code"].startswith("ADM-")
    await client.post(
        f"/api/v1/beds/{icu_bed['id']}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "monitor_id": "E2E-MON-01"},
    )

    t0 = datetime(2026, 12, 15, 12, 0, 0, tzinfo=timezone.utc)
    icu_read = (
        await client.post(
            "/api/v1/icu/readings",
            headers=icu_nurse,
            json={"bed_id": icu_bed["id"], "hr_bpm": 136, "bp_sys": 88, "bp_dia": 55, "spo2_pct": 87, "resp_rate": 26, "recorded_at": t0.isoformat()},
        )
    ).json()
    alarm_id = icu_read["alarm"]["id"]
    esc = await client.post(
        f"/api/v1/icu/alarms/check-escalations?now={quote((t0 + timedelta(seconds=130)).isoformat())}",
        headers=admin,
    )
    assert esc.json()["escalated_l1"] == 1
    await client.post(f"/api/v1/icu/alerts/{alarm_id}/ack", headers=icu_nurse, json={"note": "Stabilized"})

    # Transfer to general ward & housekeeping clean + nurse verify ICU bed
    await client.post(
        "/api/v1/beds/transfer",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "target_bed_id": gen_bed["id"], "reason": "Step-down"},
    )
    tasks = (await client.get("/api/v1/tasks?task_type=cleaning", headers=housekeeping)).json()
    icu_clean = next(t for t in tasks if t["bed_id"] == icu_bed["id"])
    await client.put(f"/api/v1/tasks/{icu_clean['id']}/status", headers=housekeeping, json={"status": "done"})
    await client.put(
        f"/api/v1/beds/{icu_bed['id']}/status",
        headers=icu_nurse,
        json={"status": "available", "verify_cleaning": True},
    )

    # 10. Settle final bill -> issue sequential INV- invoice PDF -> Discharge with PDF summary
    bill = (await client.get(f"/api/v1/bills?visit_id={visit_id}", headers=billing)).json()[0]
    await client.post(
        "/api/v1/payments/cash",
        headers=billing,
        json={"visit_id": visit_id, "amount": bill["balance_due"], "payment_mode": "card", "reference_number": "POS-E2E"},
    )
    inv = (
        await client.post(
            f"/api/v1/bills/{bill['id']}/invoice",
            headers=billing,
            json={"invoice_type": "IPD_final", "finalize": True},
        )
    ).json()
    assert inv["invoice_number"].startswith("INV-")
    inv_pdf = await client.get(f"/api/v1/invoices/{inv['id']}/pdf", headers=billing)
    assert inv_pdf.content.startswith(b"%PDF")

    disc = await client.post(
        f"/api/v1/admissions/{adm['id']}/discharge",
        headers=doctor,
        json={"discharge_summary": "Recovered fully and discharged home."},
    )
    assert disc.status_code == 200
    assert disc.json()["status"] == "discharged"
    dc_pdf = await client.get(f"/api/v1/admissions/{adm['id']}/discharge-pdf", headers=doctor)
    assert dc_pdf.content.startswith(b"%PDF")


@pytest.mark.asyncio
async def test_permission_matrix_and_otp_login_rate_limiting(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify unauthenticated 401 + RBAC 403 across modules and OTP/login 429 rate limiting."""
    housekeeping = await auth_headers_for("housekeeping")
    patient_headers = await auth_headers_for("patient")

    protected_gets_no_hk = [
        "/api/v1/patients",
        "/api/v1/staff",
        "/api/v1/pharmacy/worklist",
        "/api/v1/lab/orders",
        "/api/v1/radiology/orders",
        "/api/v1/bills",
        "/api/v1/icu/alerts",
        "/api/v1/admin/overview",
        "/api/v1/audit-logs",
        "/api/v1/settings",
    ]
    for path in protected_gets_no_hk:
        assert (await client.get(path)).status_code == 401, f"Missing 401 on {path}"
        assert (await client.get(path, headers=housekeeping)).status_code == 403, f"Expected 403 for housekeeping on {path}"

    assert (await client.get("/api/v1/admissions")).status_code == 401
    assert (await client.get("/api/v1/admissions", headers=patient_headers)).status_code == 403
    for staff_only in ("/api/v1/staff", "/api/v1/pharmacy/worklist", "/api/v1/icu/alerts", "/api/v1/admin/overview", "/api/v1/audit-logs", "/api/v1/settings"):
        assert (await client.get(staff_only, headers=patient_headers)).status_code == 403

    # OTP rate limiting: 5 allowed, 6th -> 429
    for _ in range(settings.OTP_RATE_LIMIT_MAX):
        r = await client.post("/api/v1/auth/otp", json={"action": "send", "phone": "+919999988888"})
        assert r.status_code == 200
    r_limited = await client.post("/api/v1/auth/otp", json={"action": "send", "phone": "+919999988888"})
    assert r_limited.status_code == 429

    # Login rate limiting on unknown/non-locked username: after LOGIN_RATE_LIMIT_MAX -> 429
    for _ in range(settings.LOGIN_RATE_LIMIT_MAX):
        r_login = await client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "username": "ratelimit_probe@roshanhospital.in", "password": "wrong"},
        )
        assert r_login.status_code == 401
    r_login_429 = await client.post(
        "/api/v1/auth/login",
        json={"mode": "password", "username": "ratelimit_probe@roshanhospital.in", "password": "wrong"},
    )
    assert r_login_429.status_code == 429