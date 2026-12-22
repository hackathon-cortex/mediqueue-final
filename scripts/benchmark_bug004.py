"""Synthetic scale benchmark for BUG-004 (100k patients / 300k visits / 1M audit rows + EXPLAIN ANALYZE).

Usage (against PostgreSQL 16):
    python scripts/benchmark_bug004.py --database-url postgresql+psycopg2://hms_user:hms_password@localhost:5432/hms_db
"""

from __future__ import annotations

import argparse
import os
import sys
import uuid
from datetime import date, datetime, timedelta, timezone
from pathlib import Path

from sqlalchemy import create_engine, text


def _sync_url(raw_url: str) -> str:
    return raw_url.replace("+asyncpg", "+psycopg2").replace("+aiosqlite", "")


def seed_scale_dataset(
    database_url: str,
    *,
    num_patients: int = 100_000,
    num_visits: int = 300_000,
    num_audit_logs: int = 1_000_000,
) -> None:
    """Bulk-insert synthetic benchmark rows using PostgreSQL generate_series for speed."""
    engine = create_engine(_sync_url(database_url))
    now = datetime.now(timezone.utc)
    today = date.today()
    try:
        with engine.begin() as conn:
            existing = conn.execute(
                text("SELECT COUNT(*) FROM patients WHERE patient_code LIKE 'BENCH-PAT-%'")
            ).scalar_one()
            if existing >= num_patients:
                print(f"Benchmark dataset already seeded ({existing} BENCH-PAT rows).")
                return

            doc_id = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO staff (id, created_at, updated_at, is_deleted, staff_code, "
                    "full_name, role_name, department, phone, status) "
                    "VALUES (:id, :now, :now, false, :code, 'Bench Doctor', 'doctor', 'OPD', '9000000000', 'active') "
                    "ON CONFLICT DO NOTHING"
                ),
                {"id": doc_id, "now": now, "code": f"BENCH-STF-{doc_id.hex[:6]}"},
            )
            bed_id = uuid.uuid4()
            conn.execute(
                text(
                    "INSERT INTO beds (id, created_at, updated_at, is_deleted, bed_code, "
                    "ward_name, bed_type, floor_number, equipment, daily_charge, status, is_active) "
                    "VALUES (:id, :now, :now, false, :code, 'ICU-BENCH', 'ICU', 1, '[]', 2500.00, 'available', true) "
                    "ON CONFLICT DO NOTHING"
                ),
                {"id": bed_id, "now": now, "code": f"BENCH-BED-{bed_id.hex[:6]}"},
            )

            print(f"Seeding {num_patients} patients...")
            conn.execute(
                text(
                    "INSERT INTO patients (id, created_at, updated_at, is_deleted, patient_code, "
                    "phone, is_temporary, full_name, gender, allergies, chronic_conditions, current_medicines) "
                    "SELECT gen_random_uuid(), :now, :now, false, "
                    "'BENCH-PAT-' || LPAD(g::text, 7, '0'), "
                    "'98' || LPAD((g % 100000000)::text, 8, '0'), "
                    "false, 'Benchmark Patient ' || g::text, 'other', '[]'::json, '[]'::json, '[]'::json "
                    "FROM generate_series(1, :n) AS g "
                    "ON CONFLICT (patient_code) DO NOTHING"
                ),
                {"now": now, "n": num_patients},
            )

            print(f"Seeding {num_visits} visits...")
            conn.execute(
                text(
                    "WITH pat_ids AS ("
                    "  SELECT id, row_number() OVER (ORDER BY id) AS rn "
                    "  FROM patients WHERE patient_code LIKE 'BENCH-PAT-%' LIMIT :np"
                    ") "
                    "INSERT INTO visits (id, created_at, updated_at, is_deleted, visit_code, "
                    "patient_id, doctor_id, visit_type, booking_mode, urgency, status, symptoms) "
                    "SELECT gen_random_uuid(), :now, :now, false, "
                    "'BENCH-VIS-' || LPAD(g::text, 8, '0'), "
                    "p.id, :doc_id, 'OPD', 'walk_in', 'routine', "
                    "CASE WHEN g % 5 = 0 THEN 'completed' ELSE 'checked_in' END, '[]'::json "
                    "FROM generate_series(1, :nv) AS g "
                    "JOIN pat_ids p ON p.rn = ((g - 1) % :np) + 1 "
                    "ON CONFLICT (visit_code) DO NOTHING"
                ),
                {"now": now, "np": num_patients, "nv": num_visits, "doc_id": doc_id},
            )

            print("Seeding queue_tokens, bills, and icu_readings sample rows...")
            conn.execute(
                text(
                    "WITH vis AS (SELECT id, patient_id, row_number() OVER (ORDER BY id) AS rn "
                    "FROM visits WHERE visit_code LIKE 'BENCH-VIS-%' LIMIT 50000) "
                    "INSERT INTO queue_tokens (id, created_at, updated_at, is_deleted, token_number, "
                    "token_display, visit_id, patient_id, doctor_id, queue_date, queue_type, urgency, "
                    "priority_rank, status, estimated_wait_minutes) "
                    "SELECT gen_random_uuid(), :now, :now, false, v.rn, 'B-' || v.rn, "
                    "v.id, v.patient_id, :doc_id, :today, 'fresh', 'routine', 3, 'waiting', 10 FROM vis v"
                ),
                {"now": now, "doc_id": doc_id, "today": today},
            )

            conn.execute(
                text(
                    "WITH vis AS (SELECT id, patient_id, row_number() OVER (ORDER BY id) AS rn "
                    "FROM visits WHERE visit_code LIKE 'BENCH-VIS-%' LIMIT 50000) "
                    "INSERT INTO bills (id, created_at, updated_at, is_deleted, bill_code, visit_id, "
                    "patient_id, status, subtotal, tax_total, discount_total, net_total, paid_total, "
                    "refunded_total, balance_due, is_emergency) "
                    "SELECT gen_random_uuid(), :now, :now, false, 'BENCH-BILL-' || v.rn, v.id, "
                    "v.patient_id, 'open', 500, 0, 0, 500, 0, 0, 500, false FROM vis v "
                    "ON CONFLICT DO NOTHING"
                ),
                {"now": now},
            )

            print(f"Seeding {num_audit_logs} audit_logs rows...")
            conn.execute(
                text(
                    "INSERT INTO audit_logs (id, action, entity_type, created_at) "
                    "SELECT gen_random_uuid(), 'read', 'patient', :now - (g || ' seconds')::interval "
                    "FROM generate_series(1, :na) AS g"
                ),
                {"now": now - timedelta(seconds=1), "na": num_audit_logs},
            )
            conn.execute(text("ANALYZE"))
    finally:
        engine.dispose()


def run_explains(database_url: str) -> None:
    """Execute EXPLAIN (ANALYZE, BUFFERS) on core hot queries."""
    engine = create_engine(_sync_url(database_url))
    queries = {
        "patient_search_trgm": (
            "SELECT id, patient_code, full_name FROM patients "
            "WHERE is_deleted = false AND (full_name ILIKE '%Patient 99%' OR phone LIKE '9800099%') LIMIT 25"
        ),
        "queue_active": (
            "SELECT id, token_display, status FROM queue_tokens "
            "WHERE is_deleted = false AND status = 'waiting' ORDER BY queue_date DESC LIMIT 50"
        ),
        "bills_by_patient": (
            "SELECT id, bill_code, balance_due FROM bills "
            "WHERE is_deleted = false AND status = 'open' LIMIT 50"
        ),
        "visits_active": (
            "SELECT id, visit_code, status FROM visits "
            "WHERE is_deleted = false AND status = 'checked_in' LIMIT 50"
        ),
        "icu_readings_latest": (
            "SELECT id, bed_id, recorded_at FROM icu_readings "
            "WHERE is_deleted = false ORDER BY recorded_at DESC LIMIT 50"
        ),
    }
    try:
        with engine.connect() as conn:
            for name, sql in queries.items():
                print(f"\n=== EXPLAIN (ANALYZE, BUFFERS): {name} ===")
                rows = conn.execute(text(f"EXPLAIN (ANALYZE, BUFFERS) {sql}")).scalars().all()
                for line in rows:
                    print(line)
    finally:
        engine.dispose()


def main() -> int:
    parser = argparse.ArgumentParser(description="Seed scale benchmark & capture EXPLAIN ANALYZE plans.")
    parser.add_argument("--database-url", default=os.environ.get("DATABASE_URL", ""))
    parser.add_argument("--patients", type=int, default=100_000)
    parser.add_argument("--visits", type=int, default=300_000)
    parser.add_argument("--audit-logs", type=int, default=1_000_000)
    parser.add_argument("--explain-only", action="store_true")
    args = parser.parse_args()

    db_url = args.database_url.strip()
    if not db_url:
        backend_dir = Path(__file__).resolve().parents[1] / "backend"
        sys.path.insert(0, str(backend_dir))
        os.environ.setdefault("APP_ENV", "development")
        from app.core.config import settings

        db_url = settings.DATABASE_URL

    if not args.explain_only:
        seed_scale_dataset(
            db_url,
            num_patients=args.patients,
            num_visits=args.visits,
            num_audit_logs=args.audit_logs,
        )
    run_explains(db_url)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
