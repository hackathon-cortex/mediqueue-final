"""M8 AI Triage tests: multilingual en/hi/gu assessment, mandatory override reason, emergency path."""

import pytest
from httpx import AsyncClient


@pytest.mark.asyncio
async def test_ai_triage_multilingual_override_and_emergency(
    client: AsyncClient,
    auth_headers_for,
    claim_patient_for,
) -> None:
    """Verify en/hi/gu triage suggestions, RBAC, mandatory override reason, and emergency trigger."""
    front_desk = await auth_headers_for("front_desk")
    opd_nurse = await auth_headers_for("opd_nurse")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919800000014", "full_name": "Triage Patient", "age": 55, "gender": "male"},
        )
    ).json()
    await claim_patient_for(patient_headers, patient["patient_code"], "+919800000014")

    # Permission denied
    assert (
        await client.post(
            "/api/v1/ai/triage",
            headers=housekeeping,
            json={"patient_id": patient["id"], "symptoms": ["fever"]},
        )
    ).status_code == 403

    # English routine
    t_en = await client.post(
        "/api/v1/ai/triage",
        headers=patient_headers,
        json={"patient_id": patient["id"], "symptoms": ["fever", "cough"]},
    )
    assert t_en.status_code == 201
    assert t_en.json()["suggested_urgency"] == "routine"
    assert t_en.json()["model_version"] == "triage-rule-v1"
    assert t_en.json()["human_decision"] == "pending"

    # Patient cannot override AI triage (staff only)
    assert (
        await client.patch(
            f"/api/v1/triage/{t_en.json()['id']}/override",
            headers=patient_headers,
            json={"action": "override", "final_urgency": "urgent", "reason": "Self"},
        )
    ).status_code == 403

    # Override without reason rejected with 400
    assert (
        await client.patch(
            f"/api/v1/triage/{t_en.json()['id']}/override",
            headers=opd_nurse,
            json={"action": "override", "final_urgency": "urgent"},
        )
    ).status_code == 400

    # Valid override with mandatory reason
    ov = await client.patch(
        f"/api/v1/triage/{t_en.json()['id']}/override",
        headers=opd_nurse,
        json={
            "action": "override",
            "final_urgency": "urgent",
            "final_specialty": "Internal Medicine",
            "reason": "Patient looks dehydrated on arrival",
        },
    )
    assert ov.status_code == 200
    assert ov.json()["human_decision"] == "overridden"
    assert ov.json()["final_urgency"] == "urgent"
    assert ov.json()["decided_by"] is not None

    # Hindi critical keyword triggers emergency recommendation (no automatic ER action until human confirms!)
    t_hi = await client.post(
        "/api/v1/ai/triage",
        headers=front_desk,
        json={"patient_id": patient["id"], "free_text": "सीने में दर्द और सांस नहीं आ रही"},
    )
    assert t_hi.status_code == 201
    assert t_hi.json()["suggested_urgency"] == "critical"
    assert t_hi.json()["emergency_triggered"] is False

    # Gujarati critical keyword
    t_gu = await client.post(
        "/api/v1/ai/triage",
        headers=front_desk,
        json={"patient_id": patient["id"], "free_text": "છાતીમાં દુખાવો છે"},
    )
    assert t_gu.status_code == 201
    assert t_gu.json()["suggested_urgency"] == "critical"

    # Human confirms critical + triggers emergency bypass
    conf_crit = await client.patch(
        f"/api/v1/triage/{t_gu.json()['id']}/override",
        headers=opd_nurse,
        json={"action": "confirm", "trigger_emergency": True},
    )
    assert conf_crit.status_code == 200
    assert conf_crit.json()["human_decision"] == "confirmed"
    assert conf_crit.json()["emergency_triggered"] is True
    assert conf_crit.json()["visit_id"] is not None
