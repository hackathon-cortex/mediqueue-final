"""M16 Staff operations tests: biometric attendance + overtime, ward rosters, leave approval + substitute reassignment."""

from datetime import datetime, timedelta, timezone

import pytest
from httpx import AsyncClient

from app.core.config import settings


@pytest.mark.asyncio
async def test_staff_ops_biometric_overtime_rosters_and_leave_reassignment(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify biometric device API key check, overtime calculation, ward rosters, and doctor patient reassignment."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    nurse_staff = (await client.get("/api/v1/staff?role=icu_nurse", headers=admin)).json()[0]
    doc1 = (await client.get("/api/v1/staff?role=doctor", headers=admin)).json()[0]

    # Create a second active doctor as substitute candidate
    doc2_resp = await client.post(
        "/api/v1/staff",
        headers=admin,
        json={
            "full_name": "Dr. Vikram Substitute",
            "role_name": "doctor",
            "department": doc1["department"],
            "specialization": doc1["specialization"] or "General Medicine",
            "phone": "+919866600066",
            "email": "vikram.sub@roshanhospital.in",
        },
    )
    assert doc2_resp.status_code == 201
    doc2 = doc2_resp.json()

    # Biometric attendance: wrong/missing API key rejected 401
    t_in = datetime(2026, 12, 15, 8, 0, 0, tzinfo=timezone.utc)
    t_out = t_in + timedelta(hours=10)  # 600 min -> 120 min overtime
    assert (
        await client.post(
            "/api/v1/attendance/biometric",
            headers={"X-Device-API-Key": "wrong-key"},
            json={"staff_code": nurse_staff["staff_code"], "event_type": "check_in", "recorded_at": t_in.isoformat()},
        )
    ).status_code == 401

    p1 = await client.post(
        "/api/v1/attendance/biometric",
        headers={"X-Device-API-Key": settings.BIOMETRIC_DEVICE_API_KEY},
        json={"staff_code": nurse_staff["staff_code"], "event_type": "check_in", "recorded_at": t_in.isoformat()},
    )
    assert p1.status_code == 201
    p2 = await client.post(
        "/api/v1/attendance/biometric",
        headers={"X-Device-API-Key": settings.BIOMETRIC_DEVICE_API_KEY},
        json={"staff_code": nurse_staff["staff_code"], "event_type": "check_out", "recorded_at": t_out.isoformat()},
    )
    assert p2.status_code == 201
    assert p2.json()["worked_minutes"] == 600
    assert p2.json()["overtime_minutes"] == 120

    assert (await client.get("/api/v1/attendance/reports", headers=patient_headers)).status_code == 403
    att_rep = (await client.get("/api/v1/attendance/reports", headers=admin)).json()
    assert any(s["staff_code"] == nurse_staff["staff_code"] and s["overtime_minutes"] == 120 for s in att_rep["summary_by_staff"])

    # Ward-wise nurse roster assignment
    today_str = datetime.now(timezone.utc).date().isoformat()
    assert (
        await client.post(
            "/api/v1/rosters",
            headers=housekeeping,
            json={"staff_id": nurse_staff["id"], "shift": "night", "roster_date": today_str, "ward_name": "ICU"},
        )
    ).status_code == 403
    roster = await client.post(
        "/api/v1/rosters",
        headers=admin,
        json={"staff_id": nurse_staff["id"], "shift": "night", "roster_date": today_str, "ward_name": "ICU"},
    )
    assert roster.status_code == 201
    assert roster.json()["ward_name"] == "ICU"

    # Book a walk-in/today patient for doc1, then submit leave & approve with doc2 -> reassigns patient!
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919866611111", "full_name": "Rohan Reassign", "gender": "male", "age": 34},
        )
    ).json()
    appt_resp = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc1["id"], "booking_mode": "walk_in"},
        )
    ).json()

    leave = await client.post(
        "/api/v1/staff/leaves",
        headers=doctor,
        json={"staff_id": doc1["id"], "start_date": today_str, "end_date": today_str, "reason": "Medical conference"},
    )
    assert leave.status_code == 201
    leave_id = leave.json()["id"]

    subs = (await client.get(f"/api/v1/staff/leaves/{leave_id}/substitutes", headers=admin)).json()
    assert any(s["id"] == doc2["id"] for s in subs)

    # Non-admin/non-scheduler denied leave approval
    assert (
        await client.put(
            f"/api/v1/staff/leaves/{leave_id}/decision",
            headers=housekeeping,
            json={"status": "approved", "substitute_staff_id": doc2["id"]},
        )
    ).status_code == 403

    decided = await client.put(
        f"/api/v1/staff/leaves/{leave_id}/decision",
        headers=admin,
        json={"status": "approved", "substitute_staff_id": doc2["id"], "decision_remarks": "Covered by Dr. Vikram"},
    )
    assert decided.status_code == 200
    assert decided.json()["status"] == "approved"
    assert decided.json()["reassigned_patients_count"] >= 1

    # Patient now appears in doc2's queue!
    q2 = (await client.get(f"/api/v1/queue?doctor={doc2['id']}", headers=doctor)).json()
    assert any(tok["visit_id"] == appt_resp["visit"]["id"] for tok in q2["items"])
