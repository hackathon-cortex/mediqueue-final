"""Regression tests for BUG-002 (patient_registrations.issued_by & patient_aliases.created_by)."""

import os
import subprocess
import sys
import tempfile
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.migration import MigrationContext
from httpx import AsyncClient
from sqlalchemy import create_engine, inspect
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.db import Base
from seed.seed_demo import seed_demo_data

BACKEND_DIR = Path(__file__).resolve().parents[1]


@pytest.mark.asyncio
async def test_bug002_alembic_0021_adds_columns_and_zero_column_drift(
    client: AsyncClient,
    auth_headers_for,
) -> None:
    """Verify migration 0021 adds missing columns cleanly and endpoints/signup work."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        env = os.environ.copy()
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.replace(chr(92), '/')}"
        proc = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert proc.returncode == 0, f"alembic upgrade failed:\n{proc.stdout}\n{proc.stderr}"

        engine = create_engine(f"sqlite:///{db_path}")
        try:
            insp = inspect(engine)
            reg_cols = {c["name"] for c in insp.get_columns("patient_registrations")}
            alias_cols = {c["name"] for c in insp.get_columns("patient_aliases")}
            assert "issued_by" in reg_cols
            assert "created_by" in alias_cols

            with engine.connect() as conn:
                ctx = MigrationContext.configure(conn)
                diffs = compare_metadata(ctx, Base.metadata)
                col_diffs = [
                    d
                    for d in diffs
                    if isinstance(d, tuple)
                    and d[0] in {"add_column", "remove_column", "alter_column"}
                ]
                assert col_diffs == [], f"Unexpected column drift: {col_diffs}"
        finally:
            engine.dispose()
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)

    front_desk = await auth_headers_for("front_desk")
    billing_headers = await auth_headers_for("billing")

    create_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "9810011223", "full_name": "Drift Check Patient", "gender": "female"},
    )
    assert create_res.status_code == 201
    pid = create_res.json()["id"]

    renew_res = await client.post(
        f"/api/v1/patients/{pid}/renew",
        headers=front_desk,
        json={"phone": "9810011223", "address": "Navrangpura"},
    )
    assert renew_res.status_code == 200
    assert renew_res.json()["registration_status"] == "active"

    deny_renew = await client.post(
        f"/api/v1/patients/{pid}/renew",
        headers=billing_headers,
        json={"phone": "9810011223"},
    )
    assert deny_renew.status_code == 403

    alias_res = await client.post(
        f"/api/v1/patients/{pid}/aliases",
        headers=front_desk,
        json={"alias_code": "LEGACY-BUG002-01", "alias_type": "legacy_pat"},
    )
    assert alias_res.status_code == 201
    assert "LEGACY-BUG002-01" in alias_res.json()["aliases"]

    deny_alias = await client.post(
        f"/api/v1/patients/{pid}/aliases",
        headers=billing_headers,
        json={"alias_code": "LEGACY-BUG002-02", "alias_type": "legacy_pat"},
    )
    assert deny_alias.status_code == 403


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_bug002_postgres_migrated_patient_flows(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
    verify_phone_otp,
) -> None:
    """Verify BUG-002 identity flows and idempotent demo seeding on Alembic-migrated PostgreSQL."""
    front_desk = await auth_headers_for("front_desk")

    create_res = await client.post(
        "/api/v1/patients",
        headers=front_desk,
        json={"phone": "9898012345", "full_name": "PG Identity Test", "gender": "male"},
    )
    assert create_res.status_code == 201
    pid = create_res.json()["id"]

    renew_res = await client.post(
        f"/api/v1/patients/{pid}/renew",
        headers=front_desk,
        json={"phone": "9898012345", "address": "CG Road"},
    )
    assert renew_res.status_code == 200

    alias_res = await client.post(
        f"/api/v1/patients/{pid}/aliases",
        headers=front_desk,
        json={"alias_code": "OLD-PG-001", "alias_type": "legacy_pat"},
    )
    assert alias_res.status_code == 201

    v_token = await verify_phone_otp("9898054321")
    signup_res = await client.post(
        "/api/v1/auth/signup",
        json={
            "full_name": "PG Signup Patient",
            "phone": "9898054321",
            "email": "pg.signup@example.com",
            "password": "Password@123",
            "verification_token": v_token,
            "age": 29,
            "gender": "female",
        },
    )
    assert signup_res.status_code == 201

    first_seed = await seed_demo_data(db_session)
    second_seed = await seed_demo_data(db_session)
    assert first_seed["doctors"] > 0
    assert second_seed["patients_created"] == 0
    assert second_seed["medicines_created"] == 0
