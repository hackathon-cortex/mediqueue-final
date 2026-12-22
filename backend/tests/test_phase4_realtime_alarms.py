"""Phase 4 tests: silent-monitor alarm, no duplicate alarms, and WebSocket authentication."""

import asyncio
from datetime import date, timedelta

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.websockets import WebSocketDisconnect

from app.core.db import utc_now
from app.core.events import LocalWebSocketHub
from app.main import app
from app.modules.icu.models import IcuAlarm
from app.modules.icu.service import check_stale_monitors, ensure_icu_thresholds, run_icu_escalations
from tests.ws_helpers import asgi_ws_connect


async def _icu_patient_on_monitor(client: AsyncClient, auth_headers_for) -> dict:
    """Admit a patient to an ICU bed with a linked monitor and return the check-in result."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    bed_mgr = await auth_headers_for("bed_manager")

    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    icu_bed = (await client.get("/api/v1/beds/suggest?bed_type=icu", headers=bed_mgr)).json()[0]
    patient = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919877000001", "full_name": "Silent Monitor Patient", "gender": "male", "age": 70},
        )
    ).json()
    visit = (
        await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": patient["id"], "doctor_id": doc_id, "booking_mode": "walk_in"},
        )
    ).json()["visit"]
    adm = (
        await client.post(
            "/api/v1/admissions",
            headers=doctor,
            json={
                "visit_id": visit["id"],
                "requested_bed_type": "icu",
                "waiting_priority": "critical",
                "diagnosis": "Sepsis",
            },
        )
    ).json()
    reserved = await client.post(
        f"/api/v1/beds/{icu_bed['id']}/reserve", headers=bed_mgr, json={"admission_id": adm["id"]}
    )
    assert reserved.status_code == 200, reserved.text
    checked = await client.post(
        f"/api/v1/beds/{icu_bed['id']}/check-in",
        headers=bed_mgr,
        json={"admission_id": adm["id"], "monitor_id": "MON-TEST-01"},
    )
    assert checked.status_code == 200, checked.text
    return {"admission": adm, "bed": icu_bed}


@pytest.mark.asyncio
async def test_silent_monitor_raises_one_critical_alarm(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """A monitor that stops sending data triggers a critical alarm once, not repeatedly."""
    setup = await _icu_patient_on_monitor(client, auth_headers_for)

    # Right after check-in the monitor is not considered stale.
    assert await check_stale_monitors(db_session, now=utc_now()) == []

    later = utc_now() + timedelta(hours=1)
    created = await check_stale_monitors(db_session, now=later)
    await db_session.commit()
    assert len(created) == 1
    assert created[0].alarm_type == "monitor_offline"
    assert created[0].severity == "critical"
    assert created[0].bed_code == setup["bed"]["bed_code"]

    # Running the watchdog again must not pile up duplicate alarms for the same bed.
    again = await check_stale_monitors(db_session, now=later + timedelta(minutes=5))
    assert again == []
    rows = (
        (await db_session.execute(select(IcuAlarm).where(IcuAlarm.alarm_type == "monitor_offline")))
        .scalars()
        .all()
    )
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_fresh_reading_prevents_stale_alarm(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """A recent vital reading keeps the monitor healthy."""
    setup = await _icu_patient_on_monitor(client, auth_headers_for)
    icu_nurse = await auth_headers_for("icu_nurse")

    reading = await client.post(
        "/api/v1/icu/readings",
        headers=icu_nurse,
        json={
            "bed_id": setup["bed"]["id"],
            "source": "monitor",
            "hr_bpm": 80,
            "bp_sys": 120,
            "bp_dia": 80,
            "spo2_pct": 98,
            "resp_rate": 16,
            "temp_c": "36.8",
        },
    )
    assert reading.status_code in (200, 201), reading.text

    assert await check_stale_monitors(db_session, now=utc_now() + timedelta(seconds=5)) == []


@pytest.mark.asyncio
async def test_unanswered_alarm_escalates_repeats_and_triggers_fallback_once(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for
) -> None:
    """An alarm nobody answers climbs L1 -> L2, repeats, then fires the SMS/call fallback exactly once."""
    await _icu_patient_on_monitor(client, auth_headers_for)
    t0 = utc_now() + timedelta(hours=1)
    created = await check_stale_monitors(db_session, now=t0)
    await db_session.commit()
    alarm_id = created[0].id

    cfg = await ensure_icu_thresholds(db_session)
    step = max(1, int(cfg.escalation_seconds))
    repeat = max(1, int(cfg.escalation_repeat_seconds))
    needed = max(1, int(cfg.fallback_after_escalations))

    async def _alarm() -> IcuAlarm:
        db_session.expire_all()
        return (await db_session.execute(select(IcuAlarm).where(IcuAlarm.id == alarm_id))).scalar_one()

    # Before the window ends nothing happens.
    assert (await run_icu_escalations(db_session, now=t0 + timedelta(seconds=step - 1)))["escalated_l1"] == 0

    now = t0 + timedelta(seconds=step)
    assert (await run_icu_escalations(db_session, now=now))["escalated_l1"] == 1
    assert (await _alarm()).escalation_level == 1

    now += timedelta(seconds=step)
    assert (await run_icu_escalations(db_session, now=now))["escalated_l2"] == 1
    alarm = await _alarm()
    assert alarm.status == "escalated_l2"
    assert alarm.emergency_code == "CODE BLUE"
    assert alarm.fallback_dispatched_at is None

    # Keep repeating until the fallback threshold is reached.
    for _ in range(needed):
        now += timedelta(seconds=repeat)
        await run_icu_escalations(db_session, now=now)
    alarm = await _alarm()
    assert alarm.escalation_repeat_count >= needed
    assert alarm.fallback_dispatched_at is not None
    first_dispatch = alarm.fallback_dispatched_at

    # The fallback is sent only once, even if the alarm keeps being ignored.
    for _ in range(3):
        now += timedelta(seconds=repeat)
        await run_icu_escalations(db_session, now=now)
    assert (await _alarm()).fallback_dispatched_at == first_dispatch


@pytest.mark.asyncio
@pytest.mark.parametrize("path", ["/ws/slots", "/ws/alarms", "/ws/queue", "/ws/beds", "/ws/admin"])
async def test_websockets_reject_missing_token(path: str) -> None:
    """Every live channel refuses a connection that has no valid token."""
    with pytest.raises(WebSocketDisconnect) as exc_info:
        async with asgi_ws_connect(app, path):
            pass
    assert exc_info.value.code == 4401


@pytest.mark.asyncio
async def test_websockets_role_check_reconnect_reload_slots_and_queue_scoping(
    client: AsyncClient, db_session: AsyncSession, auth_headers_for, verify_phone_otp
) -> None:
    """Verify WS role checks, /ws/slots events, /ws/queue doctor/patient scoping, and ICU reconnect reload."""
    admin = await auth_headers_for("admin")
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    icu_nurse = await auth_headers_for("icu_nurse")
    housekeeping = await auth_headers_for("housekeeping")

    hk_token = housekeeping["Authorization"].split()[1]
    icu_token = icu_nurse["Authorization"].split()[1]
    fd_token = front_desk["Authorization"].split()[1]
    doc_token = doctor["Authorization"].split()[1]

    # 1. Role rejection (4403): housekeeping cannot connect to /ws/alarms or /ws/admin
    for path in ("/ws/alarms", "/ws/admin"):
        with pytest.raises(WebSocketDisconnect) as denied:
            async with asgi_ws_connect(app, f"{path}?token={hk_token}"):
                pass
        assert denied.value.code == 4403

    # 2. ICU alarm persistence & reload on WS reconnect
    await _icu_patient_on_monitor(client, auth_headers_for)
    created = await check_stale_monitors(db_session, now=utc_now() + timedelta(hours=1))
    await db_session.commit()
    assert len(created) == 1
    alarm_id = str(created[0].id)

    async def _connect_and_get_snapshot() -> list[str]:
        async with asgi_ws_connect(app, f"/ws/alarms?token={icu_token}") as ws:
            snap = await ws.receive_json()
            assert snap["event"] == "icu_alarm_stream"
            await ws.send_text("ping")
            pong = await ws.receive_json()
            assert pong["event"] == "heartbeat"
            assert pong["type"] == "pong"
            return [a["id"] for a in snap["data"]["alarms"]]

    first_ids = await _connect_and_get_snapshot()
    reconnected_ids = await _connect_and_get_snapshot()
    assert alarm_id in first_ids
    assert alarm_id in reconnected_ids

    # 3. /ws/slots emits slot_held, slot_released
    doc_id = (await client.get("/api/v1/staff?role=doctor", headers=doctor)).json()[0]["id"]
    day = (date.today() + timedelta(days=5)).isoformat()
    slots = (await client.get(f"/api/v1/doctors/{doc_id}/slots?date={day}", headers=front_desk)).json()
    slot_id = slots[0]["id"]

    pat = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "+919877000010", "full_name": "Slot Event Patient", "gender": "female"},
        )
    ).json()

    async with asgi_ws_connect(app, f"/ws/slots?token={fd_token}") as ws_slots:
        await asyncio.sleep(0.05)
        booked = await client.post(
            "/api/v1/appointments",
            headers=front_desk,
            json={"patient_id": pat["id"], "doctor_id": doc_id, "slot_id": slot_id},
        )
        assert booked.status_code == 201
        ev1 = await ws_slots.receive_json()
        assert ev1["event"] == "slot_held"

        appt_id = booked.json()["appointment"]["id"]
        await client.post(
            f"/api/v1/appointments/{appt_id}/cancel",
            headers=front_desk,
            json={"reason": "Reschedule"},
        )
        ev2 = await ws_slots.receive_json()
        assert ev2["event"] == "slot_released"

    # 4. /ws/queue per-doctor & per-patient scoping
    v_token = await verify_phone_otp("+919877000088")
    signup_res = await client.post(
        "/api/v1/auth/signup",
        json={
            "email": "ws.scope.patient@example.com",
            "password": "StrongPassword!123",
            "full_name": "WS Scope Patient",
            "phone": "+919877000088",
            "verification_token": v_token,
            "age": 31,
            "gender": "female",
        },
    )
    assert signup_res.status_code == 201, signup_res.text
    pat_token = signup_res.json()["access_token"]
    me_pat = (
        await client.get("/api/v1/auth/me", headers={"Authorization": f"Bearer {pat_token}"})
    ).json()
    own_patient_id = me_pat["patient_id"]
    assert own_patient_id is not None
    other_doctor = (
        await client.post(
            "/api/v1/staff",
            headers=admin,
            json={"full_name": "Dr. Scope Check", "role_name": "doctor", "phone": "+919877000099"},
        )
    ).json()

    async with (
        asgi_ws_connect(app, f"/ws/queue?token={doc_token}") as ws_doc,
        asgi_ws_connect(app, f"/ws/queue?token={pat_token}") as ws_pat,
    ):
        # Broadcast for OTHER doctor: doctor 1 should NOT receive it; patient receives only own item
        await LocalWebSocketHub.broadcast(
            "ws:queue",
            {
                "event": "queue_updated",
                "data": {
                    "doctor_id": other_doctor["id"],
                    "items": [
                        {
                            "visit_id": "v-other",
                            "patient_id": "other-pat",
                            "doctor_id": other_doctor["id"],
                            "token_display": "T-999",
                            "position": 1,
                            "estimated_wait_minutes": 10,
                            "status": "waiting",
                        }
                    ],
                },
            },
        )
        # Broadcast for Doctor 1 containing BOTH patient A (own) and patient B (other)
        await LocalWebSocketHub.broadcast(
            "ws:queue",
            {
                "event": "queue_updated",
                "data": {
                    "doctor_id": doc_id,
                    "items": [
                        {
                            "visit_id": "v-other-2",
                            "patient_id": "other-pat",
                            "doctor_id": doc_id,
                            "token_display": "T-001",
                            "position": 1,
                            "estimated_wait_minutes": 0,
                            "status": "ready",
                        },
                        {
                            "visit_id": "v-own",
                            "patient_id": own_patient_id,
                            "doctor_id": doc_id,
                            "token_display": "T-002",
                            "position": 2,
                            "estimated_wait_minutes": 12,
                            "status": "waiting",
                        },
                    ],
                },
            },
        )
        doc_msg = await ws_doc.receive_json()
        pat_msg = await ws_pat.receive_json()

    assert doc_msg["data"]["doctor_id"] == doc_id
    assert len(doc_msg["data"]["items"]) == 2
    assert len(pat_msg["data"]["items"]) == 1
    assert pat_msg["data"]["items"][0]["token_display"] == "T-002"
    assert "patient_id" not in pat_msg["data"]["items"][0]