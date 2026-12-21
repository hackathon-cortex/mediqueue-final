"""M14 Beds and admission tests: state machine, suggestion, waiting list, check-in, transfer split charges, cleaning verify, discharge PDF, /ws/beds, daily charges."""

from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from starlette.websockets import WebSocketDisconnect

from app.main import app
from tests.ws_helpers import asgi_ws_connect


@pytest.mark.asyncio
async def test_beds_admission_transfer_cleaning_discharge_and_rbac(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify full inpatient lifecycle, permissions, cleaning lock, billing clearance, and daily job."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")
    icu_nurse = await auth_headers_for("icu_nurse")
    housekeeping = await auth_headers_for("housekeeping")
    billing = await auth_headers_for("billing")
    patient_headers = await auth_headers_for("patient")

    # Bed master & permissions
    assert (await client.get("/api/v1/beds", headers=patient_headers)).status_code == 403
    beds = (await client.get("/api/v1/beds", headers=bed_mgr)).json()
    assert len(beds) >= 8

    assert (
        await client.post(
            "/api/v1/beds",
            headers=housekeeping,
            json={"bed_code": "X-1", "ward_name": "Ward", "bed_type": "general", "daily_charge": "1000.00"},
        )
    ).status_code == 403
    created_bed = await client.post(
        "/api/v1/beds",
        headers=bed_mgr,
        json={
            "bed_code": "GEN-199",
            "ward_name": "General Ward",
            "bed_type": "general",
            "floor_number": 1,
            "equipment": ["oxygen"],
            "daily_charge": "1000.00",
        },
    )
    assert created_bed.status_code == 201

    # Best-fit suggestion for ICU ventilator bed
    sug = (await client.get("/api/v1/beds/suggest?bed_type=icu&equipment=ventilator", headers=bed_mgr)).json()
    assert len(sug) >= 1
    assert sug[0]["bed_type"] == "icu"
    icu_bed_id = sug[0]["id"]
    gen_bed = next(b for b in beds if b["bed_code"] == "GEN-101")

    # Register patient & walk-in visit -> create admission
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919844400044", "full_name": "Suresh Inpatient", "gender": "male", "age": 62},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]

    assert (
        await client.post(
            "/api/v1/admissions",
            headers=housekeeping,
            json={"visit_id": visit["id"], "requested_bed_type": "icu"},
        )
    ).status_code == 403
    adm = (
        await client.post(
            "/api/v1/admissions",
            headers=doctor,
            json={
                "visit_id": visit["id"],
                "requested_bed_type": "icu",
                "required_equipment": ["ventilator"],
                "waiting_priority": "critical",
                "diagnosis": "COPD exacerbation",
            },
        )
    ).json()
    assert adm["admission_code"].startswith("ADM-")
    assert adm["status"] == "waiting"
    assert any(w["id"] == adm["id"] for w in (await client.get("/api/v1/beds/waiting-list", headers=bed_mgr)).json())

    # Reserve ICU bed & Check-in linking monitor ID
    assert (
        await client.post(
            f"/api/v1/beds/{icu_bed_id}/reserve",
            headers=housekeeping,
            json={"admission_id": adm["id"]},
        )
    ).status_code == 403
    res_bed = await client.post(
        f"/api/v1/beds/{icu_bed_id}/reserve",
        headers=bed_mgr,
        json={"admission_id": adm["id"]},
    )
    assert res_bed.status_code == 200
    assert res_bed.json()["status"] == "reserved"

    checkin = await client.post(
        f"/api/v1/beds/{icu_bed_id}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "monitor_id": "PHILIPS-ICU-01"},
    )
    assert checkin.status_code == 200
    assert checkin.json()["status"] == "admitted"
    assert checkin.json()["monitor_id"] == "PHILIPS-ICU-01"

    # Daily bed-charge accrual job (tomorrow -> bills once; re-run tomorrow -> 0)
    tomorrow = (date.today() + timedelta(days=1)).isoformat()
    run1 = await client.post(f"/api/v1/beds/run-daily-charges?target_date={tomorrow}", headers=bed_mgr)
    assert run1.status_code == 200
    assert run1.json()["charged_admissions"] >= 1
    run2 = await client.post(f"/api/v1/beds/run-daily-charges?target_date={tomorrow}", headers=bed_mgr)
    assert run2.json()["charged_admissions"] == 0

    # Transfer patient from ICU to General Ward bed GEN-101 -> old bed enters cleaning + task created
    trf = await client.post(
        "/api/v1/beds/transfer",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "target_bed_id": gen_bed["id"], "reason": "Stepping down"},
    )
    assert trf.status_code == 200
    assert trf.json()["bed_id"] == gen_bed["id"]

    # Old ICU bed cannot become available before housekeeping finishes cleaning task
    assert (
        await client.put(
            f"/api/v1/beds/{icu_bed_id}/status",
            headers=icu_nurse,
            json={"status": "available", "verify_cleaning": True},
        )
    ).status_code == 409

    # Housekeeping marks cleaning task done, cannot mark bed available themselves (403); nurse verifies!
    clean_tasks = (await client.get("/api/v1/tasks?task_type=cleaning", headers=housekeeping)).json()
    icu_task = next(t for t in clean_tasks if t["bed_id"] == icu_bed_id)
    assert (
        await client.put(
            f"/api/v1/tasks/{icu_task['id']}/status",
            headers=housekeeping,
            json={"status": "done"},
        )
    ).status_code == 200
    assert (
        await client.put(
            f"/api/v1/beds/{icu_bed_id}/status",
            headers=housekeeping,
            json={"status": "available", "verify_cleaning": True},
        )
    ).status_code == 403
    freed = await client.put(
        f"/api/v1/beds/{icu_bed_id}/status",
        headers=icu_nurse,
        json={"status": "available", "verify_cleaning": True},
    )
    assert freed.status_code == 200
    assert freed.json()["status"] == "available"

    # Porter transport task
    porter = await client.post(
        "/api/v1/tasks",
        headers=bed_mgr,
        json={
            "task_type": "transport",
            "patient_id": pat["id"],
            "priority": "urgent",
            "source_location": "ICU",
            "destination_location": "General Ward",
        },
    )
    assert porter.status_code == 201

    # Discharge requires billing clearance while balance > 0
    assert (
        await client.post(
            f"/api/v1/admissions/{adm['id']}/discharge",
            headers=doctor,
            json={"discharge_summary": "Stable for home discharge"},
        )
    ).status_code == 409

    # Settle visit bill then discharge and download PDF summary
    bill = (await client.get(f"/api/v1/bills?visit_id={visit['id']}", headers=billing)).json()[0]
    pay_resp = await client.post(
        "/api/v1/payments/cash",
        headers=billing,
        json={
            "visit_id": visit["id"],
            "amount": bill["balance_due"],
            "payment_mode": "upi_qr",
            "reference_number": "UPI-IPD-CLEAR",
        },
    )
    assert pay_resp.status_code == 201
    disc = await client.post(
        f"/api/v1/admissions/{adm['id']}/discharge",
        headers=doctor,
        json={
            "discharge_summary": "COPD resolved with bronchodilators and oxygen.",
            "follow_up_instructions": "OPD review in 7 days",
        },
    )
    assert disc.status_code == 200
    assert disc.json()["status"] == "discharged"

    pdf_resp = await client.get(f"/api/v1/admissions/{adm['id']}/discharge-pdf", headers=doctor)
    assert pdf_resp.status_code == 200
    assert pdf_resp.content.startswith(b"%PDF")

    metrics = (await client.get("/api/v1/beds/metrics", headers=bed_mgr)).json()
    assert metrics["total_discharges"] >= 1
    assert metrics["total_beds"] >= 8


@pytest.mark.asyncio
async def test_ws_beds_endpoint(client: AsyncClient, auth_headers_for) -> None:
    """Verify /ws/beds connects with a valid token and refuses unauthorized/unauthenticated clients."""
    token = (await auth_headers_for("bed_manager"))["Authorization"].split()[1]
    patient_token = (await auth_headers_for("patient"))["Authorization"].split()[1]

    async with asgi_ws_connect(app, f"/ws/beds?token={token}") as ws:
        await ws.send_text("ping")
        pong = await ws.receive_json()
        assert pong == {"event": "heartbeat", "type": "pong"}

    with pytest.raises(WebSocketDisconnect) as denied_exc:
        async with asgi_ws_connect(app, f"/ws/beds?token={patient_token}"):
            pass
    assert denied_exc.value.code == 4403

    with pytest.raises(WebSocketDisconnect) as unauth_exc:
        async with asgi_ws_connect(app, "/ws/beds"):
            pass
    assert unauth_exc.value.code == 4401