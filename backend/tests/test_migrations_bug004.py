"""Regression tests for BUG-004 (indexes, pg_trgm, foreign keys, orphan checker, module isolation)."""

import ast
import importlib
import os
import subprocess
import sys
import tempfile
import uuid
from pathlib import Path

import pytest
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from httpx import AsyncClient
from sqlalchemy import create_engine, inspect, text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from alembic import command
from app.core.config import settings
from app.core.db import Base
from app.modules.patients.models import Patient

REPO_ROOT = Path(__file__).resolve().parents[2]
BACKEND_DIR = REPO_ROOT / "backend"


def _import_all_models() -> None:
    for mod in (
        "admin",
        "ai",
        "appointments",
        "auth",
        "beds",
        "billing",
        "clinical",
        "icu",
        "lab",
        "notifications",
        "patients",
        "pharmacy",
        "prescriptions",
        "radiology",
        "scheduling",
        "staff",
    ):
        importlib.import_module(f"app.modules.{mod}.models")


def test_cross_model_imports_zero() -> None:
    """Enforce module isolation: no module may import another module's models.py."""
    modules_dir = BACKEND_DIR / "app" / "modules"
    violations: list[str] = []
    for mod_dir in modules_dir.iterdir():
        if not mod_dir.is_dir():
            continue
        mod_name = mod_dir.name
        for py_file in mod_dir.glob("*.py"):
            tree = ast.parse(py_file.read_text(encoding="utf-8"), filename=str(py_file))
            for node in ast.walk(tree):
                if isinstance(node, ast.ImportFrom) and node.module:
                    if ".models" in node.module and not node.module.endswith(f".{mod_name}.models"):
                        violations.append(f"{py_file.name}: imports {node.module}")
                elif isinstance(node, ast.Import):
                    for alias in node.names:
                        if ".models" in alias.name and not alias.name.endswith(f".{mod_name}.models"):
                            violations.append(f"{py_file.name}: imports {alias.name}")
    assert violations == [], f"CROSS_MODEL_IMPORTS violations found: {violations}"


def test_bug004_migrations_0023_0025_roundtrip_and_sql_features() -> None:
    """Verify 0023-0025 upgrade cleanly, match ORM metadata, downgrade cleanly, and emit valid PG DDL."""
    _import_all_models()

    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        env = os.environ.copy()
        env["APP_ENV"] = "development"
        env["DEBUG"] = "true"
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.replace(chr(92), '/')}"
        up_proc = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert up_proc.returncode == 0, f"upgrade failed:\n{up_proc.stdout}\n{up_proc.stderr}"

        engine = create_engine(f"sqlite:///{db_path}")
        try:
            insp = inspect(engine)
            visit_indexes = {idx["name"] for idx in insp.get_indexes("visits")}
            assert "ix_visits_active_patient_status" in visit_indexes
            assert "ix_visits_visit_code" not in visit_indexes

            user_indexes = {idx["name"] for idx in insp.get_indexes("user_accounts")}
            assert "ix_user_accounts_role_id" in user_indexes

            visit_fks = {fk["name"] for fk in insp.get_foreign_keys("visits")}
            assert "fk_visits_patient_id" in visit_fks

            with engine.connect() as conn:
                ctx = MigrationContext.configure(conn)
                diffs = compare_metadata(ctx, Base.metadata)
                non_trgm = [
                    d
                    for d in diffs
                    if not (isinstance(d, tuple) and d[0] == "add_index" and d[1].name.endswith("_trgm"))
                ]
                assert non_trgm == [], f"Unexpected schema drift after 0025: {non_trgm}"
        finally:
            engine.dispose()

        # Verify downgrade back to 0022 and re-upgrade to head
        down_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                "alembic.ini",
                "downgrade",
                "0022_security_must_change_password",
            ],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert down_proc.returncode == 0, f"downgrade failed:\n{down_proc.stdout}\n{down_proc.stderr}"

        reup_proc = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "head"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert reup_proc.returncode == 0, f"re-upgrade failed:\n{reup_proc.stdout}\n{reup_proc.stderr}"

        # Check offline PostgreSQL SQL generation for CONCURRENTLY, pg_trgm, and NOT VALID + VALIDATE
        pg_env = os.environ.copy()
        pg_env["APP_ENV"] = "development"
        pg_env["DEBUG"] = "true"
        pg_env["DATABASE_URL"] = "postgresql+asyncpg://hms_user:hms_password@localhost:5432/hms_db"
        sql_proc = subprocess.run(
            [
                sys.executable,
                "-m",
                "alembic",
                "-c",
                "alembic.ini",
                "upgrade",
                "0022_security_must_change_password:head",
                "--sql",
            ],
            cwd=str(BACKEND_DIR),
            env=pg_env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert sql_proc.returncode == 0, f"pg sql failed:\n{sql_proc.stderr}"
        sql_out = sql_proc.stdout
        assert "CREATE INDEX CONCURRENTLY IF NOT EXISTS" in sql_out
        assert "WHERE is_deleted = false" in sql_out
        assert "CREATE EXTENSION IF NOT EXISTS pg_trgm" in sql_out
        assert "USING gin" in sql_out
        assert "ON DELETE RESTRICT NOT VALID" in sql_out
        assert "VALIDATE CONSTRAINT" in sql_out
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)

    # Keep Config imported/referenced cleanly
    assert Config is not None and command is not None


def test_check_orphans_script_detects_and_reports_orphans() -> None:
    """scripts/check_orphans.py exits 0 on clean DB and exits 1 with report (no mutation) on orphans."""
    with tempfile.NamedTemporaryFile(suffix=".db", delete=False) as tmp:
        db_path = tmp.name

    try:
        env = os.environ.copy()
        env["APP_ENV"] = "development"
        env["DEBUG"] = "true"
        env["DATABASE_URL"] = f"sqlite+aiosqlite:///{db_path.replace(chr(92), '/')}"
        up = subprocess.run(
            [sys.executable, "-m", "alembic", "-c", "alembic.ini", "upgrade", "0024_pg_trgm_patient_search"],
            cwd=str(BACKEND_DIR),
            env=env,
            capture_output=True,
            text=True,
            check=False,
        )
        assert up.returncode == 0, up.stderr

        clean = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "check_orphans.py"), "--database-url", f"sqlite:///{db_path}"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert clean.returncode == 0, f"{clean.stdout}\n{clean.stderr}"
        assert "0 orphan rows" in clean.stdout

        # Inject an orphan visit row referencing a non-existent patient_id
        engine = create_engine(f"sqlite:///{db_path}")
        try:
            with engine.begin() as conn:
                conn.execute(
                    text(
                        "INSERT INTO visits (id, created_at, updated_at, is_deleted, visit_code, "
                        "patient_id, visit_type, booking_mode, urgency, status, symptoms) "
                        "VALUES (:id, CURRENT_TIMESTAMP, CURRENT_TIMESTAMP, 0, 'ORPHAN-VIS-1', "
                        ":pat_id, 'OPD', 'walk_in', 'routine', 'hold', '[]')"
                    ),
                    {"id": str(uuid.uuid4()), "pat_id": str(uuid.uuid4())},
                )
        finally:
            engine.dispose()

        dirty = subprocess.run(
            [sys.executable, str(REPO_ROOT / "scripts" / "check_orphans.py"), "--database-url", f"sqlite:///{db_path}"],
            cwd=str(REPO_ROOT),
            capture_output=True,
            text=True,
            check=False,
        )
        assert dirty.returncode == 1
        assert "fk_visits_patient_id: 1 orphan row(s)" in dirty.stderr

        # Verify script did NOT delete or modify the orphan row
        engine = create_engine(f"sqlite:///{db_path}")
        try:
            with engine.connect() as conn:
                cnt = conn.execute(text("SELECT COUNT(*) FROM visits")).scalar_one()
                assert cnt == 1
        finally:
            engine.dispose()
    finally:
        if os.path.exists(db_path):
            os.remove(db_path)


@pytest.mark.postgres
@pytest.mark.asyncio
async def test_postgres_alembic_check_and_fk_restrict(
    client: AsyncClient,
    db_session: AsyncSession,
    auth_headers_for,
) -> None:
    """Verify `alembic check` passes on PostgreSQL 16 and ON DELETE RESTRICT blocks deleting referenced patient."""
    if not settings.TEST_DATABASE_URL.startswith("postgresql"):
        pytest.skip("Postgres-only migration/FK test skipped on SQLite")

    env = os.environ.copy()
    env["DATABASE_URL"] = settings.TEST_DATABASE_URL
    chk = subprocess.run(
        [sys.executable, "-m", "alembic", "-c", "alembic.ini", "check"],
        cwd=str(BACKEND_DIR),
        env=env,
        capture_output=True,
        text=True,
        check=False,
    )
    assert chk.returncode == 0, f"alembic check failed:\n{chk.stdout}\n{chk.stderr}"

    front_desk = await auth_headers_for("front_desk")
    p = (
        await client.post(
            "/api/v1/patients",
            headers=front_desk,
            json={"phone": "9812345670", "full_name": "FK Restrict Patient", "gender": "male"},
        )
    ).json()

    pat_row = await db_session.get(Patient, uuid.UUID(p["id"]))
    assert pat_row is not None
    await db_session.delete(pat_row)
    with pytest.raises(IntegrityError):
        await db_session.flush()
    await db_session.rollback()
