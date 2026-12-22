"""M3 Patients tests: daily PAT-/REG- registration, shared phone search, update, history, self-only access."""

import pytest
from httpx import AsyncClient

from app.core.db import ist_today


@pytest.mark.asyncio
async def test_patient_registration_family_suffix_and_search(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify phone registration generates daily PAT-/REG- IDs, shares phone without coupling, and supports search."""
    front_desk = await auth_headers_for("front_desk")
    housekeeping = await auth_headers_for("housekeeping")
    yymmdd = ist_today().strftime("%y%m%d")

    denied_create = await client.post(
        "/api/v1/patients",
        headers=housekeeping,
        json={"phone": "+919800000014", "full_name": "Blocked Patient"},
    )
    assert denied_create.status_code == 403

    p1_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={
            "phone": "9800000014",
            "full_name": "Rajesh Kumar",
            "age": 42,
            "gender": "male",
            "address": "Navrangpura, Ahmedabad",
            "allergies": [{"substance": "Penicillin", "reaction": "Rash", "severity": "severe"}],
            "chronic_conditions": ["Hypertension"],
            "current_medicines": [{"name": "Amlodipine", "dose": "5mg", "frequency": "OD"}],
        },
    )
    assert p1_res.status_code == 201
    p1 = p1_res.json()
    assert p1["patient_code"] == f"PAT-{yymmdd}-0001"
    assert p1["registration_number"] == f"REG-{yymmdd}-0001"
    assert p1["registration_status"] == "active"
    assert p1["phone"] == "+919800000014"
    assert p1["family_suffix"] is None
    assert p1["family_code"] is None

    p2_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={
            "phone": "+919800000014",
            "full_name": "Sunita Kumar",
            "age": 38,
            "gender": "female",
        },
    )
    assert p2_res.status_code == 201
    p2 = p2_res.json()
    assert p2["patient_code"] == f"PAT-{yymmdd}-0002"
    assert p2["registration_number"] == f"REG-{yymmdd}-0002"
    assert p2["family_suffix"] is None
    assert p2["family_code"] is None

    denied_search = await client.get("/api/v1/patients?phone=9800000014", headers=housekeeping)
    assert denied_search.status_code == 403

    by_phone = await client.get("/api/v1/patients?phone=9800000014", headers=front_desk)
    assert by_phone.status_code == 200
    assert len(by_phone.json()) == 2

    by_id = await client.get(f"/api/v1/patients?patient_code=PAT-{yymmdd}-0002", headers=front_desk)
    assert by_id.status_code == 200
    assert by_id.json()[0]["full_name"] == "Sunita Kumar"

    by_name = await client.get("/api/v1/patients?name=Rajesh", headers=front_desk)
    assert by_name.status_code == 200
    assert len(by_name.json()) == 1


@pytest.mark.asyncio
async def test_patient_self_only_access_patch_and_history_audit(
    client: AsyncClient,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify patients read only own data, staff can update, and history reads write audit logs."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    admin = await auth_headers_for("admin")
    housekeeping = await auth_headers_for("housekeeping")

    own_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "+919800000014", "full_name": "Rajesh Kumar", "gender": "male"},
    )
    assert own_res.status_code == 201
    own_id = own_res.json()["id"]

    other_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "+919877777777", "full_name": "Other Patient", "gender": "female"},
    )
    assert other_res.status_code == 201
    other_id = other_res.json()["id"]

    patient_headers = await auth_headers_for("patient")
    await claim_patient_for(patient_headers, own_res.json()["patient_code"], "+919800000014")

    search_own = await client.get("/api/v1/patients", headers=patient_headers)
    assert search_own.status_code == 200
    returned_ids = [item["id"] for item in search_own.json()]
    assert own_id in returned_ids
    assert other_id not in returned_ids

    assert (await client.get(f"/api/v1/patients/{own_id}", headers=patient_headers)).status_code == 200
    assert (await client.get(f"/api/v1/patients/{other_id}", headers=patient_headers)).status_code == 403
    assert (await client.get(f"/api/v1/patients/{other_id}/history", headers=patient_headers)).status_code == 403
    assert (await client.get(f"/api/v1/patients/{own_id}/history", headers=housekeeping)).status_code == 403

    hist_res = await client.get(f"/api/v1/patients/{own_id}/history", headers=doctor)
    assert hist_res.status_code == 200
    assert hist_res.json()["patient"]["id"] == own_id

    assert (
        await client.patch(
            f"/api/v1/patients/{other_id}",
            headers=patient_headers,
            json={"address": "Tampered"},
        )
    ).status_code == 403

    patch_res = await client.patch(
        f"/api/v1/patients/{own_id}",
        headers=front_desk,
        json={"blood_group": "B+", "chronic_conditions": ["Hypertension", "Diabetes"]},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["blood_group"] == "B+"

    audit_res = await client.get(
        f"/api/v1/audit-logs?entity_type=patient_history&entity_id={own_id}",
        headers=admin,
    )
    assert audit_res.status_code == 200
    assert any(a["action"] == "read" for a in audit_res.json())
