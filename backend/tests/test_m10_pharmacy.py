"""M10 Prescriptions & Pharmacy tests: safety checks, versioning, FEFO, substitutes, PO/GRN, ward doses, concurrency."""

import asyncio
from datetime import date, timedelta

import pytest
from httpx import AsyncClient

from app.core.config import settings


@pytest.mark.asyncio
async def test_prescriptions_safety_fefo_substitutes_po_ward_and_stock_safety(
    client: AsyncClient,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify full Rx/pharmacy workflow, RBAC, FEFO, safety warnings, and non-negative stock."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    pharmacist = await auth_headers_for("pharmacist")
    icu_nurse = await auth_headers_for("icu_nurse")
    billing = await auth_headers_for("billing")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    # Setup medicines + batches (FEFO: batch B1 expires sooner than B2)
    assert (
        await client.post(
            "/api/v1/inventory/medicines",
            headers=doctor,
            json={"code": "M1", "name": "Test", "generic_name": "Test", "unit_price": "10.00"},
        )
    ).status_code == 403

    med_amox = (
        await client.post(
            "/api/v1/inventory/medicines",
            headers=pharmacist,
            json={
                "code": "MED-AMOX",
                "name": "Amoxicillin 500mg",
                "generic_name": "Amoxicillin",
                "unit_price": "15.00",
                "tax_percent": "5.00",
                "reorder_level": 5,
                "max_daily_dose_mg": 1500,
                "allergen_tags": ["penicillin"],
            },
        )
    ).json()
    med_asp = (
        await client.post(
            "/api/v1/inventory/medicines",
            headers=pharmacist,
            json={
                "code": "MED-ASP",
                "name": "Aspirin 75mg",
                "generic_name": "Aspirin",
                "unit_price": "5.00",
                "reorder_level": 5,
            },
        )
    ).json()

    # PO + GRN receiving two batches of Amoxicillin (early expiry first)
    assert (
        await client.post(
            "/api/v1/inventory/purchase-orders",
            headers=housekeeping,
            json={"supplier_name": "MedSupply", "items": [{"medicine_id": med_amox["id"], "quantity": 10, "unit_cost": "8.00"}]},
        )
    ).status_code == 403

    po = (
        await client.post(
            "/api/v1/inventory/purchase-orders",
            headers=pharmacist,
            json={
                "supplier_name": "MedSupply India",
                "items": [{"medicine_id": med_amox["id"], "quantity": 10, "unit_cost": "8.00"}],
            },
        )
    ).json()
    assert len((await client.get("/api/v1/inventory/purchase-orders", headers=pharmacist)).json()) >= 1

    early_exp = (date.today() + timedelta(days=20)).isoformat()
    late_exp = (date.today() + timedelta(days=180)).isoformat()
    grn = await client.post(
        f"/api/v1/inventory/purchase-orders/{po['id']}/receive",
        headers=pharmacist,
        json={
            "items": [
                {"medicine_id": med_amox["id"], "batch_number": "BATCH-EARLY", "expiry_date": early_exp, "quantity": 4, "cost_price": "8.00"},
                {"medicine_id": med_amox["id"], "batch_number": "BATCH-LATE", "expiry_date": late_exp, "quantity": 6, "cost_price": "8.00"},
                {"medicine_id": med_asp["id"], "batch_number": "ASP-1", "expiry_date": late_exp, "quantity": 5, "cost_price": "2.00"},
            ]
        },
    )
    assert grn.status_code == 200
    assert grn.json()["status"] == "received"

    assert (await client.get("/api/v1/inventory/stock", headers=housekeeping)).status_code == 403
    stock_list = (await client.get("/api/v1/inventory/stock", headers=pharmacist)).json()
    assert len(stock_list) == 2

    # Register patient with Penicillin allergy & Warfarin current med -> triggers safety checks!
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={
                "phone": "+919800000014",
                "full_name": "Pharma Patient",
                "gender": "male",
                "allergies": [{"substance": "Penicillin", "severity": "severe"}],
                "current_medicines": [{"name": "Warfarin", "dose": "5mg"}],
            },
        )
    ).json()
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")
    visit_id = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]["id"]

    # Only doctors can prescribe
    assert (
        await client.post(
            "/api/v1/prescriptions",
            headers=pharmacist,
            json={
                "visit_id": visit_id,
                "items": [{"medicine_id": med_amox["id"], "medicine_name": "Amoxicillin 500mg", "dose": "500mg", "frequency": "TID", "quantity_prescribed": 5}],
            },
        )
    ).status_code == 403

    rx_res = await client.post(
        "/api/v1/prescriptions",
        headers=doctor,
        json={
            "visit_id": visit_id,
            "items": [
                {
                    "medicine_id": med_amox["id"],
                    "medicine_name": "Amoxicillin 500mg",
                    "dose": "1000mg",
                    "daily_dose_mg": 3000,
                    "frequency": "TID",
                    "quantity_prescribed": 6,
                },
                {
                    "medicine_id": med_asp["id"],
                    "medicine_name": "Aspirin 75mg",
                    "dose": "75mg",
                    "frequency": "OD",
                    "quantity_prescribed": 10,
                },
            ],
        },
    )
    assert rx_res.status_code == 201
    rx = rx_res.json()
    assert rx["prescription_code"].startswith("RX-")
    warning_types = {w["type"] for w in rx["safety_warnings"]}
    assert {"allergy", "dose", "interaction"}.issubset(warning_types)

    # Revise prescription creates v2
    rev = await client.post(
        f"/api/v1/prescriptions/{rx['id']}/revise",
        headers=doctor,
        json={
            "notes": "Switched after allergy alert",
            "items": [
                {
                    "medicine_id": med_amox["id"],
                    "medicine_name": "Amoxicillin 500mg",
                    "dose": "500mg",
                    "daily_dose_mg": 1000,
                    "frequency": "BD",
                    "quantity_prescribed": 6,
                },
                {
                    "medicine_id": med_asp["id"],
                    "medicine_name": "Aspirin 75mg",
                    "dose": "75mg",
                    "frequency": "OD",
                    "quantity_prescribed": 5,
                },
            ],
        },
    )
    assert rev.status_code == 201
    rx_v2 = rev.json()
    assert rx_v2["version"] == 2

    # Worklist searchable by RX code, PAT code, QR
    assert (await client.get("/api/v1/pharmacy/worklist", headers=housekeeping)).status_code == 403
    wl = (await client.get(f"/api/v1/pharmacy/worklist?q={rx_v2['prescription_code']}", headers=pharmacist)).json()
    assert len(wl) == 1

    # Propose substitute on item 1 -> cannot dispense substitute without doctor approval!
    item0 = rx_v2["items"][0]
    item1 = rx_v2["items"][1]
    sub_prop = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/dispense",
        headers=pharmacist,
        json={"lines": [{"item_id": item1["id"], "propose_substitute": "Aspirin 75mg"}]},
    )
    assert sub_prop.status_code == 200

    blocked_sub = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/dispense",
        headers=pharmacist,
        json={"lines": [{"item_id": item1["id"], "quantity": 2}]},
    )
    assert blocked_sub.status_code == 409

    # Doctor approves substitute
    assert (
        await client.post(
            f"/api/v1/prescriptions/{rx_v2['id']}/items/{item1['id']}/approve-substitute",
            headers=pharmacist,
        )
    ).status_code == 403
    app_sub = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/items/{item1['id']}/approve-substitute",
        headers=doctor,
    )
    assert app_sub.status_code == 200

    # Dispense item0 (qty 6 -> takes 4 from BATCH-EARLY + 2 from BATCH-LATE FEFO!) and partial on item1 (qty 2)
    assert (
        await client.post(
            f"/api/v1/prescriptions/{rx_v2['id']}/dispense",
            headers=housekeeping,
            json={"lines": [{"item_id": item0["id"], "quantity": 6}]},
        )
    ).status_code == 403

    # Phase 3: severe allergy/interaction/dose alerts block dispensing until a doctor overrides with a reason.
    blocked_alert = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/dispense",
        headers=pharmacist,
        json={"lines": [{"item_id": item0["id"], "quantity": 6}]},
    )
    assert blocked_alert.status_code == 409
    assert "override" in blocked_alert.json()["detail"].lower()
    assert (
        await client.post(
            f"/api/v1/prescriptions/{rx_v2['id']}/override-safety",
            headers=pharmacist,
            json={"reason": "Pharmacist should not be able to override"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/prescriptions/{rx_v2['id']}/override-safety",
            headers=doctor,
            json={"reason": ""},
        )
    ).status_code == 422
    overridden = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/override-safety",
        headers=doctor,
        json={"reason": "Benefit outweighs risk; patient monitored"},
    )
    assert overridden.status_code == 200, overridden.text
    assert overridden.json()["safety_override_reason"] == "Benefit outweighs risk; patient monitored"

    disp = await client.post(
        f"/api/v1/prescriptions/{rx_v2['id']}/dispense",
        headers=pharmacist,
        json={
            "lines": [
                {"item_id": item0["id"], "quantity": 6},
                {"item_id": item1["id"], "quantity": 2},
            ]
        },
    )
    assert disp.status_code == 200
    d_body = disp.json()
    assert d_body["prescription_status"] == "partially_dispensed"
    assert d_body["batches_deducted"][0]["batch_number"] == "BATCH-EARLY"
    assert d_body["batches_deducted"][0]["quantity"] == 4
    assert float(d_body["billed_amount"]) > 0

    # Verify pharmacy charges landed on Bill
    bills = (await client.get(f"/api/v1/bills?visit_id={visit_id}", headers=billing)).json()
    assert len(bills) == 1
    assert float(bills[0]["net_total"]) > 0

    # Returns & Write-offs
    late_batch_id = d_body["batches_deducted"][1]["batch_id"]
    assert (
        await client.post(
            "/api/v1/inventory/returns",
            headers=doctor,
            json={"batch_id": late_batch_id, "quantity": 1, "reason": "Returned"},
        )
    ).status_code == 403
    ret = await client.post(
        "/api/v1/inventory/returns",
        headers=pharmacist,
        json={"batch_id": late_batch_id, "quantity": 1, "reason": "Unopened strip return"},
    )
    assert ret.status_code == 200

    assert (
        await client.post(
            "/api/v1/inventory/write-offs",
            headers=doctor,
            json={"batch_id": late_batch_id, "quantity": 1, "reason": "Damaged"},
        )
    ).status_code == 403
    wo = await client.post(
        "/api/v1/inventory/write-offs",
        headers=pharmacist,
        json={"batch_id": late_batch_id, "quantity": 1, "reason": "Damaged blister pack"},
    )
    assert wo.status_code == 200

    # Sequential stock exhaustion protection (4 left in BATCH-LATE; selling 4 works, 1 more fails 409)
    assert (
        await client.post(
            "/api/v1/pharmacy/walk-in-sales",
            headers=housekeeping,
            json={"items": [{"medicine_id": med_amox["id"], "quantity": 1}]},
        )
    ).status_code == 403
    sale_ok = await client.post(
        "/api/v1/pharmacy/walk-in-sales",
        headers=pharmacist,
        json={"items": [{"medicine_id": med_amox["id"], "quantity": 4}], "payment_mode": "upi_qr"},
    )
    assert sale_ok.status_code == 201
    sale_over = await client.post(
        "/api/v1/pharmacy/walk-in-sales",
        headers=pharmacist,
        json={"items": [{"medicine_id": med_amox["id"], "quantity": 1}], "payment_mode": "cash"},
    )
    assert sale_over.status_code == 409

    # Ward medication order + nurse dose log deducts stock & bills visit
    assert (
        await client.post(
            "/api/v1/pharmacy/ward-orders",
            headers=icu_nurse,
            json={"visit_id": visit_id, "medicine_id": med_asp["id"], "dose": "75mg", "frequency": "OD"},
        )
    ).status_code == 403
    w_order = await client.post(
        "/api/v1/pharmacy/ward-orders",
        headers=doctor,
        json={"visit_id": visit_id, "medicine_id": med_asp["id"], "dose": "75mg", "frequency": "OD"},
    )
    assert w_order.status_code == 201

    assert (
        await client.post(
            f"/api/v1/pharmacy/ward-orders/{w_order.json()['id']}/dose",
            headers=housekeeping,
            json={"quantity": 1, "scanned_patient_code": "PAT-X", "scanned_medicine_code": "MED-X"},
        )
    ).status_code == 403
    # Phase 3: nurse must scan the right patient and the right medicine before a dose is logged.
    wrong_patient = await client.post(
        f"/api/v1/pharmacy/ward-orders/{w_order.json()['id']}/dose",
        headers=icu_nurse,
        json={"quantity": 1, "scanned_patient_code": "PAT-000000-9999", "scanned_medicine_code": "MED-ASP"},
    )
    assert wrong_patient.status_code == 400
    wrong_medicine = await client.post(
        f"/api/v1/pharmacy/ward-orders/{w_order.json()['id']}/dose",
        headers=icu_nurse,
        json={
            "quantity": 1,
            "scanned_patient_code": patient["patient_code"],
            "scanned_medicine_code": "MED-WRONG",
        },
    )
    assert wrong_medicine.status_code == 400
    dose = await client.post(
        f"/api/v1/pharmacy/ward-orders/{w_order.json()['id']}/dose",
        headers=icu_nurse,
        json={
            "quantity": 1,
            "scanned_patient_code": patient["patient_code"],
            "scanned_medicine_code": "MED-ASP",
            "notes": "Given with water",
        },
    )
    assert dose.status_code == 201, dose.text
    assert dose.json()["scan_verified"] is True

    # Patient sees only own prescriptions
    own_rx = await client.get("/api/v1/prescriptions", headers=patient_headers)
    assert own_rx.status_code == 200
    assert len(own_rx.json()) >= 1


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_postgres_concurrent_dispense_never_negative(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Concurrent stock deduction test guarded by Postgres FOR UPDATE row locks."""
    if not settings.TEST_DATABASE_URL.startswith("postgresql"):
        pytest.skip("Postgres-only concurrency test skipped on SQLite")

    pharmacist = await auth_headers_for("pharmacist")
    med = (
        await client.post(
            "/api/v1/inventory/medicines",
            headers=pharmacist,
            json={"code": "MED-CONC", "name": "ConcMed", "generic_name": "Conc", "unit_price": "10.00"},
        )
    ).json()
    po = (
        await client.post(
            "/api/v1/inventory/purchase-orders",
            headers=pharmacist,
            json={"supplier_name": "ConcSup", "items": [{"medicine_id": med["id"], "quantity": 5, "unit_cost": "5.00"}]},
        )
    ).json()
    await client.post(
        f"/api/v1/inventory/purchase-orders/{po['id']}/receive",
        headers=pharmacist,
        json={
            "items": [
                {
                    "medicine_id": med["id"],
                    "batch_number": "CONC-B1",
                    "expiry_date": (date.today() + timedelta(days=90)).isoformat(),
                    "quantity": 5,
                    "cost_price": "5.00",
                }
            ]
        },
    )

    results = await asyncio.gather(
        client.post("/api/v1/pharmacy/walk-in-sales", headers=pharmacist, json={"items": [{"medicine_id": med["id"], "quantity": 4}]}),
        client.post("/api/v1/pharmacy/walk-in-sales", headers=pharmacist, json={"items": [{"medicine_id": med["id"], "quantity": 4}]}),
    )
    codes = sorted(r.status_code for r in results)
    assert codes == [201, 409]