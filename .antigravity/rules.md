# Antigravity Rules — Roshan Multispeciality Hospital HMS

## 1. Source of Truth
- `HMS_Workflow_and_Architecture.pdf` (also copied to `docs/HMS_Workflow_and_Architecture.pdf`) is the authoritative specification for workflows, roles, IDs, API endpoints (section 17), data model (section 18), notification recipients (section 16), and AI safety (section 15).
- Ambiguities are resolved with the simplest compliant design and documented in `docs/ASSUMPTIONS.md`.

## 2. Backend Architecture & Module Boundaries
- FastAPI + SQLAlchemy 2.0 async + Alembic + PostgreSQL 16 + Redis + Celery + pytest.
- Core shared infrastructure lives in `backend/app/core/` (`config`, `db`, `security`, `audit`, `ids`, `deps`, `events`).
- Domain modules live in `backend/app/modules/<name>/{models.py, schemas.py, router.py, service.py}`.
- **Strict isolation:** Modules MUST communicate only through service functions or the event bus (`app/core/events.py`). Never import another module's `models.py` directly.
- All REST endpoints live under `/api/v1`. WebSockets live at `/ws/queue`, `/ws/beds`, `/ws/alarms` backed by Redis pub/sub.

## 3. Data & Security Rules
- Every table uses a `UUID` primary key plus human-readable sequential IDs (`PAT-`, `VIS-`, `RX-`, `LAB-`, `RAD-`, `ADM-`, `BILL-`, `INV-`) backed by PostgreSQL sequences.
- **No hard deletes:** All domain models inherit `SoftDeleteMixin` (`is_deleted`, `deleted_at`, `deleted_by`) and UTC timestamps (`created_at`, `updated_at`).
- Every clinical table must include `patient_id` and `visit_id`.
- Every create, update, delete, and clinical read must write an entry to `audit_logs` (`user_id`, `action`, `entity_type`, `entity_id`, `before`, `after`, `ip_address`, `created_at`).
- Never store payment card numbers or sensitive raw card data.
- Every endpoint must enforce authentication and `require_permission(...)` (except explicit public/webhook/health endpoints). Patients may only read/act on their own records.

## 4. AI Safety & Clinical Thresholds
- **AI suggests; humans decide.** Every AI invocation stores its inputs, `model_version`, timestamp, and the human user who confirmed or overridden it.
- AI never triggers automatic clinical action. Critical flags raise human alerts only.
- All placeholder clinical thresholds (vitals, lab reference/critical limits, NEWS2 ICU thresholds) must be admin-configurable and labeled `"REQUIRES CLINICAL SIGN-OFF"`.

## 5. External Providers Behind Interfaces
- Payment gateway, WhatsApp provider, email provider, triage engine, wait-time estimator, early-warning score, forecaster, S3 storage, and accounting sync must sit behind abstract interfaces with working mock or rule-based implementations.

## 6. Frontend Conventions
- Next.js 14 (App Router), TypeScript, Tailwind CSS, shadcn/ui, `recharts`, `next-intl` (`en`, `hi`, `gu`).
- **No hardcoded UI strings:** Every visible label, message, and error state must use `next-intl` translation keys across `en.json`, `hi.json`, and `gu.json`.
- API calls must use the typed client generated from the backend OpenAPI schema (`frontend/src/lib/api.ts`).

## 7. Testing & Definition of Done
- Every endpoint requires at least one happy-path test and one permission-denied test.
- No secrets committed; `.env.example` stays synchronized with `core/config.py`.
- After each milestone: run migrations, tests, and builds, fix failures, commit with `M<n>: <name>`, print summary, and await approval.
