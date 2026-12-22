"""M1 Foundation tests: IDs, auth, OTP, lockout, RBAC, staff CRUD, and audit logs."""

import logging
import re

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.db import ist_today
from app.core.ids import next_business_id, next_daily_business_id
from seed.seed_core import DEV_DEFAULT_BIOMETRIC_TOKEN, DEV_DEFAULT_PASSWORD, SEED_USERS


@pytest.mark.asyncio
async def test_business_id_sequences(db_session: AsyncSession) -> None:
    """Verify sequential human-readable IDs for every required prefix."""
    for prefix in ("PAT", "VIS", "RX", "LAB", "RAD", "ADM", "BILL", "INV"):
        first = await next_business_id(db_session, prefix)
        second = await next_business_id(db_session, prefix)
        assert re.fullmatch(rf"{prefix}-\d{{6}}", first)
        assert re.fullmatch(rf"{prefix}-\d{{6}}", second)
        assert int(second.split("-")[1]) == int(first.split("-")[1]) + 1

    yymmdd = ist_today().strftime("%y%m%d")
    for prefix in ("PAT", "REG", "TMP"):
        assert await next_daily_business_id(db_session, prefix) == f"{prefix}-{yymmdd}-0001"
        assert await next_daily_business_id(db_session, prefix) == f"{prefix}-{yymmdd}-0002"


@pytest.mark.asyncio
async def test_password_login_and_me_happy_and_denied(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify login, /auth/me happy path, and unauthenticated denial."""
    denied = await client.get("/api/v1/auth/me")
    assert denied.status_code == 401

    headers = await auth_headers_for("doctor")
    me_res = await client.get("/api/v1/auth/me", headers=headers)
    assert me_res.status_code == 200
    body = me_res.json()
    assert body["role"] == "doctor"
    assert "clinical:write" in body["permissions"]


@pytest.mark.asyncio
async def test_biometric_login_happy_and_denied(client: AsyncClient) -> None:
    """Verify biometric placeholder login succeeds with valid token and rejects invalid token."""
    res = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "biometric",
            "username": "opdnurse@roshanhospital.in",
            "biometric_token": f"{DEV_DEFAULT_BIOMETRIC_TOKEN}-opd_nurse",
        },
    )
    assert res.status_code == 200
    assert res.json()["role"] == "opd_nurse"

    bad = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "biometric",
            "username": "opdnurse@roshanhospital.in",
            "biometric_token": "wrong-token",
        },
    )
    assert bad.status_code == 401


@pytest.mark.asyncio
async def test_patient_otp_send_verify_and_login(
    client: AsyncClient,
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Verify dev OTP is logged to console/logger and allows patient login."""
    caplog.set_level(logging.WARNING, logger="hms.auth")
    phone = "+919800000014"

    send_res = await client.post(
        "/api/v1/auth/otp",
        json={"action": "send", "phone": phone},
    )
    assert send_res.status_code == 200
    assert send_res.json()["status"] == "otp_sent"

    match = re.search(r"otp=(\d{6})", caplog.text)
    assert match is not None
    otp_code = match.group(1)

    bad_res = await client.post(
        "/api/v1/auth/login",
        json={"mode": "otp", "phone": phone, "otp": "000000"},
    )
    assert bad_res.status_code == 401

    login_res = await client.post(
        "/api/v1/auth/login",
        json={"mode": "otp", "phone": phone, "otp": otp_code},
    )
    assert login_res.status_code == 200
    assert login_res.json()["role"] == "patient"


@pytest.mark.asyncio
async def test_refresh_token_rotation_and_revocation(client: AsyncClient) -> None:
    """Verify refresh rotates tokens and old refresh tokens cannot be reused."""
    login_res = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "billing@roshanhospital.in",
            "password": DEV_DEFAULT_PASSWORD,
        },
    )
    assert login_res.status_code == 200
    old_refresh = login_res.json()["refresh_token"]

    refreshed = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert refreshed.status_code == 200
    assert refreshed.json()["refresh_token"] != old_refresh

    reused = await client.post("/api/v1/auth/refresh", json={"refresh_token": old_refresh})
    assert reused.status_code == 401


@pytest.mark.asyncio
async def test_failed_login_lockout(client: AsyncClient) -> None:
    """Verify account locks out after LOGIN_MAX_ATTEMPTS failed password logins."""
    username = "housekeeping@roshanhospital.in"
    for attempt in range(settings.LOGIN_MAX_ATTEMPTS):
        res = await client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "username": username, "password": "WrongPassword!"},
        )
        if attempt < settings.LOGIN_MAX_ATTEMPTS - 1:
            assert res.status_code == 401
        else:
            assert res.status_code == 423

    even_valid = await client.post(
        "/api/v1/auth/login",
        json={"mode": "password", "username": username, "password": DEV_DEFAULT_PASSWORD},
    )
    assert even_valid.status_code == 423


@pytest.mark.asyncio
async def test_roles_and_permissions_endpoints(client: AsyncClient, auth_headers_for) -> None:
    """Verify GET /roles and PUT /roles/{id}/permissions enforce RBAC and audit."""
    patient_headers = await auth_headers_for("patient")
    admin_headers = await auth_headers_for("admin")

    denied_list = await client.get("/api/v1/roles", headers=patient_headers)
    assert denied_list.status_code == 403

    roles_res = await client.get("/api/v1/roles", headers=admin_headers)
    assert roles_res.status_code == 200
    roles = roles_res.json()
    assert len(roles) == len(SEED_USERS)

    hk_role = next(r for r in roles if r["name"] == "housekeeping")
    denied_put = await client.put(
        f"/api/v1/roles/{hk_role['id']}/permissions",
        headers=patient_headers,
        json={"permissions": ["beds:read"]},
    )
    assert denied_put.status_code == 403

    updated = await client.put(
        f"/api/v1/roles/{hk_role['id']}/permissions",
        headers=admin_headers,
        json={"permissions": ["beds:read", "housekeeping:tasks", "notifications:read"]},
    )
    assert updated.status_code == 200
    assert "beds:read" in updated.json()["permissions"]


@pytest.mark.asyncio
async def test_staff_crud_and_soft_delete_with_audit(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify staff CRUD, permission denial, soft-delete, and audit entries."""
    admin_headers = await auth_headers_for("admin")
    patient_headers = await auth_headers_for("patient")
    doctor_headers = await auth_headers_for("doctor")

    assert (await client.get("/api/v1/staff", headers=patient_headers)).status_code == 403
    assert (
        await client.post(
            "/api/v1/staff",
            headers=doctor_headers,
            json={
                "full_name": "Unauthorized Staff",
                "role_name": "opd_nurse",
                "phone": "+919811111111",
            },
        )
    ).status_code == 403

    create_res = await client.post(
        "/api/v1/staff",
        headers=admin_headers,
        json={
            "full_name": "Dr. Sneha Kapoor",
            "role_name": "doctor",
            "department": "Cardiology",
            "specialization": "Cardiologist",
            "registration_number": "MCI-99887",
            "phone": "+919822222222",
            "email": "sneha@roshanhospital.in",
            "username": "sneha@roshanhospital.in",
            "password": "StrongPassword123",
        },
    )
    assert create_res.status_code == 201
    created = create_res.json()
    assert created["staff_code"].startswith("STF-")
    staff_id = created["id"]

    list_res = await client.get("/api/v1/staff?role=doctor", headers=doctor_headers)
    assert list_res.status_code == 200
    assert any(s["id"] == staff_id for s in list_res.json())

    get_res = await client.get(f"/api/v1/staff/{staff_id}", headers=doctor_headers)
    assert get_res.status_code == 200

    assert (
        await client.patch(
            f"/api/v1/staff/{staff_id}",
            headers=doctor_headers,
            json={"department": "ICU"},
        )
    ).status_code == 403

    patch_res = await client.patch(
        f"/api/v1/staff/{staff_id}",
        headers=admin_headers,
        json={"department": "Cardiac ICU"},
    )
    assert patch_res.status_code == 200
    assert patch_res.json()["department"] == "Cardiac ICU"

    assert (await client.delete(f"/api/v1/staff/{staff_id}", headers=doctor_headers)).status_code == 403

    del_res = await client.delete(f"/api/v1/staff/{staff_id}", headers=admin_headers)
    assert del_res.status_code == 200

    after_del = await client.get(f"/api/v1/staff/{staff_id}", headers=admin_headers)
    assert after_del.status_code == 404

    audit_denied = await client.get("/api/v1/audit-logs", headers=doctor_headers)
    assert audit_denied.status_code == 403

    audit_res = await client.get(
        f"/api/v1/audit-logs?entity_type=staff&entity_id={staff_id}",
        headers=admin_headers,
    )
    assert audit_res.status_code == 200
    actions = {entry["action"] for entry in audit_res.json()}
    assert {"create", "update", "delete"}.issubset(actions)


@pytest.mark.asyncio
async def test_patient_self_signup_happy_and_security(
    client: AsyncClient,
    auth_headers_for,
    verify_phone_otp,
) -> None:
    """Verify patient self-signup creates a PAT- record, issues patient tokens, and blocks role escalation."""
    escalation = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Evil Attacker",
            "phone": "9876500001",
            "email": "attacker@example.com",
            "password": "StrongPassword123",
            "role": "admin",
        },
    )
    assert escalation.status_code == 422

    v_meera = await verify_phone_otp("9876500002")
    res = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Meera Patel",
            "phone": "9876500002",
            "email": "Meera.Patel@example.com",
            "password": "StrongPassword123",
            "verification_token": v_meera,
            "age": 29,
            "gender": "female",
        },
    )
    assert res.status_code == 201
    tokens = res.json()
    assert tokens["role"] == "patient"
    assert tokens["patient_id"] is not None
    assert tokens["username"] == "meera.patel@example.com"

    patient_headers = {"Authorization": f"Bearer {tokens['access_token']}"}
    me_res = await client.get("/api/v1/auth/me", headers=patient_headers)
    assert me_res.status_code == 200
    assert me_res.json()["role"] == "patient"
    assert me_res.json()["patient_id"] == tokens["patient_id"]

    pat_res = await client.get(
        f"/api/v1/patients/{tokens['patient_id']}",
        headers=patient_headers,
    )
    assert pat_res.status_code == 200
    assert pat_res.json()["patient_code"].startswith("PAT-")
    assert pat_res.json()["phone"] == "+919876500002"

    assert (await client.get("/api/v1/staff", headers=patient_headers)).status_code == 403
    assert (await client.get("/api/v1/audit-logs", headers=patient_headers)).status_code == 403

    relogin = await client.post(
        "/api/v1/auth/login",
        json={
            "mode": "password",
            "username": "meera.patel@example.com",
            "password": "StrongPassword123",
        },
    )
    assert relogin.status_code == 200
    assert relogin.json()["patient_id"] == tokens["patient_id"]

    v_dup = await verify_phone_otp("9876500003")
    dup = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Meera Clone",
            "phone": "9876500003",
            "email": "meera.patel@example.com",
            "password": "StrongPassword123",
            "verification_token": v_dup,
        },
    )
    assert dup.status_code == 409

    admin_headers = await auth_headers_for("admin")
    audit_res = await client.get(
        f"/api/v1/audit-logs?entity_type=user_account&entity_id={tokens['user_id']}",
        headers=admin_headers,
    )
    assert audit_res.status_code == 200
    assert any(entry["action"] == "signup" for entry in audit_res.json())

    for idx in range(settings.OTP_RATE_LIMIT_MAX):
        v_rate = await verify_phone_otp(f"987650010{idx}")
        r = await client.post(
            "/api/v1/auth/signup",
            json={
                "full_name": f"Rate Patient {idx}",
                "phone": f"987650010{idx}",
                "email": f"rate{idx}@example.com",
                "password": "StrongPassword123",
                "verification_token": v_rate,
            },
        )
        if idx < settings.OTP_RATE_LIMIT_MAX - 2:
            assert r.status_code == 201
        else:
            assert r.status_code in (201, 429)
    v_over = await verify_phone_otp("9876500999")
    over_limit = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "Over Limit",
            "phone": "9876500999",
            "email": "overlimit@example.com",
            "password": "StrongPassword123",
            "verification_token": v_over,
        },
    )
    assert over_limit.status_code == 429
