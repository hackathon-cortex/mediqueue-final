"""Phase 2 tests: queue starvation prevention, wrong-assignment return, and doctor referrals."""

from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace

import pytest
from httpx import AsyncClient

from app.modules.appointments.service import _compute_effective_priority

NOW = datetime(2027, 3, 29, 12, 0, tzinfo=timezone.utc)


def _utc(value: str) -> datetime:
    """Parse an ISO timestamp, treating naive values (SQLite) as UTC."""
    parsed = datetime.fromisoformat(value)
    return parsed if parsed.tzinfo else parsed.replace(tzinfo=timezone.utc)


def _token(rank: int, waited_minutes: int) -> SimpleNamespace:
    started = NOW - timedelta(minutes=waited_minutes)
    return SimpleNamespace(priority_rank=rank, wait_started_at=started, created_at=started)


def test_critical_is_never_changed_by_ageing() -> None:
    """Critical (rank 0) always stays first, however long others wait."""
    eff, _, boosted, _ = _compute_effective_priority(_token(0, 500), now=NOW, aging_step=20, max_boost=2)
    assert eff == 0
    assert boosted is False


def test_waiting_patient_gains_priority_with_time() -> None:
    """A routine patient moves up one rank per aging step, capped by max_boost."""
    base = 3
    fresh, _, fresh_boost, _ = _compute_effective_priority(_token(base, 5), now=NOW, aging_step=20, max_boost=2)
    one_step, _, _, _ = _compute_effective_priority(_token(base, 25), now=NOW, aging_step=20, max_boost=2)
    capped, wait, capped_boost, _ = _compute_effective_priority(_token(base, 500), now=NOW, aging_step=20, max_boost=2)

    assert fresh == base and fresh_boost is False
    assert one_step == base - 1
    assert capped == base - 2 and capped_boost is True
    assert wait == 500


def test_ageing_never_reaches_critical_rank() -> None:
    """Even with a huge boost, aged patients stay behind critical (rank >= 1)."""
    eff, _, _, _ = _compute_effective_priority(_token(2, 10_000), now=NOW, aging_step=1, max_boost=50)
    assert eff >= 1


def test_ageing_disabled_when_step_is_zero() -> None:
    """A step of 0 disables ageing safely (no division by zero)."""
    eff, _, boosted, _ = _compute_effective_priority(_token(3, 999), now=NOW, aging_step=0, max_boost=5)
    assert eff == 3 and boosted is False


async def _book_and_check_in(
    client: AsyncClient, front_desk: dict[str, str], doctor_id: str, phone: str, name: str, slot_index: int
) -> dict:
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": phone, "full_name": name, "gender": "male"},
        )
    ).json()
    slots = (
        await client.get(
            f"/api/v1/doctors/{doctor_id}/slots?date={date.today().isoformat()}", headers=front_desk
        )
    ).json()
    booked = await client.post(
        "/api/v1/appointments",
        headers=front_desk,
        json={"patient_id": patient["id"], "doctor_id": doctor_id, "slot_id": slots[slot_index]["id"]},
    )
    assert booked.status_code == 201, booked.text
    visit_id = booked.json()["visit"]["id"]
    checked = await client.post(f"/api/v1/visits/{visit_id}/check-in", headers=front_desk)
    assert checked.status_code == 200, checked.text
    return {"visit_id": visit_id, "token": checked.json()["token"], "patient": patient}


async def _second_doctor(client: AsyncClient, admin: dict[str, str]) -> str:
    res = await client.post(
        "/api/v1/staff",
        headers=admin,
        json={
            "full_name": "Dr. Referral Target",
            "role_name": "doctor",
            "department": "General Medicine",
            "specialization": "Internal Medicine",
            "phone": "+919844444441",
        },
    )
    assert res.status_code == 201, res.text
    return res.json()["id"]


@pytest.mark.asyncio
async def test_return_wrong_assignment_keeps_waiting_time(client: AsyncClient, auth_headers_for) -> None:
    """Returning a patient to another doctor keeps their original wait start and records the reason."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")

    doc1_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    doc2_id = await _second_doctor(client, admin)

    entry = await _book_and_check_in(client, front_desk, doc1_id, "+919855000001", "Wrong Doctor Patient", 0)
    old_token = entry["token"]
    assert old_token is not None

    res = await client.post(
        f"/api/v1/queue/{old_token['id']}/return",
        headers=doctor,
        json={"reason": "Needs a different specialty", "target_doctor_id": doc2_id},
    )
    assert res.status_code == 200, res.text
    new_token = res.json()
    assert new_token["doctor_id"] == doc2_id
    assert new_token["returned_reason"] == "Needs a different specialty"
    assert new_token["returned_from_doctor_id"] == doc1_id
    assert new_token["id"] != old_token["id"]

    # Waiting time carried over: the new token did not restart the clock.
    assert new_token["wait_started_at"] is not None
    old_started = old_token.get("wait_started_at") or old_token.get("created_at")
    if old_started:
        assert _utc(new_token["wait_started_at"]) == _utc(old_started)

    # Same visit, no duplicate visit created.
    assert new_token["visit_id"] == entry["visit_id"]

    old_queue = (await client.get(f"/api/v1/queue?doctor={doc1_id}", headers=doctor)).json()["items"]
    assert all(item["id"] != old_token["id"] for item in old_queue)
    new_queue = (await client.get(f"/api/v1/queue?doctor={doc2_id}", headers=doctor)).json()["items"]
    assert any(item["id"] == new_token["id"] for item in new_queue)


@pytest.mark.asyncio
async def test_return_requires_reason(client: AsyncClient, auth_headers_for) -> None:
    """A return without a reason is rejected."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc1_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    entry = await _book_and_check_in(client, front_desk, doc1_id, "+919855000002", "No Reason Patient", 0)

    res = await client.post(
        f"/api/v1/queue/{entry['token']['id']}/return",
        headers=doctor,
        json={"reason": ""},
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_referral_keeps_visit_and_issues_new_token(client: AsyncClient, auth_headers_for) -> None:
    """A referral keeps the Visit ID, records who/why, and gives the patient a new token."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    patient_headers = await auth_headers_for("patient")

    doc1_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    doc2_id = await _second_doctor(client, admin)
    entry = await _book_and_check_in(client, front_desk, doc1_id, "+919855000003", "Referred Patient", 0)

    # Patients cannot refer themselves.
    denied = await client.post(
        f"/api/v1/visits/{entry['visit_id']}/refer",
        headers=patient_headers,
        json={"to_doctor_id": doc2_id, "reason": "I want another doctor"},
    )
    assert denied.status_code == 403

    res = await client.post(
        f"/api/v1/visits/{entry['visit_id']}/refer",
        headers=doctor,
        json={"to_doctor_id": doc2_id, "reason": "Needs specialist opinion", "urgency": "urgent"},
    )
    assert res.status_code == 201, res.text
    body = res.json()
    assert body["referral"]["visit_id"] == entry["visit_id"]
    assert body["referral"]["to_doctor_id"] == doc2_id
    assert body["referral"]["from_doctor_id"] == doc1_id
    assert body["referral"]["urgency"] == "urgent"
    assert body["token"]["visit_id"] == entry["visit_id"]
    assert body["token"]["doctor_id"] == doc2_id
    assert body["token"]["referral_id"] == body["referral"]["id"]

    # The old doctor's queue no longer lists the patient.
    old_queue = (await client.get(f"/api/v1/queue?doctor={doc1_id}", headers=doctor)).json()["items"]
    assert all(item["visit_id"] != entry["visit_id"] for item in old_queue)


@pytest.mark.asyncio
async def test_referral_rejects_invalid_urgency(client: AsyncClient, auth_headers_for) -> None:
    """Only routine, urgent or critical urgency values are accepted."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc1_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    doc2_id = await _second_doctor(client, admin)
    entry = await _book_and_check_in(client, front_desk, doc1_id, "+919855000004", "Bad Urgency", 0)

    res = await client.post(
        f"/api/v1/visits/{entry['visit_id']}/refer",
        headers=doctor,
        json={"to_doctor_id": doc2_id, "reason": "Specialist needed", "urgency": "whenever"},
    )
    assert res.status_code == 422


@pytest.mark.asyncio
async def test_queue_starvation_end_to_end_aging_and_critical_first(
    client: AsyncClient, db_session, auth_headers_for
) -> None:
    """Routine patients gain priority over time without ever overtaking critical patients."""
    import uuid
    from datetime import timedelta

    from sqlalchemy import select

    from app.core.db import utc_now
    from app.modules.appointments.models import QueueToken

    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]

    cfg_res = await client.put(
        "/api/v1/settings/operational",
        headers=admin,
        json={"queue_aging_config": {"aging_step_minutes": 15, "max_boost": 2, "avg_consult_minutes": 12}},
    )
    assert cfg_res.status_code == 200

    # 1. Routine patient who has waited 45 minutes (rank 3 -> boosted by 2 -> effective rank 1)
    p_routine = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855000010", "full_name": "Aged Routine", "gender": "female"},
        )
    ).json()
    b_routine = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p_routine["id"], "doctor_id": doc_id, "booking_mode": "walk_in", "urgency": "routine"},
        )
    ).json()
    tok_routine_id = b_routine["token"]["id"]

    # Backdate wait_started_at in DB by 45 minutes
    tok_row = (
        await db_session.execute(select(QueueToken).where(QueueToken.id == uuid.UUID(tok_routine_id)))
    ).scalar_one()
    tok_row.wait_started_at = utc_now() - timedelta(minutes=45)
    await db_session.commit()

    # 2. Fresh urgent patient (rank 2, waited ~0m)
    p_urgent = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855000011", "full_name": "Fresh Urgent", "gender": "male"},
        )
    ).json()
    b_urgent = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p_urgent["id"], "doctor_id": doc_id, "booking_mode": "walk_in", "urgency": "urgent"},
        )
    ).json()

    # 3. Critical patient arriving last (rank 0)
    p_crit = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919855000012", "full_name": "Critical Emergency", "gender": "male"},
        )
    ).json()
    b_crit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": p_crit["id"], "doctor_id": doc_id, "booking_mode": "emergency", "urgency": "critical"},
        )
    ).json()

    q = (await client.get(f"/api/v1/queue?doctor={doc_id}", headers=doctor)).json()["items"]
    ordered_visits = [item["visit_id"] for item in q]
    assert ordered_visits[:3] == [
        b_crit["visit"]["id"],
        b_routine["visit"]["id"],
        b_urgent["visit"]["id"],
    ]
    routine_item = next(i for i in q if i["visit_id"] == b_routine["visit"]["id"])
    assert routine_item["starvation_boosted"] is True
    assert routine_item["effective_priority_rank"] == 1

    # Calling next patient calls critical first, then aged routine
    n1 = (await client.post(f"/api/v1/doctors/{doc_id}/next-patient", headers=doctor)).json()
    assert n1["visit_id"] == b_crit["visit"]["id"]
    n2 = (await client.post(f"/api/v1/doctors/{doc_id}/next-patient", headers=doctor)).json()
    assert n2["visit_id"] == b_routine["visit"]["id"]