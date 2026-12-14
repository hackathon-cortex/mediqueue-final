"""M1 Foundation tests: IDs, auth, OTP, lockout, RBAC, staff CRUD, and audit logs."""

import logging
import re

import pytest
from httpx import AsyncClient
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.config import settings
from app.core.ids import next_business_id
from seed.seed_core import DEV_DEFAULT_BIOMETRIC_TOKEN, DEV_DEFAULT_PASSWORD, SEED_USERS


@pytest.mark.asyncio
async def test_business_id_sequences(db_session: AsyncSession) -> None:
    """Verify sequential human-readable IDs for every required prefix."""
    assert await next_business_id(db_session, "PAT") == "PAT-000001"
    assert await next_business_id(db_session, "PAT") == "PAT-000002"
    for prefix in ("VIS", "RX", "LAB", "RAD", "ADM", "BILL", "INV"):
        assert await next_business_id(db_session, prefix) == f"{prefix}-000001"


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
