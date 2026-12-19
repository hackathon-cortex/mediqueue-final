"""M17 Admin command centre tests: live overview, all 10 dashboards, admin-level visibility, PDF/Excel export, settings, scheduled reports, feedback."""

import asyncio

import pytest
from httpx import AsyncClient
from starlette.testclient import TestClient

from app.main import app


@pytest.mark.asyncio
async def test_admin_overview_dashboards_exports_levels_settings_and_feedback(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify M17 admin command centre, 10 dashboards, exports, admin-level RBAC, and feedback."""
    admin = await auth_headers_for("admin")
    patient_headers = await auth_headers_for("patient")
    housekeeping = await auth_headers_for("housekeeping")

    # Overview RBAC & live KPIs
    assert (await client.get("/api/v1/admin/overview", headers=housekeeping)).status_code == 403
    ov = await client.get("/api/v1/admin/overview", headers=admin)
    assert ov.status_code == 200
    assert "bed_occupancy_pct" in ov.json()
    assert "doctors_on_duty" in ov.json()

    # All 10 analytics dashboards return data
    dashboards = [
        "patient_flow",
        "doctors",
        "beds",
        "icu",
        "lab_radiology",
        "pharmacy",
        "finance",
        "staff",
        "patient_experience",
        "predictive",
    ]
    for dash in dashboards:
        resp = await client.get(f"/api/v1/analytics/{dash}", headers=admin)
        assert resp.status_code == 200, f"Failed dashboard: {dash}"
        assert resp.json()["dashboard"] == dash

    # Predictive forecaster includes model_version and 7-day horizon
    pred = (await client.get("/api/v1/analytics/predictive", headers=admin)).json()
    assert pred["kpis"]["model_version"] == "seasonal-forecast-v1"
    assert len(pred["series"]) == 7

    # Admin-level visibility scoping: create finance_head staff user & verify 403 on ICU, 200 on finance
    fin_staff = await client.post(
        "/api/v1/staff",
        headers=admin,
        json={
            "full_name": "Meera Finance Head",
            "role_name": "admin",
            "department": "Finance",
            "phone": "+919877700077",
            "username": "finhead@roshanhospital.in",
            "password": "FinPassword@2026",
            "admin_level": "finance_head",
        },
    )
    assert fin_staff.status_code == 201
    fin_tok = (
        await client.post(
            "/api/v1/auth/login",
            json={"mode": "password", "username": "finhead@roshanhospital.in", "password": "FinPassword@2026"},
        )
    ).json()["access_token"]
    fin_headers = {"Authorization": f"Bearer {fin_tok}"}
    assert (await client.get("/api/v1/analytics/finance", headers=fin_headers)).status_code == 200
    assert (await client.get("/api/v1/analytics/icu", headers=fin_headers)).status_code == 403

    # PDF & Excel exports
    pdf_exp = await client.get("/api/v1/analytics/finance/export?format=pdf", headers=admin)
    assert pdf_exp.status_code == 200
    assert pdf_exp.content.startswith(b"%PDF")

    xlsx_exp = await client.get("/api/v1/analytics/finance/export?format=excel", headers=admin)
    assert xlsx_exp.status_code == 200
    assert xlsx_exp.content.startswith(b"PK")  # Zip / XLSX header

    # Scheduled report creation
    assert (
        await client.post(
            "/api/v1/reports/schedule",
            headers=housekeeping,
            json={"report_name": "Daily Finance", "dashboard": "finance"},
        )
    ).status_code == 403
    sched = await client.post(
        "/api/v1/reports/schedule",
        headers=admin,
        json={
            "report_name": "Daily Finance Pack",
            "dashboard": "finance",
            "frequency": "daily",
            "export_format": "excel",
            "recipients": ["finance@roshanhospital.in"],
        },
    )
    assert sched.status_code == 201

    # Settings with REQUIRES CLINICAL SIGN-OFF marker
    assert (
        await client.put(
            "/api/v1/settings",
            headers=housekeeping,
            json={"key": "slot_hold_minutes", "value_json": {"minutes": 10}},
        )
    ).status_code == 403
    st = await client.put(
        "/api/v1/settings",
        headers=admin,
        json={
            "key": "triage_spo2_critical",
            "category": "clinical",
            "value_json": {"spo2_min": 90},
            "threshold_status": "REQUIRES CLINICAL SIGN-OFF",
        },
    )
    assert st.status_code == 200
    assert st.json()["threshold_status"] == "REQUIRES CLINICAL SIGN-OFF"

    # Patient feedback submission & admin resolution
    fb = await client.post(
        "/api/v1/feedback",
        headers=patient_headers,
        json={"category": "complaint", "rating": 2, "department": "OPD", "comment": "Long waiting time"},
    )
    assert fb.status_code == 201
    fb_id = fb.json()["id"]
    assert (
        await client.put(
            f"/api/v1/feedback/{fb_id}/resolve",
            headers=patient_headers,
            json={"status": "resolved", "resolution_notes": "Self resolved"},
        )
    ).status_code == 403
    res = await client.put(
        f"/api/v1/feedback/{fb_id}/resolve",
        headers=admin,
        json={"status": "resolved", "resolution_notes": "Added extra morning counter"},
    )
    assert res.status_code == 200
    assert res.json()["status"] == "resolved"


@pytest.mark.asyncio
async def test_ws_admin_endpoint(client: AsyncClient, auth_headers_for) -> None:
    """Verify /ws/admin live overview connects with an admin token."""
    token = (await auth_headers_for("admin"))["Authorization"].split()[1]

    def _connect() -> bool:
        with TestClient(app) as sync_client:
            with sync_client.websocket_connect(f"/ws/admin?token={token}") as ws:
                return ws is not None

    assert await asyncio.to_thread(_connect)