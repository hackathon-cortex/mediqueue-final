"""M15 ICU tests: readings, NEWS2, configurable thresholds, timed escalation, ack, nursing reports, handover, rounds, /ws/alarms."""

import asyncio
from datetime import datetime, timedelta, timezone
from urllib.parse import quote

import pytest
from httpx import AsyncClient
from starlette.testclient import TestClient

from app.main import app


@pytest.mark.asyncio
async def test_icu_readings_ews_escalation_timing_nursing_and_rbac(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify ICU readings, NEWS2, controllable-clock L1/L2 escalation, ack, nursing reports, handovers."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")
    icu_nurse = await auth_headers_for("icu_nurse")
    admin = await auth_headers_for("admin")
    housekeeping = await auth_headers_for("housekeeping")

    # Threshold configuration RBAC & REQUIRES CLINICAL SIGN-OFF check
    assert (
        await client.put(
            "/api/v1/icu/thresholds",
            headers=icu_nurse,
            json={"escalation_seconds": 60},
        )
    ).status_code == 403
    thresh = await client.put(
        "/api/v1/icu/thresholds",
        headers=admin,
        json={"spo2_min": 92, "escalation_seconds": 60},
    )
    assert thresh.status_code == 200
    assert thresh.json()["threshold_status"] == "REQUIRES CLINICAL SIGN-OFF"
    assert thresh.json()["escalation_seconds"] == 60

    # Setup occupied ICU bed
    beds = (await client.get("/api/v1/beds?bed_type=icu", headers=bed_mgr)).json()
    icu_bed = next(b for b in beds if b["status"] == "available")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855500055", "full_name": "Arjun ICU", "gender": "male", "age": 70},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    adm = (
        await client.post(
            "/api/v1/admissions",
            headers=doctor,
            json={"visit_id": visit["id"], "requested_bed_type": "icu", "diagnosis": "Septic shock"},
        )
    ).json()
    await client.post(
        f"/api/v1/beds/{icu_bed['id']}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "monitor_id": "MINDRAY-ICU-01"},
    )

    # Record critical ICU reading with deterministic timestamp T0 -> high NEWS2 + alarm
    t0 = datetime(2026, 12, 15, 10, 0, 0, tzinfo=timezone.utc)
    assert (
        await client.post(
            "/api/v1/icu/readings",
            headers=housekeeping,
            json={"bed_id": icu_bed["id"], "hr_bpm": 140, "bp_sys": 84, "bp_dia": 52, "spo2_pct": 85},
        )
    ).status_code == 403

    read_resp = await client.post(
        "/api/v1/icu/readings",
        headers=icu_nurse,
        json={
            "bed_id": icu_bed["id"],
            "source": "monitor",
            "hr_bpm": 138,
            "bp_sys": 86,
            "bp_dia": 54,
            "spo2_pct": 86,
            "resp_rate": 28,
            "temp_c": "39.4",
            "consciousness": "voice",
            "on_supplemental_o2": True,
            "recorded_at": t0.isoformat(),
        },
    )
    assert read_resp.status_code == 201
    data = read_resp.json()
    assert data["reading"]["ews_model_version"] == "news2-v1"
    assert data["reading"]["news2_risk"] == "high"
    alarm_id = data["alarm"]["id"]
    assert data["alarm"]["escalation_level"] == 0

    # Escalation timing test with controllable clock:
    # At T0 + 30s -> still within 60s window, no escalation
    e0 = await client.post(
        f"/api/v1/icu/alarms/check-escalations?now={quote((t0 + timedelta(seconds=30)).isoformat())}",
        headers=admin,
    )
    assert e0.json() == {"escalated_l1": 0, "escalated_l2": 0}

    # At T0 + 65s -> escalates to L1 (on-call doctor)
    e1 = await client.post(
        f"/api/v1/icu/alarms/check-escalations?now={quote((t0 + timedelta(seconds=65)).isoformat())}",
        headers=admin,
    )
    assert e1.json()["escalated_l1"] == 1

    # At T0 + 130s -> escalates to L2 (senior doctor + CODE BLUE)
    e2 = await client.post(
        f"/api/v1/icu/alarms/check-escalations?now={quote((t0 + timedelta(seconds=130)).isoformat())}",
        headers=admin,
    )
    assert e2.json()["escalated_l2"] == 1

    alerts = (await client.get("/api/v1/icu/alerts", headers=doctor)).json()
    al = next(a for a in alerts if a["id"] == alarm_id)
    assert al["status"] == "escalated_l2"
    assert al["emergency_code"] == "CODE BLUE"

    # Acknowledge alarm -> stops further escalation
    ack = await client.post(
        f"/api/v1/icu/alerts/{alarm_id}/ack",
        headers=icu_nurse,
        json={"note": "Started high-flow O2 & IV norepinephrine"},
    )
    assert ack.status_code == 200
    assert ack.json()["status"] == "acknowledged"

    # Nursing report & handover + acknowledgement
    rep = await client.post(
        "/api/v1/nursing/reports",
        headers=icu_nurse,
        json={
            "bed_id": icu_bed["id"],
            "shift": "morning",
            "assessment_notes": "Urine output 40ml/hr",
            "medication_log": [{"drug": "Norepinephrine", "rate": "5 mcg/min"}],
        },
    )
    assert rep.status_code == 201

    ho = await client.post(
        "/api/v1/handover",
        headers=icu_nurse,
        json={
            "bed_id": icu_bed["id"],
            "shift_from": "morning",
            "shift_to": "evening",
            "sbar_summary": "Monitor lactate at 14:00",
            "pending_tasks": ["Repeat ABG"],
        },
    )
    assert ho.status_code == 201
    ho_ack = await client.post(f"/api/v1/handover/{ho.json()['id']}/ack", headers=icu_nurse)
    assert ho_ack.status_code == 200
    assert ho_ack.json()["status"] == "acknowledged"

    # ICU rounds list shows patient & NEWS2
    rounds = (await client.get("/api/v1/icu/rounds", headers=doctor)).json()
    assert any(r["bed_id"] == icu_bed["id"] and r["latest_news2"] >= 7 for r in rounds)


@pytest.mark.asyncio
async def test_ws_alarms_endpoint(client: AsyncClient, auth_headers_for) -> None:
    """Verify /ws/alarms connects with a valid ICU nurse token."""
    token = (await auth_headers_for("icu_nurse"))["Authorization"].split()[1]

    def _connect() -> bool:
        with TestClient(app) as sync_client:
            with sync_client.websocket_connect(f"/ws/alarms?token={token}") as ws:
                return ws is not None

    assert await asyncio.to_thread(_connect)