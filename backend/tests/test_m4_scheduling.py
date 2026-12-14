"""M4 Scheduling tests: profiles, rosters, leaves, slots, duty status, and covering doctors."""

from datetime import date, timedelta

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_scheduling_rosters_slots_leaves_and_covering_doctor(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify doctor profile, rosters, slot generation, duty-status, leaves, and RBAC."""
    admin = await auth_headers_for("admin")
    doctor = await auth_headers_for("doctor")
    patient = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    staff_res = await client.get("/api/v1/staff?role=doctor", headers=doctor)
    assert staff_res.status_code == 200
    doc1_id = staff_res.json()[0]["id"]

    doc2_res = await client.post(
        "/api/v1/staff",
        headers=admin,
        json={
            "full_name": "Dr. Kavita Iyer",
            "role_name": "doctor",
            "department": "General Medicine",
            "specialization": "Internal Medicine",
            "phone": "+919833333333",
        },
    )
    assert doc2_res.status_code == 201
    doc2_id = doc2_res.json()["id"]

    # Permission-denied checks
    assert (await client.get(f"/api/v1/doctors/{doc1_id}/schedule", headers=housekeeping)).status_code == 403
    assert (
        await client.put(
            f"/api/v1/doctors/{doc1_id}/duty-status",
            headers=patient,
            json={"duty_status": "off_duty"},
        )
    ).status_code == 403
    assert (
        await client.put(
            f"/api/v1/doctors/{doc1_id}/profile",
            headers=patient,
            json={"specialty": "Internal Medicine"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/doctors/{doc1_id}/rosters",
            headers=patient,
            json={"day_of_week": 0, "start_time": "09:00:00", "end_time": "10:00:00"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/doctors/{doc1_id}/leaves",
            headers=patient,
            json={"start_date": "2026-12-20", "end_date": "2026-12-20", "reason": "Personal"},
        )
    ).status_code == 403
    assert (await client.get(f"/api/v1/doctors/{doc1_id}/slots", headers=housekeeping)).status_code == 403
    assert (
        await client.get(f"/api/v1/doctors/{doc1_id}/covering-suggestion", headers=housekeeping)
    ).status_code == 403

    # Upsert profile
    prof_res = await client.put(
        f"/api/v1/doctors/{doc1_id}/profile",
        headers=doctor,
        json={
            "specialty": "Internal Medicine",
            "department": "General Medicine",
            "consultation_fee": "600.00",
            "slot_duration_minutes": 30,
            "duty_status": "on_duty",
            "assignment_type": "opd",
        },
    )
    assert prof_res.status_code == 200
    assert prof_res.json()["slot_duration_minutes"] == 30

    target_date = date.today() + timedelta(days=2)
    roster_res = await client.post(
        f"/api/v1/doctors/{doc1_id}/rosters",
        headers=doctor,
        json={
            "day_of_week": target_date.weekday(),
            "shift": "morning",
            "start_time": "09:00:00",
            "end_time": "11:00:00",
            "assignment": "opd",
            "is_on_call": False,
        },
    )
    assert roster_res.status_code == 201

    # Slots generation (2 hours / 30 min = 4 free slots)
    slots_res = await client.get(
        f"/api/v1/doctors/{doc1_id}/slots?date={target_date.isoformat()}",
        headers=patient,
    )
    assert slots_res.status_code == 200
    slots = slots_res.json()
    assert len(slots) == 4
    assert all(s["state"] == "free" for s in slots)

    # Covering suggestion finds doc2
    cov_res = await client.get(
        f"/api/v1/doctors/{doc1_id}/covering-suggestion?date={target_date.isoformat()}",
        headers=doctor,
    )
    assert cov_res.status_code == 200
    assert any(c["doctor_id"] == doc2_id for c in cov_res.json())

    # Leave blocks free slots and assigns covering doctor
    leave_res = await client.post(
        f"/api/v1/doctors/{doc1_id}/leaves",
        headers=doctor,
        json={
            "start_date": target_date.isoformat(),
            "end_date": target_date.isoformat(),
            "reason": "Conference",
            "status": "approved",
        },
    )
    assert leave_res.status_code == 201
    assert leave_res.json()["covering_doctor_id"] == doc2_id

    blocked_slots = await client.get(
        f"/api/v1/doctors/{doc1_id}/slots?date={target_date.isoformat()}",
        headers=patient,
    )
    assert all(s["state"] == "blocked" for s in blocked_slots.json())

    # Off-duty returns covering suggestions
    duty_res = await client.put(
        f"/api/v1/doctors/{doc1_id}/duty-status",
        headers=doctor,
        json={"duty_status": "off_duty"},
    )
    assert duty_res.status_code == 200
    assert duty_res.json()["profile"]["duty_status"] == "off_duty"
    assert len(duty_res.json()["covering_suggestions"]) >= 1

    sched_res = await client.get(f"/api/v1/doctors/{doc1_id}/schedule", headers=doctor)
    assert sched_res.status_code == 200
    assert len(sched_res.json()["rosters"]) == 1
    assert len(sched_res.json()["leaves"]) == 1
