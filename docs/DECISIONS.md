# Architecture & Stack Decisions

## 1. Monorepo Structure
- Single repository containing `backend/` (FastAPI + Celery), `frontend/` (Next.js 14), `docs/`, and `infra/`.

## 2. Backend Stack
- **Framework:** Python + FastAPI (REST under `/api/v1`, OpenAPI schema exported for frontend codegen).
- **ORM & Migrations:** SQLAlchemy 2.0 (async via `asyncpg`) + Alembic async migrations.
- **Connection Pool Sizing:** Configured via `DB_POOL_SIZE` (default `10`), `DB_MAX_OVERFLOW` (`10`), `DB_POOL_TIMEOUT` (`10s`), `DB_POOL_RECYCLE` (`1800s`). Always provision `workers * (DB_POOL_SIZE + DB_MAX_OVERFLOW) < postgres max_connections`. WebSocket handlers never hold `Depends(get_db)` sessions open across socket lifetime; authentication and initial snapshots use short-lived sessions that immediately return connections to the pool.
- **Database:** PostgreSQL 16.
- **Cache, Pub/Sub & Background Jobs:** Redis + Celery worker + Celery beat.
- **WebSockets:** Native FastAPI WebSockets (`/ws/queue`, `/ws/beds`, `/ws/alarms`) fanned out via Redis pub/sub.
- **Testing:** `pytest` + `pytest-asyncio` + `httpx.AsyncClient`.

## 3. Data & Audit Model
- **Primary Keys:** UUIDv4 primary keys on all tables.
- **Business IDs:** PostgreSQL sequences formatted as `PREFIX-000001` (`PAT-`, `VIS-`, `RX-`, `LAB-`, `RAD-`, `ADM-`, `BILL-`, `INV-`).
- **Soft Delete & Time:** `is_deleted` boolean + UTC `created_at` / `updated_at` / `deleted_at` timestamps everywhere.
- **Clinical Linkage:** Every clinical entity carries both `patient_id` and `visit_id`.
- **Audit Logging:** Mandatory `audit_logs` records for create, update, delete, and clinical read actions.
- **Module Decoupling:** Cross-module interactions happen strictly via service-layer functions and the Redis/in-process event bus, never cross-module SQLAlchemy model imports.

## 4. Security & Privacy
- JWT access + refresh tokens, role-based permission checks (`require_permission`), account lockout after failed attempts, patient self-access enforcement.
- Payment card numbers are never stored in HMS databases.

## 5. AI & Clinical Governance
- AI services (Triage, Wait-time, Lab calculations, Radiology measurements, ICU EWS, Forecasting) are strictly decision-support, stored with inputs, `model_version`, timestamp, and human decision (`confirmed` / `overridden`).
- Default clinical thresholds are configurable via admin settings and annotated `"REQUIRES CLINICAL SIGN-OFF"`.

## 6. Frontend Stack
- Next.js 14 (App Router), TypeScript, Tailwind CSS, shadcn/ui, `recharts`.
- `next-intl` supporting English (`en`), Hindi (`hi`), and Gujarati (`gu`) with zero hardcoded UI strings.
- Typed API client generated from `/openapi.json`.
