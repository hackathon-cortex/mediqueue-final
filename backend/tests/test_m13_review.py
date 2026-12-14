"""M13 Review Scheduling tests: Section 9 report_published routing, review queue, off-duty/on-call, trends."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_section9_review_routing_queue_followup_and_trends(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify Section 9 routing on report_published, doctor review queue, off-duty routing, and trends."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    nurse = await auth_headers_for("opd_nurse")
    lab_staff = await auth_headers_for("lab_staff")
    lab_doctor = await auth_headers_for("lab_doctor")
    admin = await auth_headers_for("admin")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919833300033", "full_name": "Meera Review", "gender": "female", "age": 48},
        )
    ).json()

    # Visit 1: patient STILL IN OPD when first lab report is published -> promoted to report_review
    v1 = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    await client.post(
        f"/api/v1/visits/{v1['id']}/vitals",
        headers=nurse,
        json={"bp_systolic": 122, "bp_diastolic": 78, "pulse_bpm": 76, "temperature_c": "36.8", "spo2_pct": 99},
    )

    ord1 = (
        await client.post(
            "/api/v1/lab/orders",
            headers=doctor,
            json={"visit_id": v1["id"], "priority": "routine", "test_codes": ["LAB-RFT"]},
        )
    ).json()
    await client.post(f"/api/v1/lab/orders/{ord1['id']}/sample", headers=lab_staff, json={})
    await client.post(
        f"/api/v1/lab/orders/{ord1['id']}/results",
        headers=lab_staff,
        json={"raw_values": {"creatinine_mg_dl": 1.2}},
    )
    await client.post("/api/v1/ai/results/calculate", headers=lab_staff, json={"lab_order_id": ord1["id"]})
    await client.post(f"/api/v1/lab/orders/{ord1['id']}/verify", headers=lab_doctor, json={"action": "approve"})
    await client.post(f"/api/v1/lab/orders/{ord1['id']}/publish", headers=lab_doctor)

    # Check queue promoted v1 to report_review
    q = (await client.get(f"/api/v1/queue?doctor={doc_id}", headers=doctor)).json()
    tok = next(i for i in q["items"] if i["visit_id"] == v1["id"])
    assert tok["queue_type"] == "report_review"

    # Check review queue & RBAC
    assert (await client.get("/api/v1/review-queue", headers=housekeeping)).status_code == 403
    rq1 = (await client.get(f"/api/v1/review-queue?doctor={doc_id}", headers=doctor)).json()
    item1 = next(r for r in rq1 if r["report_id"] == ord1["id"])
    assert item1["routing_outcome"] == "queued_report_review"
    assert item1["status"] == "pending"

    # Nurse cannot mark reviewed; doctor marks reviewed
    assert (
        await client.post(
            f"/api/v1/reports/{ord1['id']}/review",
            headers=nurse,
            json={"review_notes": "looks fine"},
        )
    ).status_code == 403
    rev1 = await client.post(
        f"/api/v1/reports/{ord1['id']}/review",
        headers=doctor,
        json={"review_notes": "Baseline RFT reviewed"},
    )
    assert rev1.status_code == 200
    assert rev1.json()["status"] == "reviewed"

    # Complete consultation on v1 so patient has LEFT OPD, set doctor off_duty -> publish 2nd RFT (critical)
    await client.post(
        "/api/v1/consultations",
        headers=doctor,
        json={"visit_id": v1["id"], "diagnosis": "CKD Stage 2 monitoring", "disposition": "completed"},
    )
    await client.put(
        f"/api/v1/doctors/{doc_id}/duty-status",
        headers=admin,
        json={"duty_status": "off_duty"},
    )
    try:
        ord2 = (
            await client.post(
                "/api/v1/lab/orders",
                headers=doctor,
                json={"visit_id": v1["id"], "priority": "STAT", "test_codes": ["LAB-RFT"]},
            )
        ).json()
        await client.post(f"/api/v1/lab/orders/{ord2['id']}/sample", headers=lab_staff, json={})
        await client.post(
            f"/api/v1/lab/orders/{ord2['id']}/results",
            headers=lab_staff,
            json={"raw_values": {"creatinine_mg_dl": 5.4}},
        )
        await client.post("/api/v1/ai/results/calculate", headers=lab_staff, json={"lab_order_id": ord2["id"]})
        await client.post(f"/api/v1/lab/orders/{ord2['id']}/verify", headers=lab_doctor, json={"action": "approve"})
        await client.post(f"/api/v1/lab/orders/{ord2['id']}/publish", headers=lab_doctor)
    finally:
        await client.put(
            f"/api/v1/doctors/{doc_id}/duty-status",
            headers=admin,
            json={"duty_status": "on_duty"},
        )

    rq2 = (await client.get("/api/v1/review-queue", headers=doctor)).json()
    item2 = next(r for r in rq2 if r["report_id"] == ord2["id"])
    assert item2["routing_outcome"] == "routed_covering_on_call"
    assert item2["follow_up_visit_id"] is not None
    assert item2["is_critical"] is True

    # Longitudinal trend comparison across ord1 & ord2; patient cannot access other patient's trends
    assert (
        await client.get(f"/api/v1/reports/trends?patient_id={pat['id']}", headers=patient_headers)
    ).status_code == 403
    trends = (
        await client.get(f"/api/v1/reports/trends?patient_id={pat['id']}", headers=doctor)
    ).json()
    assert len(trends["lab_series"]) == 2
    assert trends["numeric_deltas"]["creatinine_mg_dl"]["previous"] == 1.2
    assert trends["numeric_deltas"]["creatinine_mg_dl"]["latest"] == 5.4
    assert trends["numeric_deltas"]["creatinine_mg_dl"]["delta"] == 4.2
