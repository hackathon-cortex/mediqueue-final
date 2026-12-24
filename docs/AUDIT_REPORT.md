# Roshan Multispeciality Hospital HMS — Project Audit Report

**Audit Date:** 2026-12-22  
**Repository State:** `main` branch (`9f1c96f` + Hardening Phase 0; `M0`–`M19`, `P1`–`P5`, and Hardening Phase 0 complete)  
**Source Specification:** `docs/HMS_Workflow_and_Architecture.pdf` & `docs/MASTER_PROMPT.md`

---

## 1. Work Done Till Now (100% of Planned Software Milestones M0–M19 Complete)

### Verified Codebase & Build Metrics

- **Git History:** 21 milestone commits (`M0` Bootstrap -> `M1` Foundation -> `M2` Frontend shell -> `M3` Patients -> `M4` Scheduling -> `M5` Appointments/Queue -> `U` Frontend Catch-up -> `M6` Billing -> `M7` Clinical -> `M8` AI Triage -> `M9` Notifications -> `M10` Prescriptions/Pharmacy -> `M11` Lab -> `M12` Radiology -> `M13` Review Scheduling -> `M14` Beds/Admission -> `M15` ICU -> `M16` Staff Ops -> `M17` Admin Command Centre -> `M18` Patient Portal PWA -> `M19` Integration & Release).
- **Backend Modules (16):** `auth`, `staff`, `patients`, `scheduling`, `appointments`, `clinical`, `ai`, `prescriptions`, `pharmacy`, `billing`, `notifications`, `lab`, `radiology`, `beds`, `icu`, `admin`.
- **Module Boundary Audit:** `0` cross-module `models.py` imports (`CROSS_MODEL_IMPORTS=0`); all cross-module calls go strictly through `service.py` DTO helpers or `event_bus`.
- **Database Migrations:** **20** Alembic revisions (`0001_m1_foundation.py` through `0020_phase4_realtime_alarms.py`); `alembic upgrade head --sql` compiles cleanly across all 20 revisions.
- **API Surface:** **138** REST paths / **164** operations under `/api/v1` documented in `docs/API_CONTRACT.md` and `docs/openapi.json`, plus **5** WebSocket streams (`/ws/queue`, `/ws/beds`, `/ws/alarms`, `/ws/admin`, `/ws/slots`).
- **Frontend Pages (17 `page.tsx` routes + downtime, `0` placeholders remaining):** `/`, `/[locale]`, `/login`, `/kiosk`, `/reception`, `/nurse`, `/doctor`, `/pharmacy`, `/lab`, `/radiology`, `/beds`, `/housekeeping`, `/icu`, `/billing`, `/admin`, `/portal`, `/downtime`.
- **Translations & PWA:** Synchronized `en.json`, `hi.json`, `gu.json` (825 keys each); self-hosted offline `next/font/local` fonts; installable Patient Portal PWA (`public/manifest.json`, `public/icon.svg`, `public/sw.js`).
- **Tests (`pytest -q`):** **72** tests across **23** test files (**69 passed, 3 skipped** on async SQLite; `@pytest.mark.postgres` concurrency tests run on PostgreSQL via Alembic migrations in CI / `make test-pg`).

### Module-by-Module Implementation Status

| Area                                                 | Status   | Key Implemented Capabilities                                                                                                                                                                                                                                                                                                                    |
| ---------------------------------------------------- | -------- | ----------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| Core & Auth (`M1`)                                   | Complete | `BaseModelMixin` (UUID + `is_deleted` + UTC timestamps), `PAT-`/`VIS-`/`RX-`/`LAB-`/`RAD-`/`ADM-`/`BILL-`/`INV-`/`STF-` IDs, audit logs (`GET /audit-logs`), 14 roles + 5 admin levels, JWT access/refresh, OTP login, biometric login stub, lockout, OTP/login `429` rate limiting                                                             |
| Patients & Scheduling (`M3`, `M4`)                   | Complete | Phone + `-01`/`-02` family suffix, allergies/chronic/meds, self-only access, history aggregate, rosters, leaves, duty status, slot generation (`free`/`held`/`booked`/`blocked`), covering-doctor suggestions                                                                                                                                   |
| Appointments, Queue & Triage (`M5`, `M8`)            | Complete | 10-min slot hold + Celery timeout expiry, priority queue (`critical` -> `report_review` -> `urgent` -> `fresh`/`walk_in`), `/ws/queue`, multilingual `TriageEngine` (`en`/`hi`/`gu`) + mandatory-reason override                                                                                                                                |
| Billing & Payments (`M6`)                            | Complete | Unified bill per visit via `add_charge`, configurable tariffs/GST, role/implant discount approvals, sequential immutable `INV-` PDFs & credit notes, `PaymentGateway` (Razorpay + mock) + HMAC idempotent webhook, cash/card/UPI-QR counter pay, refunds, cashier shift closing, Tally accounting stub                                          |
| Clinical, Notifications & Review (`M7`, `M9`, `M13`) | Complete | Nurse vitals + critical queue bump, consultations + multi-orders, Section 16 event-driven notifications (in-app, SMTP/mock, WhatsApp mock, Celery retries), Section 9 post-publication review queue + longitudinal trends                                                                                                                       |
| Prescriptions & Pharmacy (`M10`)                     | Complete | Versioned `RX-`, safety checks (allergy, interaction, duplicate, dose), doctor substitute approval, FEFO batch dispensing, PO/GRN/returns/write-offs, ward doses, walk-in sales                                                                                                                                                                 |
| Lab & Radiology (`M11`, `M12`)                       | Complete | Lab catalog, Code128 barcode PDF, raw-only guard, deterministic `lab-calc-v1` (eGFR, LDL, anion gap, indices) + `UNVERIFIED` critical alerts, lab-doctor verify/reject/publish; Radiology modalities/slots, mandatory arrival safety checklist, `ACC-` IDs, flag-controlled S3/local image storage, `rad-assist-v1`, radiologist verify/publish |
| Beds, Housekeeping & ICU (`M14`, `M15`)              | Complete | Bed state machine, best-fit suggestion, waiting list, monitor check-in, transfer split charges, discharge clearance + PDF, cleaning verification lock, daily bed-charge job, `/ws/beds`, NEWS2 scoring (`news2-v1`), controllable-clock L1/L2 escalation + `CODE BLUE`, `/ws/alarms`, nursing reports, SBAR handovers                           |
| Staff Ops, Admin & Portal (`M16`–`M18`)              | Complete | Biometric attendance (`X-Device-API-Key`) + overtime, ward nurse rosters, leave substitution + patient reassignment, `/admin/overview` + `/ws/admin`, 10 Recharts analytics dashboards + `seasonal-forecast-v1`, PDF/Excel exports, admin-level RBAC, patient feedback, PWA Patient Portal                                                      |
| Integration & Release Docs (`M19`)                   | Complete | `seed_demo.py` (50 patients + doctors/rosters + medicines + beds + tests + tariffs), `docker-compose.prod.yml`, `infra/nginx/nginx.conf`, `backup.sh`/`restore.sh`, `README.md`, `API_CONTRACT.md`, `docs/guides/ROLE_GUIDES.md`                                                                                                                |

---

## 2. How Much Work Is Left?

- **Planned Feature Build (M0–M19):** **0% remaining** — all 21 milestones (`M0`–`M19` + `U`) are implemented, tested, and committed.
- **Runtime / Production Cutover Readiness (Real Hardware & External Providers):** **~10–15% operational/integration cutover work remains** once Docker, PostgreSQL 16, Redis, live credentials, and medical governance sign-off are available:
  1. **PostgreSQL + Redis Live Verification (Blocked locally because Docker/PostgreSQL are not installed on this Windows machine):**
     - Run real PostgreSQL migrations (`alembic upgrade head`), native `nextval('seq_*')` sequences, Redis pub/sub WebSockets, Celery worker/beat schedules, and `pytest -v -m postgres` (`test_postgres_concurrent_dispense_never_negative`).
  2. **Mock/Stub Providers to Wire to Live Vendors (Currently Behind Working Mock/Rule Interfaces):**
     - **Payment Gateway:** Set `PAYMENT_GATEWAY_PROVIDER=razorpay` + live `RAZORPAY_KEY_ID`, `RAZORPAY_KEY_SECRET`, `RAZORPAY_WEBHOOK_SECRET` in `.env` (`backend/app/modules/billing/gateway.py`).
     - **WhatsApp Business API & SMTP:** Plug live WhatsApp provider & SMTP server credentials into `WHATSAPP_PROVIDER` / `EMAIL_PROVIDER` (`backend/app/modules/notifications/providers.py`).
     - **Accounting Export (Tally / Zoho):** Replace `MockAccountingProvider` stub (`backend/app/modules/billing/accounting.py`) with real hospital ERP/Tally XML/REST adapter.
     - **Object Storage (S3 / MinIO):** Enable `STORAGE_BACKEND=s3`, configure `S3_*` credentials, and add `boto3` if storing DICOM/radiology assets in S3 instead of local `./uploads` (`backend/app/core/storage.py`).
     - **Biometric Hardware & Bedside Monitors:** Point physical biometric terminals to `POST /api/v1/attendance/biometric` with rotated `BIOMETRIC_DEVICE_API_KEY`; later integrate HL7/FHIR monitor gateway with `POST /api/v1/icu/readings` and analyzer/PACS feeds with Lab/Radiology (per `docs/ASSUMPTIONS.md` items 5–6).
  3. **Clinical Sign-Off (`REQUIRES CLINICAL SIGN-OFF`):**
     - Medical Director review & approval of all placeholder clinical thresholds (OPD vitals ranges, ICU alarm limits & 120s escalation timer, NEWS2 trigger rules, lab reference/critical limits, drug interactions/max doses, triage keywords).
  4. **Production Security & TLS Hardening:**
     - Add SSL/TLS certificates (`443`) to `infra/nginx/nginx.conf`, rotate `SECRET_KEY` and `POSTGRES_PASSWORD`, set `APP_ENV=production` & `DEBUG=false`, and verify `infra/scripts/backup.sh` + `restore.sh` in staging.

---

## 3. What To Do Next (Exact Ordered Action Plan)

1. **Provision Docker / PostgreSQL 16 & Redis (Host or Staging Server):**
   ```bash
   cp .env.example .env   # update SECRET_KEY, POSTGRES_PASSWORD, BIOMETRIC_DEVICE_API_KEY
   make up
   make migrate
   make seed
   make seed-demo
   ```
2. **Run Full PostgreSQL & Concurrency Verification:**
   ```bash
   make test
   TEST_DATABASE_URL="postgresql+asyncpg://hms_user:hms_password@localhost:5432/hms_test_db" pytest -v -m postgres
   ```
3. **Walk Through the UI Smoke Test Across Roles (`http://localhost:3000`):**
   - Run through Reception (`/reception`) -> OPD Nurse (`/nurse`) -> Doctor (`/doctor`) -> Pharmacy (`/pharmacy`) -> Lab (`/lab`) -> Radiology (`/radiology`) -> Beds & ICU (`/beds`, `/icu`, `/housekeeping`) -> Billing (`/billing`) -> Admin (`/admin`) -> Patient Portal PWA (`/portal`).
4. **Complete Clinical Sign-Off in `/admin`:**
   - Have the Medical Director verify and save updated vital, lab critical, and ICU escalation settings (removing `"REQUIRES CLINICAL SIGN-OFF"` status once approved).
5. **Cut Over Live Credentials & Deploy Production Stack:**
   - Configure Razorpay, WhatsApp Business API, SMTP, S3/MinIO, and TLS certificates in `infra/nginx/nginx.conf`, then launch `docker compose -f docker-compose.prod.yml up -d --build` and schedule `./infra/scripts/backup.sh` via cron.


---

## 4. Phase 6 Update — Billing, Price History & Admission-Day Pricing (2026-12-23)

- **Resolved:**
  - Append-only `tariff_price_versions` table (`GET/POST /api/v1/tariffs/{id}/prices`, past `effective_from` rejected with `400`).
  - Bed-type rates moved into tariffs (`TAR-BED-GENERAL`, `TAR-BED-SEMI_PRIVATE`, `TAR-BED-PRIVATE`, `TAR-BED-ICU`, `TAR-BED-HDU`, `TAR-BED-ISOLATION`, `TAR-BED-EMERGENCY`) with `GET /api/v1/tariffs/bed-rates` showing open admissions still on older snapshots.
  - `admissions.price_snapshot` + `admitted_price_date` lock bed rates at admission for check-in, ward/ICU transfers, daily bed charges, and discharge.
  - Partial unique index `uq_final_invoice_per_bill` enforces one finalized `OPD` / `IPD_final` invoice per bill; `generate_invoice` is idempotent, rejects `void` bills (`409`), blocks `IPD_final` before discharge (`409`), and supports `supplementary` invoices for late charges.
  - `GET /api/v1/admissions/{id}/billing-preview` provides running bed-stay segments using admin-configurable `bed_stay_billing_policy` (`24h_block` + `grace_hours`, default `2`, marked `REQUIRES HOSPITAL DECISION`).
  - `discharge_admission` issues the single final `IPD_final` invoice automatically inside the discharge transaction.
  - New migration: `backend/alembic/versions/0028_phase6_billing_pricing.py` (old migrations untouched).
  - Also fixed local PostgreSQL schema drift discovered during login: widened `alembic_version.version_num` to `VARCHAR(128)` (for `0022_security_must_change_password`), added missing `patient_aliases.source_patient_id`, and upgraded DB to `0027` -> `0028`.
- **Remaining / Policy Sign-Off:**
  - Hospital decision required on `cancellation_policy` (`24h`, `100%`/`50%`) and `bed_stay_billing_policy` (`24h_block`, `2h` grace).
