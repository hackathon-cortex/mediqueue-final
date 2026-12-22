# Medique HMS — Hardening Change Audit (Phase 0 & Phase 1)

**Generated:** 2026-12-22  
**Branch:** `main`  
**Committed Baseline Range:** `ee1c2db` (`chore(phase0)`) through `ab0d3ef` (`fix(BUG-008,BUG-012,BUG-019,BUG-021)`) — **92 files changed (+7,695 / -428 lines)** across 7 commits.  
**Uncommitted Working Tree (Phase 1.7 & Phase 1.8):** **22 files** (**21 modified**, **1 added**: `backend/tests/test_bug010_bug013.py`; **+562 / -57 lines** on tracked files), left uncommitted per user instruction for consolidated review/commit.

---

## 1. Latest Verified Gate Metrics

| Check | Command / Scope | Observed Result |
|---|---|---|
| Backend lint | `python -m ruff check app tests` | `All checks passed!` |
| Module boundary check | Cross-module `*.models` import scan | `CROSS_MODEL_IMPORTS: 0` |
| Schema parity (temp SQLite) | `alembic upgrade head` (`0001`–`0027`) + `compare_metadata` | `NON-TRGM DIFFS: 0` |
| Postgres offline DDL | `alembic upgrade head --sql` | `PG_SQL_OK` |
| Backend test suite | `pytest -q` (SQLite mode) | `88 passed, 5 skipped, 3 warnings in 331.49s` *(5 `@pytest.mark.postgres` tests skipped locally because `TEST_DATABASE_URL` is unset)* |
| OpenAPI & TS client | `docs/openapi.json` + `npm run gen:api` | Generated cleanly (`src/lib/api.schema.d.ts`) |
| Frontend checks | `npm run typecheck && npm run lint && npm run build` | Exited `0` (`✔ No ESLint warnings or errors`, all routes built) |
| Locale key parity | `en.json`, `hi.json`, `gu.json` key comparison | `LOCALE_KEYS 864 864 864` |

---

## 2. Phase-by-Phase File Change Log

### Phase 0 — CI, Offline Fonts & Hygiene (`ee1c2db`)
- **Added**
  - `.github/workflows/ci.yml` — CI workflow for `postgres:16` and `redis:7` (`alembic upgrade head`, `alembic check`, `pytest`, `ruff check`, `npm ci && typecheck && lint && build`).
  - `frontend/src/fonts/dm-sans-latin-wght-normal.woff2` — Self-hosted DM Sans font (`BUG-018`).
  - `frontend/src/fonts/jetbrains-mono-latin-wght-normal.woff2` — Self-hosted JetBrains Mono font (`BUG-018`).
  - `frontend/src/fonts/sora-latin-wght-normal.woff2` — Self-hosted Sora font (`BUG-018`).
- **Modified**
  - `Makefile` — Added `test-pg` target for Alembic-migrated PostgreSQL runs.
  - `backend/alembic/env.py` — Fixed duplicate Alembic logging propagation.
  - `backend/app/modules/appointments/router.py` — Hygiene cleanup (`ruff` unused import removal).
  - `backend/tests/conftest.py` — Added `TEST_DATABASE_URL` PostgreSQL migration test mode (`alembic upgrade head`, table truncation per test) alongside SQLite fast-path.
  - `backend/tests/test_phase5_cancellation.py` — Hygiene cleanup (`ruff`).
  - `frontend/src/app/[locale]/layout.tsx` — Switched from `next/font/google` to offline `next/font/local`.
  - `docs/AUDIT_REPORT.md`, `docs/PROGRESS.md` — Synced counts and Phase 0 baseline status.
- **Deleted**
  - `backend/test_error.txt` — Removed stale log artifact.

---

### Phase 1.1 — WebSocket DB Pool Exhaustion (`898d484` — `BUG-001`)
- **Added**
  - `backend/tests/test_ws_pool.py` — Postgres-marked pool starvation regression test (pool size `2`, overflow `0`, 10 open sockets + REST check).
  - `scripts/ws_flood.py` — Load-verification script to open concurrent WS connections and measure REST p50/p95.
- **Modified**
  - `.env.example`, `backend/app/core/config.py` — Added `DB_POOL_SIZE`, `DB_MAX_OVERFLOW`, `DB_POOL_TIMEOUT`, `DB_POOL_RECYCLE`, and `WS_MAX_CONNECTIONS_PER_USER`.
  - `backend/app/core/db.py` — Applied engine pool configuration (`pool_size`, `max_overflow`, `pool_timeout`, `pool_recycle`).
  - `backend/app/core/deps.py`, `backend/app/main.py` — Removed long-lived `Depends(get_db)` from all 5 WebSocket handlers (`/ws/queue`, `/ws/beds`, `/ws/alarms`, `/ws/admin`, `/ws/slots`); `authenticate_websocket` and `/ws/alarms` initial snapshot now open and immediately exit short-lived sessions.
  - `backend/app/core/events.py` — Enforced `WS_MAX_CONNECTIONS_PER_USER` per user in `LocalWebSocketHub.connect` (closes with `4429`).
  - `docs/DECISIONS.md` — Documented worker pool budgeting formula (`workers * (DB_POOL_SIZE + DB_MAX_OVERFLOW) < max_connections`).

---

### Phase 1.2 — Alembic ↔ Model Drift (`8f0b93e` — `BUG-002`)
- **Added**
  - `backend/alembic/versions/0021_fix_patient_identity_drift.py` — Idempotent migration adding nullable `patient_registrations.issued_by` and `patient_aliases.created_by`.
  - `backend/tests/test_migrations_bug002.py` — Identity flow, renewal, alias, and Postgres migration parity tests.
- **Modified**
  - `backend/app/modules/patients/models.py` — Kept nullable legacy `0017` columns (`renewed_by`, `source_patient_id`, `merged_by`, `merged_at`) aligned with models.
  - `docs/DECISIONS.md` — Recorded decision to retain legacy nullable `0017` columns rather than dropping them in this release.

---

### Phase 1.3 — Secrets, Defaults & Seed Password Change (`9d1924d` — `BUG-003`)
- **Added**
  - `backend/alembic/versions/0022_security_must_change_password.py` — Added `user_accounts.must_change_password`.
  - `backend/tests/test_security_bug003.py` — Production startup validator, webhook secret separation, biometric constant-time check, `/docs` gating, and forced password change tests.
- **Modified**
  - `.env.example`, `backend/app/core/config.py` — Defaulted `APP_ENV="production"` and `DEBUG=False`, added `SEED_DEFAULT_PASSWORD` and `MOCK_WEBHOOK_SECRET`, added `model_validator` rejecting insecure defaults/placeholders in production.
  - `backend/app/core/deps.py` — Exposed `must_change_password` on `CurrentUser`.
  - `backend/app/main.py` — Disabled `/docs`, `/redoc`, and `/openapi.json` when `APP_ENV == "production"`.
  - `backend/app/modules/auth/models.py`, `router.py`, `schemas.py`, `service.py` — Added `must_change_password`, `POST /api/v1/auth/change-password` (verifies current password, audits, revokes existing refresh tokens).
  - `backend/app/modules/billing/gateway.py` — Removed `or settings.SECRET_KEY` fallback; requires `RAZORPAY_WEBHOOK_SECRET` (or `MOCK_WEBHOOK_SECRET` outside production).
  - `backend/app/modules/staff/ops_service.py` — Switched biometric device key comparison to `hmac.compare_digest`.
  - `backend/seed/seed_core.py` — Refuses default seed password in production; marks seeded users `must_change_password=True`.
  - `backend/tests/conftest.py`, `test_m19_e2e_and_security.py`, `test_m6_billing.py`, `test_phase3_concurrency.py` — Updated test fixtures/helpers for `MOCK_WEBHOOK_SECRET` and dev env defaults.
  - `docs/API_CONTRACT.md`, `docs/openapi.json`, `frontend/src/lib/api.schema.d.ts` — Added `POST /api/v1/auth/change-password`.
  - `frontend/src/app/[locale]/login/page.tsx`, `frontend/src/features/reception/ReceptionConsole.tsx`, `frontend/src/lib/auth.tsx`, `frontend/src/locales/{en,hi,gu}.json` — Forced password-change workflow in Login / RouteGuard UI.

---

### Phase 1.4 — Indexes, `pg_trgm` Search & Validated Foreign Keys (`69864fd` — `BUG-004`)
- **Added**
  - `backend/alembic/versions/0023_missing_indexes.py` — Reconciled missing B-tree/FK indexes (`user_accounts.role_id`, `refresh_tokens.user_id`, `role_permissions.permission_id`), dropped duplicate/`is_deleted` single-column indexes, and added hot partial indexes (`WHERE is_deleted = false`).
  - `backend/alembic/versions/0024_pg_trgm_patient_search.py` — Added `pg_trgm` extension and GIN trigram indexes on `patients` (`full_name`, `patient_code`, `phone`) and `patient_aliases.alias_code` (PostgreSQL only).
  - `backend/alembic/versions/0025_foreign_keys.py` — Added `ON DELETE RESTRICT` foreign keys across all modules via `NOT VALID` + `VALIDATE CONSTRAINT`.
  - `backend/tests/test_migrations_bug004.py` — Metadata parity, offline SQL DDL checks, and Postgres `RESTRICT` / `alembic check` tests.
  - `scripts/check_orphans.py`, `scripts/benchmark_bug004.py` — Pre-FK orphan verification script and 100k-patient/300k-visit/1M-audit benchmark script.
- **Modified**
  - `backend/app/core/db.py` — Removed `index=True` on `SoftDeleteMixin.is_deleted`.
  - All 16 module `models.py` files (`admin`, `ai`, `appointments`, `auth`, `beds`, `billing`, `clinical`, `icu`, `lab`, `notifications`, `patients`, `pharmacy`, `prescriptions`, `radiology`, `scheduling`, `staff`) — Mirrored string-referenced `ForeignKey(..., ondelete="RESTRICT")`, partial indexes, and unique constraints while maintaining `CROSS_MODEL_IMPORTS=0`.
  - `backend/tests/test_phase3_concurrency.py` — Fixed synthetic `visit_id` to use a persisted visit row satisfying the new FKs.

---

### Phase 1.5 — Patient Self-Service Safety (`174fbb9` — `BUG-006`, `BUG-007`)
- **Added**
  - `backend/alembic/versions/0026_patient_self_service_safety.py` — Added `patients.preferred_language`, `patient_reported_updates` table, and partial unique index `uq_user_accounts_active_phone`.
  - `backend/tests/test_bug006_bug007.py` — Tests for staged clinical update review, 2-step phone change OTP, duplicate-phone `409`, verified `/auth/signup` & `/patients/claim`.
  - `frontend/src/features/patients/ReportedUpdatesPanel.tsx` — Clinician review queue for staged patient-reported clinical updates.
- **Modified**
  - `backend/app/core/security.py` — Added short-lived `phone_verification` token helpers.
  - `backend/app/modules/auth/models.py`, `schemas.py`, `service.py` — Required verified phone OTP token on `/auth/signup`, added duplicate phone check (`409`), and gated `link_user_patient_id` with `verified_claim=True`.
  - `backend/app/modules/notifications/service.py` — Fixed `None == None` ownership check in `mark_notification_read`.
  - `backend/app/modules/patients/models.py`, `router.py`, `schemas.py`, `service.py` — Restricted patient `PATCH /patients/{id}` to `address`/`emergency_contact`/`blood_group`/`preferred_language`; staged `allergies`/`chronic_conditions`/`current_medicines` into `patient_reported_updates`; added `GET /patients/reported-updates`, `POST /patients/reported-updates/{update_id}/decision`, `POST /patients/{id}/phone-change/{request,confirm}`, `POST /patients/claim`.
  - `backend/tests/conftest.py` and 9 existing test files (`test_m1_foundation.py`, `test_m3_patients.py`, `test_m5_appointments.py`, `test_m6_billing.py`, `test_m7_clinical.py`, `test_m8_triage.py`, `test_m10_pharmacy.py`, `test_migrations_bug002.py`, `test_phase4_realtime_alarms.py`, `test_phase5_cancellation.py`) — Updated signup/claim flows to pass verified OTP tokens.
  - `docs/API_CONTRACT.md`, `docs/openapi.json`, `frontend/src/lib/api.schema.d.ts` — Updated patient & auth API contracts.
  - `frontend/src/app/[locale]/login/page.tsx`, `frontend/src/features/clinical/DoctorConsole.tsx`, `frontend/src/features/portal/PatientPortal.tsx`, `frontend/src/features/reception/ReceptionConsole.tsx`, `frontend/src/lib/auth.tsx`, `frontend/src/locales/{en,hi,gu}.json` — Wired OTP signup, 2-step phone change, staged clinical updates panel, and clinician accept/reject UI.

---

### Phase 1.6 — Rate Limits, Trusted IP, WS Tickets & Token Family (`ab0d3ef` — `BUG-008`, `BUG-012`, `BUG-019`, `BUG-021`)
- **Added**
  - `backend/alembic/versions/0027_refresh_token_family.py` — Added `refresh_tokens.family_id` and `replaced_by_jti`.
  - `backend/app/core/ratelimit.py` — Redis sliding-window rate limiter (fail-closed `503` in prod on auth), single-use WS ticket store (`issue_ws_ticket`/`consume_ws_ticket`), and WS active-user cache.
  - `backend/tests/test_security_bug008_012_021.py` — Trusted proxy IP, fail-closed rate limit, single-use WS ticket / `?token=` rejection / heartbeat close, logout, and refresh-token reuse detection tests.
- **Modified**
  - `.env.example`, `backend/app/core/config.py` — Added `TRUSTED_PROXY_CIDRS` and `WS_TICKET_TTL_SECONDS`.
  - `backend/app/core/deps.py` — Trusted proxy `X-Forwarded-For` validation, removed WS `?token=` query auth, added `?ticket=` redemption and `is_ws_user_still_valid`.
  - `backend/app/core/events.py` — Added WS heartbeat expiration + user active-status re-validation (closes `4401`).
  - `backend/app/modules/auth/models.py`, `router.py`, `schemas.py`, `service.py` — Added `POST /api/v1/auth/logout`, `POST /api/v1/ws/ticket`, refresh-token family tracking & reuse revocation + `refresh_token_reuse_detected` audit, and Redis-backed auth rate limits.
  - `backend/tests/conftest.py` and 5 WS tests (`test_m5_appointments.py`, `test_m14_beds.py`, `test_m15_icu.py`, `test_m17_admin.py`, `test_phase4_realtime_alarms.py`) — Switched WS tests from `?token=` to `Authorization` header.
  - `docker-compose.prod.yml`, `infra/nginx/nginx.conf` — Enabled Uvicorn `--proxy-headers` and Nginx `/api/v1/auth/` `limit_req`.
  - `docs/API_CONTRACT.md`, `docs/openapi.json`, `frontend/src/lib/api.schema.d.ts`, `frontend/src/lib/auth.tsx`, `frontend/src/lib/ws.ts` — Wired `/api/v1/auth/logout` and `/api/v1/ws/ticket`.

---

### Phase 1.7 & Phase 1.8 — Search Privacy & Upload Hardening (Uncommitted in Working Tree — `BUG-010`, `BUG-013`)
- **Added (Untracked)**
  - `backend/tests/test_bug010_bug013.py` — Tests covering `>= 3` char search requirement (`422`), `403` precedence, pagination + `X-Total-Count`, `action="search"` audit log, `PatientSummary` role field minimisation (`lab_staff`, `radiologist`, `billing`, `bed_manager`, `pharmacist`), `LocalStorageService` `is_relative_to` check, `413` oversize rejection, `415` magic-byte rejection, and UUID object keys.
- **Modified (Uncommitted)**
  - `.env.example`, `backend/app/core/config.py` — Added `MAX_UPLOAD_BYTES` (default `52428800` / 50 MiB).
  - `backend/app/core/storage.py` — Replaced prefix string check with `Path.is_relative_to(self.base_path)`.
  - `backend/app/modules/patients/router.py`, `schemas.py`, `service.py` — Enforced `>= 3`-char filter for staff (`422`), `limit`/`offset` pagination + `X-Total-Count`, `action="search"` audit entry, `PatientSummary` DTO for support roles (`lab_staff`, `lab_doctor`, `radiology_staff`, `radiologist`, `billing`, `bed_manager`, `pharmacist`), and `list_canonical_patient_phones` for seeding.
  - `backend/app/modules/radiology/router.py`, `service.py` — Chunk-streamed uploads capped at `MAX_UPLOAD_BYTES` (`413`), magic-byte validation (`DICM` @ 128, JPEG, PNG, PDF -> `415`), ignored client `Content-Type`/paths, and generated UUID object keys.
  - `backend/seed/seed_demo.py` — Used `list_canonical_patient_phones(db)` instead of unfiltered `search_patients`.
  - `backend/tests/test_m12_radiology.py`, `test_m19_e2e_and_security.py`, `test_ws_pool.py`, `scripts/ws_flood.py` — Updated test fixtures to valid DICOM header bytes and `>= 3`-char search terms.
  - `docs/API_CONTRACT.md`, `docs/openapi.json`, `frontend/src/lib/api.schema.d.ts` — Updated patient search/get response unions (`PatientRead | PatientSummary`).
  - `frontend/src/features/reception/ReceptionConsole.tsx`, `frontend/src/locales/{en,hi,gu}.json` — Removed empty mount search and guarded search/merge queries (`>= 3` chars + `searchMinCharsError` in `en`/`hi`/`gu`).
  - `infra/nginx/nginx.conf` — Set `client_max_body_size 55M;`.

---

## 3. Remaining Work (Post-Phase 1)

- **Pending Git Action:** Commit Phase 1.7 (`BUG-010`) and Phase 1.8 (`BUG-013`) working-tree changes after review.
- **Pending Live PostgreSQL/Redis Verification:** Run `make test-pg` (5 `@pytest.mark.postgres` concurrency/FK/pool tests) and `python scripts/ws_flood.py` against live PostgreSQL + Redis.
- **Hardening Phases 2–7 (Not Yet Started):** Backend & DB performance (`BUG-005`, `BUG-009`, `BUG-011`, `BUG-014`, `BUG-015`, `BUG-020`, N+1 query budgets), frontend performance (`WsProvider`, dynamic Recharts, timer isolation), workflow/validation hardening, observability/infra, and final verification.
