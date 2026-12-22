"""Regression tests for BUG-006 & BUG-007 (patient self-service safety, staged clinical updates, OTP signup & phone change)."""

import logging
import re
import uuid

import pytest
from httpx import AsyncClient
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.modules.patients.models import PatientReportedUpdate


async def _obtain_phone_verification_token(
    client: AsyncClient,
    phone: str,
    caplog: pytest.LogCaptureFixture,
) -> str:
    caplog.clear()
    caplog.set_level(logging.WARNING, logger="hms.auth")
    send_res = await client.post("/api/v1/auth/otp", json={"action": "send", "phone": phone})
    assert send_res.status_code == 200, send_res.text
    matches = re.findall(r"otp=(\d{6})", caplog.text)
    assert matches, "Expected [DEV OTP] log line"
    otp_code = matches[-1]
    verify_res = await client.post(
        "/api/v1/auth/otp",
        json={"action": "verify", "phone": phone, "otp": otp_code},
    )
    assert verify_res.status_code == 200, verify_res.text
    token = verify_res.json().get("verification_token")
    assert token
    return token


@pytest.mark.asyncio
async def test_patient_cannot_clear_allergies_and_clinician_must_approve(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Patient PATCH stages allergies/conditions/medicines without altering verified fields until clinician accepts."""
    front_desk = await auth_headers_for("front_desk")
    doctor = await auth_headers_for("doctor")
    billing = await auth_headers_for("billing")

    phone = "+919855001122"
    v_token = await _obtain_phone_verification_token(client, phone, caplog)
    signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Safety Patient",
            "phone": phone,
            "email": "safety.patient@example.com",
            "password": "StrongPassword@1",
            "verification_token": v_token,
            "age": 35,
            "gender": "female",
        },
    )
    assert signup.status_code == 201, signup.text
    pat_headers = {"Authorization": f"Bearer {signup.json()['access_token']}"}
    pid = signup.json()["patient_id"]

    # Front desk sets verified allergy & condition
    set_verified = await client.patch(
        f"/api/v1/patients/{pid}",
        headers=front_desk,
        json={
            "allergies": [{"substance": "Penicillin", "reaction": "Anaphylaxis", "severity": "severe"}],
            "chronic_conditions": ["Asthma"],
        },
    )
    assert set_verified.status_code == 200
    assert len(set_verified.json()["allergies"]) == 1

    # Patient tries to clear allergies and update address + preferred_language
    pat_patch = await client.patch(
        f"/api/v1/patients/{pid}",
        headers=pat_headers,
        json={
            "address": "Satellite, Ahmedabad",
            "preferred_language": "gu",
            "allergies": [],
            "chronic_conditions": [],
        },
    )
    assert pat_patch.status_code == 200
    body = pat_patch.json()
    assert body["address"] == "Satellite, Ahmedabad"
    assert body["preferred_language"] == "gu"
    # Critical safety invariant: verified allergies & chronic_conditions MUST remain intact!
    assert len(body["allergies"]) == 1
    assert body["allergies"][0]["substance"] == "Penicillin"
    assert body["chronic_conditions"] == ["Asthma"]

    # Patient cannot bypass by directly patching full_name or phone
    denied_demographics = await client.patch(
        f"/api/v1/patients/{pid}",
        headers=pat_headers,
        json={"phone": "+919899999999"},
    )
    assert denied_demographics.status_code == 403

    # Staged update exists as pending
    pending_rows = (
        await db_session.execute(
            select(PatientReportedUpdate).where(
                PatientReportedUpdate.patient_id == uuid.UUID(pid)
            )
        )
    ).scalars().all()
    assert len(pending_rows) == 1
    update_id = str(pending_rows[0].id)
    assert pending_rows[0].status == "pending"

    # Non-clinician (billing & front_desk) denied on decision
    assert (
        await client.post(
            f"/api/v1/patients/reported-updates/{update_id}/decision",
            headers=billing,
            json={"decision": "accepted"},
        )
    ).status_code == 403
    assert (
        await client.post(
            f"/api/v1/patients/reported-updates/{update_id}/decision",
            headers=front_desk,
            json={"decision": "accepted"},
        )
    ).status_code == 403

    # Clinician (doctor) rejects the clearing request
    reject_res = await client.post(
        f"/api/v1/patients/reported-updates/{update_id}/decision",
        headers=doctor,
        json={"decision": "rejected", "review_notes": "Confirmed anaphylaxis remains valid"},
    )
    assert reject_res.status_code == 200
    assert reject_res.json()["status"] == "rejected"

    after_reject = (await client.get(f"/api/v1/patients/{pid}", headers=doctor)).json()
    assert len(after_reject["allergies"]) == 1

    # Patient submits new condition addition; doctor accepts it
    await client.patch(
        f"/api/v1/patients/{pid}",
        headers=pat_headers,
        json={"chronic_conditions": ["Asthma", "Hypothyroidism"]},
    )
    listed = await client.get(
        f"/api/v1/patients/reported-updates?patient_id={pid}&status=pending",
        headers=doctor,
    )
    assert listed.status_code == 200
    assert len(listed.json()) == 1
    accept_id = listed.json()[0]["id"]

    acc_res = await client.post(
        f"/api/v1/patients/reported-updates/{accept_id}/decision",
        headers=doctor,
        json={"decision": "accepted", "review_notes": "Verified with patient"},
    )
    assert acc_res.status_code == 200
    assert acc_res.json()["status"] == "accepted"

    after_accept = (await client.get(f"/api/v1/patients/{pid}", headers=doctor)).json()
    assert after_accept["chronic_conditions"] == ["Asthma", "Hypothyroidism"]


@pytest.mark.asyncio
async def test_phone_change_requires_otp_and_duplicate_phone_signup_returns_409(
    client: AsyncClient,
    auth_headers_for,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Phone change enforces 2-step OTP; signup without OTP fails and duplicate active phone returns 409."""
    phone1 = "+919855002233"
    # Signup without OTP fails
    no_otp = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "No OTP User",
            "phone": phone1,
            "email": "nootp@example.com",
            "password": "StrongPassword@1",
            "verification_token": "not-a-valid-token",
        },
    )
    assert no_otp.status_code == 401

    v1 = await _obtain_phone_verification_token(client, phone1, caplog)
    s1 = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "First Phone Owner",
            "phone": phone1,
            "email": "first.owner@example.com",
            "password": "StrongPassword@1",
            "verification_token": v1,
        },
    )
    assert s1.status_code == 201
    pat_headers = {"Authorization": f"Bearer {s1.json()['access_token']}"}
    pid = s1.json()["patient_id"]

    # Duplicate phone signup returns 409 even with verified OTP and distinct email
    v1_dup = await _obtain_phone_verification_token(client, phone1, caplog)
    dup_phone_signup = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Second Phone Thief",
            "phone": phone1,
            "email": "second.owner@example.com",
            "password": "StrongPassword@1",
            "verification_token": v1_dup,
        },
    )
    assert dup_phone_signup.status_code == 409

    # Phone change step 1 + bad OTP rejected + step 2 valid OTP updates Patient + UserAccount atomically
    new_phone = "+919855009988"
    caplog.clear()
    caplog.set_level(logging.WARNING, logger="hms.auth")
    req_res = await client.post(
        f"/api/v1/patients/{pid}/phone-change/request",
        headers=pat_headers,
        json={"new_phone": new_phone},
    )
    assert req_res.status_code == 200
    otp_code = re.findall(r"otp=(\d{6})", caplog.text)[-1]

    # Other patient / unauthorized user denied
    housekeeping = await auth_headers_for("housekeeping")
    assert (
        await client.post(
            f"/api/v1/patients/{pid}/phone-change/confirm",
            headers=housekeeping,
            json={"new_phone": new_phone, "otp": otp_code},
        )
    ).status_code == 403

    bad_confirm = await client.post(
        f"/api/v1/patients/{pid}/phone-change/confirm",
        headers=pat_headers,
        json={"new_phone": new_phone, "otp": "000000"},
    )
    assert bad_confirm.status_code == 401

    ok_confirm = await client.post(
        f"/api/v1/patients/{pid}/phone-change/confirm",
        headers=pat_headers,
        json={"new_phone": new_phone, "otp": otp_code},
    )
    assert ok_confirm.status_code == 200
    assert ok_confirm.json()["phone"] == new_phone

    # Reception registering another patient with the same phone NEVER auto-links unverified user_id
    front_desk = await auth_headers_for("front_desk")
    fam_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": new_phone, "full_name": "Family Member Unclaimed", "gender": "male"},
    )
    assert fam_res.status_code == 201
    assert fam_res.json()["user_id"] is None
