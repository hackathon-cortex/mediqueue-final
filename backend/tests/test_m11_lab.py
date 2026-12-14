"""M11 Lab tests: catalog, orders, sample barcode PDF, raw entry, deterministic AI calc, verify/reject, publish."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_lab_workflow_ai_calc_verification_and_rbac(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Test complete M11 lab flow: permissions, barcode PDF, raw-only guard, AI calc, verify, publish."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    lab_staff = await auth_headers_for("lab_staff")
    lab_doctor = await auth_headers_for("lab_doctor")
    admin = await auth_headers_for("admin")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    # Catalog permissions: lab_staff can read, housekeeping cannot; only admin can upsert catalog
    assert (await client.get("/api/v1/lab/catalog", headers=housekeeping)).status_code == 403
    cat_resp = await client.get("/api/v1/lab/catalog", headers=lab_staff)
    assert cat_resp.status_code == 200
    assert any(item["code"] == "LAB-RFT" for item in cat_resp.json())

    assert (
        await client.post(
            "/api/v1/lab/catalog",
            headers=lab_staff,
            json={"code": "LAB-CUSTOM", "name": "Custom", "price": "200.00"},
        )
    ).status_code == 403
    upsert_resp = await client.post(
        "/api/v1/lab/catalog",
        headers=admin,
        json={
            "code": "LAB-CUSTOM",
            "name": "Custom Panel",
            "sample_type": "serum",
            "price": "250.00",
            "ranges_json": {"potassium": {"low": 3.5, "high": 5.1, "crit_high": 6.2}},
            "formula_type": "none",
        },
    )
    assert upsert_resp.status_code == 201
    assert upsert_resp.json()["threshold_status"] == "REQUIRES CLINICAL SIGN-OFF"

    # Register patient & create walk-in visit
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={
                "phone": "+919811100011",
                "full_name": "Ramesh Lab Test",
                "gender": "male",
                "age": 55,
            },
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]

    # Doctor orders lab tests; non-doctor rejected
    assert (
        await client.post(
            "/api/v1/lab/orders",
            headers=lab_staff,
            json={"visit_id": visit["id"], "priority": "STAT", "test_codes": ["LAB-RFT"]},
        )
    ).status_code == 403

    order = (
        await client.post(
            "/api/v1/lab/orders",
            headers=doctor,
            json={
                "visit_id": visit["id"],
                "priority": "STAT",
                "test_codes": ["LAB-RFT", "LAB-LIPID", "LAB-ELEC"],
                "clinical_notes": "Rule out AKI",
            },
        )
    ).json()
    assert order["order_code"].startswith("LAB-")
    assert order["status"] == "ordered"

    # Sample collection & barcode PDF
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/sample",
            headers=housekeeping,
            json={},
        )
    ).status_code == 403
    sampled = (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/sample",
            headers=lab_staff,
            json={},
        )
    ).json()
    assert sampled["status"] == "sample_collected"
    assert sampled["sample_id"] == f"SMP-{order['order_code']}"

    assert (
        await client.get(
            f"/api/v1/lab/orders/{order['id']}/barcode-pdf",
            headers=housekeeping,
        )
    ).status_code == 403
    pdf_resp = await client.get(
        f"/api/v1/lab/orders/{order['id']}/barcode-pdf",
        headers=lab_staff,
    )
    assert pdf_resp.status_code == 200
    assert pdf_resp.headers["content-type"].startswith("application/pdf")
    assert pdf_resp.content.startswith(b"%PDF")

    # Raw-value-only guard: submitting derived key fails with 400
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/results",
            headers=lab_staff,
            json={"raw_values": {"creatinine": 2.4, "egfr_ml_min": 30.0}},
        )
    ).status_code == 400

    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/results",
            headers=housekeeping,
            json={"raw_values": {"creatinine": 2.4}},
        )
    ).status_code == 403

    # Enter valid raw values including critical potassium -> triggers UNVERIFIED alert after AI calc
    raw_resp = await client.post(
        f"/api/v1/lab/orders/{order['id']}/results",
        headers=lab_staff,
        json={
            "raw_values": {
                "creatinine_mg_dl": 2.4,
                "total_cholesterol_mg_dl": 240.0,
                "hdl_mg_dl": 42.0,
                "triglycerides_mg_dl": 150.0,
                "sodium_meq_l": 140.0,
                "potassium_meq_l": 6.6,
                "chloride_meq_l": 100.0,
                "bicarbonate_meq_l": 18.0,
            }
        },
    )
    assert raw_resp.status_code == 200
    assert raw_resp.json()["status"] == "raw_entered"

    # AI calculation (deterministic, stores model_version and flags UNVERIFIED critical)
    assert (
        await client.post(
            "/api/v1/ai/results/calculate",
            headers=housekeeping,
            json={"lab_order_id": order["id"]},
        )
    ).status_code == 403
    calc_resp = await client.post(
        "/api/v1/ai/results/calculate",
        headers=lab_staff,
        json={"lab_order_id": order["id"]},
    )
    assert calc_resp.status_code == 200
    res = calc_resp.json()["result"]
    assert res["ai_model_version"] == "lab-calc-v1"
    assert "egfr_ml_min" in res["ai_outputs"]
    assert res["ai_outputs"]["ldl_mg_dl"] == 168.0
    assert res["ai_outputs"]["anion_gap_meq_l"] == 28.6
    assert res["has_critical_unverified"] is True
    assert any("potassium_meq_l" in flag for flag in res["critical_flags"])

    # Check doctor received UNVERIFIED critical alert notification
    doc_notifs = (await client.get("/api/v1/notifications", headers=doctor)).json()
    assert any("UNVERIFIED" in n["title"] or "UNVERIFIED" in n["body"] for n in doc_notifs)

    # Verification: lab_staff CANNOT verify; only lab_doctor (or admin) can
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/verify",
            headers=lab_staff,
            json={"action": "approve"},
        )
    ).status_code == 403

    # Cannot publish before verification
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/publish",
            headers=lab_doctor,
        )
    ).status_code == 409

    # Reject first -> resets status to sample_collected for re-entry
    reject_resp = await client.post(
        f"/api/v1/lab/orders/{order['id']}/verify",
        headers=lab_doctor,
        json={
            "action": "reject",
            "rejection_reason": "Hemolyzed sample potassium spike",
            "rejection_action": "reenter",
        },
    )
    assert reject_resp.status_code == 200
    assert reject_resp.json()["status"] == "sample_collected"
    assert reject_resp.json()["result"]["verification_status"] == "rejected"

    # Re-enter corrected raw value and re-run AI calc
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/results",
            headers=lab_staff,
            json={
                "raw_values": {
                    "creatinine_mg_dl": 2.4,
                    "sodium_meq_l": 140.0,
                    "potassium_meq_l": 4.9,
                    "chloride_meq_l": 100.0,
                    "bicarbonate_meq_l": 22.0,
                }
            },
        )
    ).status_code == 200
    assert (
        await client.post(
            "/api/v1/ai/results/calculate",
            headers=lab_staff,
            json={"lab_order_id": order["id"]},
        )
    ).status_code == 200

    # Patient should NOT see unpublished report yet
    pat_orders_before = (await client.get("/api/v1/lab/orders", headers=patient_headers)).json()
    assert all(o["id"] != order["id"] for o in pat_orders_before)

    # Lab doctor edit_approve -> legal final values stored
    verify_resp = await client.post(
        f"/api/v1/lab/orders/{order['id']}/verify",
        headers=lab_doctor,
        json={
            "action": "edit_approve",
            "edited_values": {"potassium_meq_l": 4.8},
        },
    )
    assert verify_resp.status_code == 200
    assert verify_resp.json()["status"] == "verified"
    assert verify_resp.json()["result"]["final_values"]["potassium_meq_l"] == 4.8
    assert verify_resp.json()["result"]["has_critical_unverified"] is False

    # Publish report: lab_staff denied, lab_doctor succeeds
    assert (
        await client.post(
            f"/api/v1/lab/orders/{order['id']}/publish",
            headers=lab_staff,
        )
    ).status_code == 403
    pub_resp = await client.post(
        f"/api/v1/lab/orders/{order['id']}/publish",
        headers=lab_doctor,
    )
    assert pub_resp.status_code == 200
    assert pub_resp.json()["status"] == "published"
    assert pub_resp.json()["result"]["published_at"] is not None

    # Verify bill has lab charges added
    bills_resp = await client.get(f"/api/v1/bills?visit_id={visit['id']}", headers=front_desk)
    assert bills_resp.status_code == 200
    bill_id = bills_resp.json()[0]["id"]
    bill_detail = await client.get(f"/api/v1/bills/{bill_id}", headers=front_desk)
    assert bill_detail.status_code == 200
    assert any(item["source"] == "lab" for item in bill_detail.json()["items"])
