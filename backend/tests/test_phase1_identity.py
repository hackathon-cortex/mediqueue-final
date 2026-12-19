"""Phase 1 Patient Identity tests: daily IST PAT/REG/TMP IDs, shared phone, renewals, aliases, and temporary merges."""

import asyncio
import re
import uuid
from datetime import timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import get_active_session_factory, ist_today, utc_now
from app.core.ids import next_daily_business_id
from app.modules.lab.models import LabOrder
from app.modules.patients.models import Patient, PatientRegistration
from app.modules.prescriptions.models import Prescription


@pytest.mark.asyncio
async def test_daily_ist_ids_and_concurrent_uniqueness(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify PAT-YYMMDD-0001 and REG-YYMMDD-0001 IST format and uniqueness under concurrent allocation."""
    front_desk = await auth_headers_for("front_desk")
    yymmdd = ist_today().strftime("%y%m%d")

    res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "9811111111", "full_name": "Asha Patel", "gender": "female"},
    )
    assert res.status_code == 201
    p = res.json()
    assert re.fullmatch(rf"PAT-{yymmdd}-\d{{4}}", p["patient_code"])
    assert re.fullmatch(rf"REG-{yymmdd}-\d{{4}}", p["registration_number"])
    assert p["registration_status"] == "active"
    assert p["registration_issued_at"] is not None
    assert p["registration_expires_at"] is not None

    # Concurrent ID allocations via independent sessions produce distinct daily IDs
    session_factory = get_active_session_factory()

    async def _alloc(prefix: str) -> str:
        async with session_factory() as sess:
            code = await next_daily_business_id(sess, prefix)
            await sess.commit()
            return code

    # Sequential batch + parallel check across distinct prefixes / sessions
    pat_codes = await asyncio.gather(*[_alloc("PAT") for _ in range(5)])
    reg_codes = await asyncio.gather(*[_alloc("REG") for _ in range(5)])
    assert len(set(pat_codes)) == 5
    assert len(set(reg_codes)) == 5
    for code in pat_codes:
        assert code.startswith(f"PAT-{yymmdd}-")
    for code in reg_codes:
        assert code.startswith(f"REG-{yymmdd}-")


@pytest.mark.asyncio
async def test_shared_phone_family_members_and_urgent_patch_updates(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify phone is a shared search field decoupled from IDs, and phone/allergies/medicines update anytime."""
    front_desk = await auth_headers_for("front_desk")

    codes: list[str] = []
    ids: list[str] = []
    for idx, (name, gender) in enumerate(
        [("Meena Shah", "female"), ("Rohan Shah", "male"), ("Kavya Shah", "female")], start=1
    ):
        r = await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={
                "phone": "+919822222222",
                "family_suffix": "99",  # ignored deprecated field
                "full_name": name,
                "gender": gender,
                "age": 20 + idx * 5,
            },
        )
        assert r.status_code == 201
        body = r.json()
        assert body["family_suffix"] is None
        assert body["family_code"] is None
        assert "9822222222" not in body["patient_code"]
        codes.append(body["patient_code"])
        ids.append(body["id"])

    assert len(set(codes)) == 3

    search = await client.get("/api/v1/patients?q=9822222222", headers=front_desk)
    assert search.status_code == 200
    assert len(search.json()) == 3

    # Urgent update to phone, allergies, and current medicines at any time via PATCH
    patch = await client.patch(
        f"/api/v1/patients/{ids[0]}",
        headers=front_desk,
        json={
            "phone": "9833333333",
            "allergies": [{"substance": "Sulfa", "reaction": "Hives", "severity": "severe"}],
            "current_medicines": [{"name": "Metformin", "dose": "500mg", "frequency": "BD"}],
        },
    )
    assert patch.status_code == 200
    patched = patch.json()
    assert patched["phone"] == "+919833333333"
    assert patched["allergies"][0]["substance"] == "Sulfa"
    assert patched["current_medicines"][0]["name"] == "Metformin"


@pytest.mark.asyncio
async def test_registration_expiry_blocks_opd_until_renewed_preserving_history(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify configurable 6-month expiry blocks non-emergency booking/check-in until renewed."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    nurse = await auth_headers_for("opd_nurse")
    yymmdd = ist_today().strftime("%y%m%d")

    # Configure validity period (12 months via admin setting, then verify issued expiry window)
    setting_res = await client.put(
        "/api/v1/settings",
        headers=admin,
        json={
            "key": "registration_validity_months",
            "category": "registration",
            "value_json": {"months": 12},
            "threshold_status": "APPROVED",
        },
    )
    assert setting_res.status_code == 200

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    p_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={
            "phone": "+919844444444",
            "full_name": "Vikram Desai",
            "gender": "male",
            "age": 48,
            "address": "Satellite, Ahmedabad",
        },
    )
    assert p_res.status_code == 201
    p_data = p_res.json()
    pid = p_data["id"]
    orig_reg = p_data["registration_number"]
    assert orig_reg == f"REG-{yymmdd}-0001"

    # Verify configurable 12-month expiry was applied (~365 days)
    patient_row = await db_session.get(Patient, uuid.UUID(pid))
    assert patient_row is not None
    assert patient_row.registration_expires_at is not None
    assert patient_row.registration_issued_at is not None
    issued_aware = patient_row.registration_issued_at
    expires_aware = patient_row.registration_expires_at
    delta_days = (expires_aware - issued_aware).days
    assert 360 <= delta_days <= 367

    # Create an active visit + vital before expiry so we verify history stays on same patient_id
    book_ok = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": pid, "doctor_id": doc_id, "booking_mode": "walk_in"},
    )
    assert book_ok.status_code == 201
    visit_id = book_ok.json()["visit"]["id"]

    vitals_res = await client.post(
        f"/api/v1/visits/{visit_id}/vitals",
        headers=nurse,
        json={
            "bp_systolic": 122,
            "bp_diastolic": 80,
            "pulse_bpm": 76,
            "temperature_c": "36.8",
            "spo2_pct": 98,
        },
    )
    assert vitals_res.status_code == 201

    # Also book a future held appointment before expiry so we can verify check-in blocks once expired
    pre_book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": pid, "doctor_id": doc_id, "booking_mode": "online"},
    )
    assert pre_book.status_code == 201
    pre_visit_id = pre_book.json()["visit"]["id"]

    # Force registration expiry
    patient_row.registration_expires_at = utc_now() - timedelta(days=1)
    await db_session.commit()

    fetched = await client.get(f"/api/v1/patients/{pid}", headers=front_desk)
    assert fetched.status_code == 200
    assert fetched.json()["registration_status"] == "expired"

    # Non-emergency booking is blocked with 409
    blocked_book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": pid, "doctor_id": doc_id, "booking_mode": "walk_in"},
    )
    assert blocked_book.status_code == 409
    assert "expired" in blocked_book.json()["detail"].lower()

    # Non-emergency check-in is also blocked with 409
    blocked_checkin = await client.post(
        f"/api/v1/visits/{pre_visit_id}/check-in",
        headers=front_desk,
    )
    assert blocked_checkin.status_code == 409

    # Emergency bypass still succeeds even with expired registration
    emerg_ok = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": pid, "booking_mode": "emergency", "urgency": "critical"},
    )
    assert emerg_ok.status_code == 201

    # Renew registration with reconfirmed fields -> new REG-YYMMDD-0002, same patient_id
    renew_res = await client.post(
        f"/api/v1/patients/{pid}/renew",
        headers=front_desk,
        json={
            "phone": "9844444499",
            "address": "Prahlad Nagar, Ahmedabad",
            "allergies": [{"substance": "Aspirin", "reaction": "Bronchospasm", "severity": "severe"}],
            "chronic_conditions": ["Asthma"],
            "current_medicines": [{"name": "Budesonide", "dose": "200mcg", "frequency": "BD"}],
            "notes": "Annual reconfirmation completed",
        },
    )
    assert renew_res.status_code == 200
    renewed = renew_res.json()
    assert renewed["id"] == pid
    assert renewed["patient_code"] == p_data["patient_code"]
    assert renewed["registration_number"] == f"REG-{yymmdd}-0002"
    assert renewed["registration_number"] != orig_reg
    assert renewed["registration_status"] == "active"
    assert renewed["phone"] == "+919844444499"
    assert renewed["address"] == "Prahlad Nagar, Ahmedabad"
    assert renewed["last_reconfirmed_at"] is not None

    # Prior PatientRegistration marked expired/renewed, new active row created
    reg_rows = (
        await db_session.execute(
            select(PatientRegistration)
            .where(PatientRegistration.patient_id == uuid.UUID(pid))
            .order_by(PatientRegistration.created_at.asc())
        )
    ).scalars().all()
    assert len(reg_rows) == 2
    assert reg_rows[0].status in ("expired", "renewed")
    assert reg_rows[1].status == "active"
    assert reg_rows[1].reconfirmed_fields["phone"] == "+919844444499"

    # Now non-emergency check-in and booking succeed again, and medical history is intact
    checkin_ok = await client.post(
        f"/api/v1/visits/{pre_visit_id}/check-in",
        headers=front_desk,
    )
    assert checkin_ok.status_code == 200

    hist = await client.get(f"/api/v1/patients/{pid}/history", headers=doctor)
    assert hist.status_code == 200
    assert len(hist.json()["vitals"]) == 1
    assert len(hist.json()["visits"]) >= 3


@pytest.mark.asyncio
async def test_patient_alias_linking_and_search_without_moving_data(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify legacy alias attachment allows search without moving any clinical records."""
    front_desk = await auth_headers_for("front_desk")

    p_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "+919855555555", "full_name": "Neha Joshi", "gender": "female"},
    )
    assert p_res.status_code == 201
    pid = p_res.json()["id"]

    alias_res = await client.post(
        f"/api/v1/patients/{pid}/aliases",
        headers=front_desk,
        json={"alias_code": "PAT-000001", "alias_type": "legacy_pat", "notes": "Paper chart ID"},
    )
    assert alias_res.status_code == 201
    assert "PAT-000001" in alias_res.json()["aliases"]

    # Duplicate alias returns 409
    dup_alias = await client.post(
        f"/api/v1/patients/{pid}/aliases",
        headers=front_desk,
        json={"alias_code": "PAT-000001", "alias_type": "legacy_pat"},
    )
    assert dup_alias.status_code == 409

    # Search via q=PAT-000001 locates the patient with aliases hydrated
    found = await client.get("/api/v1/patients?q=PAT-000001", headers=front_desk)
    assert found.status_code == 200
    results = found.json()
    assert len(results) == 1
    assert results[0]["id"] == pid
    assert "PAT-000001" in results[0]["aliases"]


@pytest.mark.asyncio
async def test_temporary_emergency_patient_inline_booking_and_merge(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify temporary TMP- creation, inline emergency intake, full merge relinking, audit, and RBAC."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    nurse = await auth_headers_for("opd_nurse")
    lab_staff = await auth_headers_for("lab_staff")
    billing = await auth_headers_for("billing")
    admin = await auth_headers_for("admin")
    yymmdd = ist_today().strftime("%y%m%d")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    # 1. Direct temporary patient endpoint
    tmp_direct = await client.post(
        "/api/v1/patients/temporary",
        headers=front_desk,
        json={"full_name": "Unidentified Male ER-1", "gender": "male", "age": 35},
    )
    assert tmp_direct.status_code == 201
    assert tmp_direct.json()["patient_code"] == f"TMP-{yymmdd}-0001"
    assert tmp_direct.json()["is_temporary"] is True
    assert tmp_direct.json()["registration_number"] is None
    assert tmp_direct.json()["registration_status"] == "temporary"

    # Non-emergency booking without patient_id is rejected
    non_emerg_missing = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"doctor_id": doc_id, "booking_mode": "walk_in"},
    )
    assert non_emerg_missing.status_code == 422

    # 2. Inline emergency booking without prior patient_id or payment
    emerg_book = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={
            "doctor_id": doc_id,
            "booking_mode": "emergency",
            "urgency": "critical",
            "chief_complaint": "RTA unconscious",
            "quick_emergency_patient": {
                "full_name": "Unknown Trauma Patient",
                "gender": "male",
                "age": 40,
            },
        },
    )
    assert emerg_book.status_code == 201
    emerg_body = emerg_book.json()
    temp_pid = emerg_body["visit"]["patient_id"]
    visit_id = emerg_body["visit"]["id"]
    assert emerg_body["visit"]["visit_type"] == "EMERGENCY"
    assert emerg_body["appointment"]["payment_verified"] is False

    temp_pat_res = await client.get(f"/api/v1/patients/{temp_pid}", headers=front_desk)
    assert temp_pat_res.status_code == 200
    temp_code = temp_pat_res.json()["patient_code"]
    assert temp_code == f"TMP-{yymmdd}-0002"
    assert temp_pat_res.json()["is_temporary"] is True

    # 3. Record clinical, prescription, lab, and billing records on temporary patient
    assert (
        await client.post(
            f"/api/v1/visits/{visit_id}/vitals",
            headers=nurse,
            json={
                "bp_systolic": 84,
                "bp_diastolic": 54,
                "pulse_bpm": 128,
                "temperature_c": "37.2",
                "spo2_pct": 89,
            },
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/consultations",
            headers=doctor,
            json={"visit_id": visit_id, "diagnosis": "Polytrauma / Shock", "disposition": "completed"},
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/prescriptions",
            headers=doctor,
            json={
                "visit_id": visit_id,
                "items": [
                    {
                        "medicine_name": "Paracetamol 500mg",
                        "dose": "500mg",
                        "frequency": "TID",
                        "duration_days": 3,
                        "quantity_prescribed": 9,
                    }
                ],
            },
        )
    ).status_code == 201

    assert (
        await client.post(
            "/api/v1/lab/orders",
            headers=doctor,
            json={"visit_id": visit_id, "priority": "STAT", "test_codes": ["LAB-RFT"]},
        )
    ).status_code == 201

    bills_res = await client.get(f"/api/v1/bills?visit_id={visit_id}", headers=billing)
    assert bills_res.status_code == 200
    bill_id = bills_res.json()[0]["id"]

    assert (
        await client.post(
            f"/api/v1/bills/{bill_id}/items",
            headers=billing,
            json={
                "source": "procedure",
                "description": "Emergency Trauma Resuscitation",
                "quantity": "1",
                "unit_price": "1500.00",
                "tax_percent": "0.00",
            },
        )
    ).status_code == 201

    # 4. Create permanent canonical patient (identity later confirmed)
    target_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "+919866666666", "full_name": "Sureshbhai Chauhan", "gender": "male", "age": 40},
    )
    assert target_res.status_code == 201
    target_id = target_res.json()["id"]
    target_code = target_res.json()["patient_code"]

    # Permission-denied check for non-merge roles (doctor, nurse, lab_staff)
    for denied_headers in (doctor, nurse, lab_staff):
        denied = await client.post(
            "/api/v1/patients/merge",
            headers=denied_headers,
            json={
                "source_patient_id": temp_pid,
                "target_patient_id": target_id,
                "reason": "Unauthorized merge attempt",
            },
        )
        assert denied.status_code == 403

    # 5. Merge temporary patient into canonical target
    merge_res = await client.post(
        "/api/v1/patients/merge",
        headers=front_desk,
        json={
            "source_patient_id": temp_pid,
            "target_patient_id": target_id,
            "reason": "Family arrived and verified Aadhaar identity",
        },
    )
    assert merge_res.status_code == 200
    m = merge_res.json()
    assert m["source_patient_id"] == temp_pid
    assert m["target_patient_id"] == target_id
    assert m["source_code"] == temp_code
    assert m["target_code"] == target_code
    assert m["relinked_counts"]["visits"] == 1
    assert m["relinked_counts"]["appointments"] == 1
    assert m["relinked_counts"]["vitals"] == 1
    assert m["relinked_counts"]["consultations"] == 1
    assert m["relinked_counts"]["prescriptions"] == 1
    assert m["relinked_counts"]["lab_orders"] == 1
    assert m["relinked_counts"]["bills"] >= 1
    assert m["relinked_counts"]["bill_items"] >= 1

    # Source temporary patient is archived & inaccessible directly, and cannot be merged again
    assert (await client.get(f"/api/v1/patients/{temp_pid}", headers=front_desk)).status_code == 404
    remerge = await client.post(
        "/api/v1/patients/merge",
        headers=front_desk,
        json={
            "source_patient_id": temp_pid,
            "target_patient_id": target_id,
            "reason": "Duplicate merge attempt",
        },
    )
    assert remerge.status_code == 409

    # Searching by old TMP- code returns the canonical target patient with TMP- in aliases
    alias_search = await client.get(f"/api/v1/patients?q={temp_code}", headers=front_desk)
    assert alias_search.status_code == 200
    assert len(alias_search.json()) == 1
    assert alias_search.json()[0]["id"] == target_id
    assert temp_code in alias_search.json()[0]["aliases"]

    # History & billing preserved under target patient
    hist = await client.get(f"/api/v1/patients/{target_id}/history", headers=doctor)
    assert hist.status_code == 200
    assert len(hist.json()["visits"]) == 1
    assert len(hist.json()["vitals"]) == 1
    assert len(hist.json()["prescriptions"]) == 1

    bill = await client.get(f"/api/v1/bills/{bill_id}", headers=billing)
    assert bill.status_code == 200
    assert bill.json()["bill"]["patient_id"] == target_id

    # Verify DB records have target_id & target_code
    rx_row = (
        await db_session.execute(select(Prescription).where(Prescription.visit_id == uuid.UUID(visit_id)))
    ).scalar_one()
    assert rx_row.patient_id == uuid.UUID(target_id)
    assert rx_row.patient_code == target_code

    lab_row = (
        await db_session.execute(select(LabOrder).where(LabOrder.visit_id == uuid.UUID(visit_id)))
    ).scalar_one()
    assert lab_row.patient_id == uuid.UUID(target_id)
    assert lab_row.patient_code == target_code

    # Audit log recorded for patient_merge
    audit_res = await client.get(
        f"/api/v1/audit-logs?entity_type=patient_merge&entity_id={m['id']}",
        headers=admin,
    )
    assert audit_res.status_code == 200
    assert any(a["action"] == "merge" for a in audit_res.json())
