"""M7 Clinical tests: nurse-only vitals, critical queue bump, doctor-only consultation, visit summary."""

from datetime import date, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_vitals_critical_queue_bump_and_consultation(
    client: AsyncClient,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify nurse-only vitals, critical queue promotion, doctor-only consult, billing, and summary."""
    front_desk = await auth_headers_for("front_desk")
    opd_nurse = await auth_headers_for("opd_nurse")
    doctor = await auth_headers_for("doctor")
    admin = await auth_headers_for("admin")
    housekeeping = await auth_headers_for("housekeeping")
    patient_headers = await auth_headers_for("patient")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    p1 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Normal Vitals Patient", "gender": "male"},
        )
    ).json()
    await claim_patient_for(patient_headers, p1["patient_code"], "+919800000014")
    p2 = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919811122233", "full_name": "Critical Vitals Patient", "gender": "female"},
        )
    ).json()

    today = date.today().isoformat()
    v1 = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p1["id"], "doctor_id": doc_id, "scheduled_date": today, "booking_mode": "walk_in"},
        )
    ).json()["visit"]["id"]
    v2 = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p2["id"], "doctor_id": doc_id, "scheduled_date": today, "booking_mode": "walk_in"},
        )
    ).json()["visit"]["id"]

    # Permission-denied: doctor and front_desk cannot record vitals; only nurses
    assert (
        await client.post(
            f"/api/v1/visits/{v1}/vitals",
            headers=doctor,
            json={"bp_systolic": 120, "bp_diastolic": 80, "pulse_bpm": 76, "temperature_c": "36.8", "spo2_pct": 98},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/visits/{v1}/vitals",
            headers=front_desk,
            json={"bp_systolic": 120, "bp_diastolic": 80, "pulse_bpm": 76, "temperature_c": "36.8", "spo2_pct": 98},
        )
    ).status_code == 403

    # Nurse records normal vitals for v1
    vit1 = await client.post(
        f"/api/v1/visits/{v1}/vitals",
        headers=opd_nurse,
        json={"bp_systolic": 120, "bp_diastolic": 80, "pulse_bpm": 76, "temperature_c": "36.8", "spo2_pct": 98, "weight_kg": "70.5"},
    )
    assert vit1.status_code == 201
    assert vit1.json()["is_critical"] is False
    assert vit1.json()["threshold_status"] == "REQUIRES CLINICAL SIGN-OFF"

    # Nurse records CRITICAL vitals for v2 -> bumps v2 ahead of v1 in queue!
    vit2 = await client.post(
        f"/api/v1/visits/{v2}/vitals",
        headers=opd_nurse,
        json={"bp_systolic": 195, "bp_diastolic": 125, "pulse_bpm": 142, "temperature_c": "40.1", "spo2_pct": 85},
    )
    assert vit2.status_code == 201
    assert vit2.json()["is_critical"] is True
    assert len(vit2.json()["critical_flags"]) >= 3

    queue = (await client.get(f"/api/v1/queue?doctor={doc_id}&date={today}", headers=doctor)).json()["items"]
    assert queue[0]["visit_id"] == v2

    # Read vitals happy-path & permission-denied
    assert (await client.get(f"/api/v1/visits/{v2}/vitals", headers=patient_headers)).status_code == 403
    assert (await client.get(f"/api/v1/visits/{v1}/vitals", headers=housekeeping)).status_code == 403
    assert len((await client.get(f"/api/v1/visits/{v1}/vitals", headers=doctor)).json()) == 1

    # Only doctors can consult
    assert (
        await client.post(
            "/api/v1/consultations",
            headers=opd_nurse,
            json={"visit_id": v2, "diagnosis": "Hypoxia"},
        )
    ).status_code == 403

    follow_up = (date.today() + timedelta(days=7)).isoformat()
    cons = await client.post(
        "/api/v1/consultations",
        headers=doctor,
        json={
            "visit_id": v2,
            "diagnosis": "Hypertensive Urgency with Hypoxia",
            "clinical_notes": "Stabilize O2 and monitor BP",
            "orders": {
                "prescription_notes": ["Tab Amlodipine 5mg"],
                "lab_tests": ["CBC", "RFT"],
                "radiology_studies": ["Chest X-Ray"],
                "admission_requested": False,
            },
            "follow_up_date": follow_up,
            "disposition": "follow_up",
        },
    )
    assert cons.status_code == 201
    assert cons.json()["diagnosis"] == "Hypertensive Urgency with Hypoxia"

    # Summary includes vitals, consultation, and consultation fee on bill
    assert (await client.get(f"/api/v1/visits/{v2}/summary", headers=housekeeping)).status_code == 403
    assert (await client.get(f"/api/v1/visits/{v2}/summary", headers=patient_headers)).status_code == 403

    summary = await client.get(f"/api/v1/visits/{v2}/summary", headers=doctor)
    assert summary.status_code == 200
    s_data = summary.json()
    assert len(s_data["vitals"]) == 1
    assert len(s_data["consultations"]) == 1
    assert s_data["bill"] is not None
    assert float(s_data["bill"]["net_total"]) > 0

    # Patient can read own summary
    own_summary = await client.get(f"/api/v1/visits/{v1}/summary", headers=patient_headers)
    assert own_summary.status_code == 200

    # Clinical read audit recorded
    audits = (
        await client.get(f"/api/v1/audit-logs?entity_type=visit_summary&entity_id={v2}", headers=admin)
    ).json()
    assert any(a["action"] == "read" for a in audits)
