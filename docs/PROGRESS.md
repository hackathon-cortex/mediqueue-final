# Roshan Multispeciality Hospital HMS — Build Progress

| ID | Milestone | Status | Commit | Notes |
|---|---|---|---|---|
| M0 | Bootstrap | Done | `0701432` | Monorepo, Docker Compose, docs, rules, FastAPI + Next.js 14 skeletons |
| M1 | Foundation | Done | `2e33d74` | Mixins, ID sequences, audit logs, 14 roles + 5 admin levels, auth/OTP/biometric/lockout, staff CRUD, core seed |
| M2 | Frontend shell | Done | `380d21f` | Login, kiosk, auth context, route guards, sidebar, OpenAPI client, WS hook, i18n (`en`/`hi`/`gu`), shared UI |
| M3 | Patients | Done | `dcb498b` | Phone + family suffix registration, allergies/background, search, history aggregate, self-only access |
| M4 | Scheduling | Done | `a3cf9e6` | Doctor profiles, rosters, leaves, duty status, slot generation, covering doctor suggestion |
| M5 | Appointments and queue | Done | `8b0d7ba` | Visits, appointments, 10-min hold + timeout job, check-in, priority queue, emergency bypass, walk-ins, `/ws/queue` |
| U | Frontend catch-up (M3–M5) | Done | `879c33e` | Reception search/register, symptom entry, doctor/slot picker, booking + token print, check-in, live `/ws/queue` board, admin doctor/roster views |
| M6 | Billing and payments | Done | `ec83e76` | Bills, `add_charge`, tariff/tax, discounts + approvals, sequential invoices + credit notes, Razorpay/mock + webhook, counter pay, refunds, shift closing, PDF, accounting stub |
| M7 | Clinical | Done | `75b7593` | Vitals + critical alerts/queue bump, consultations + multi-orders, visit summary, doctor & nurse UI |
| M8 | AI triage | Done | `2e5f6b2` | `TriageEngine` (`en`/`hi`/`gu`), `/ai/triage`, `/triage/{id}/override`, emergency path, UI |
| M9 | Notifications | Done | `1151188` | Event bus, templates (`en`/`hi`/`gu`), in-app, SMTP/mock email, WhatsApp mock, Celery retries, Section 16 recipients, UI |
| M10 | Prescriptions and pharmacy | Done | `ec81c83` | Versioned `RX-`, medicines, batches, FEFO transaction, safety checks, doctor substitute approval, PO/GRN/returns/write-offs, ward doses, walk-in sales, concurrency test, UI |
| M11 | Lab | Done | `54c4966` | Test catalog, orders, barcode PDF, raw entry, deterministic AI calc (`model_version`), UNVERIFIED critical alerts, lab-doctor verify/publish, UI |
| M12 | Radiology | Done | `dcc9dfc` | Modalities/slots, orders, arrival checks, accession IDs, S3/local storage flag, AI measurements mock, radiologist verify/publish, UI |
| M13 | Review scheduling | Done | `01bac70` | Section 9 `report_published` rules, `/review-queue`, `/reports/{id}/review`, trend comparison, UI |
| M14 | Beds and admission | Done | `90c259d` | Bed master/state machine, `ADM-`, best-fit suggest, waiting list, monitor check-in, transfers split charges, discharge PDF, housekeeping/porter tasks, daily charge job, `/ws/beds`, UI |
| M15 | ICU | Done | `456ca21` | `/icu/readings`, configurable thresholds, NEWS2 interface, alarms + 2-min Celery escalation, ack, nursing reports, handover, round lists, `/ws/alarms`, UI |
| M16 | Staff operations | Done | `ad9a792` | Biometric attendance (device API key), rosters, ward nurse assignment, leave approvals, substitution + patient reassignment, overtime, UI |
| M17 | Admin command centre | Done | `c021391` | `/admin/overview` live WS, 10 analytics dashboards + recharts, seasonal `Forecaster`, scheduled PDF/Excel reports, `/settings`, feedback/complaints, admin-level visibility, audit viewer |
| M18 | Patient portal PWA | Done | `086c240` | OTP login, symptom booking, payment, live queue, verified reports, prescriptions, invoice PDFs, follow-ups, notifications, PWA manifest/installable |
| M19 | Integration & release | Done | `committed` | Demo seed (50 patients + full catalog), full-journey E2E test, permission matrix test, rate limiting, prod docker-compose + nginx, backup/restore scripts, README, `API_CONTRACT.md`, role guides |
| P1–P4 | Identity, Queue/Referrals, Safety/Concurrency, Realtime | Done | `5b8b18b`–`9f1c96f` | Daily `PAT-YYMMDD-`/`REG-`/`TMP-` IDs & merge/aliases (`0017`), queue starvation aging & referrals (`0018`), bed/prescription safety concurrency (`0019`), JWT-authenticated/scoped WebSockets & ICU monitor watchdog (`0020`) |
| P5-Cancel | Atomic cascading cancellation | Done | `9f1c96f` | Single-transaction visit-scoped cancel across `appointments`, `scheduling`, `lab`, `radiology`, `prescriptions`, `beds`, `billing`, `notifications`, `admin` `cancellation_policy`, `GET /visits/{visit_id}/cancellation-preview`, `409` idempotent repeat cancel, `test_phase5_cancellation.py` |
| H-0 | Hardening Phase 0: CI, Offline Fonts & Hygiene | Done | `pending` | `conftest.py` Alembic-migrated PostgreSQL mode + `make test-pg` + `.github/workflows/ci.yml`, offline `next/font/local` woff2 fonts (`BUG-018`), `ruff --fix` (4 F401), removed `test_error.txt`, fixed duplicate Alembic logger propagation |
| P6-Billing | Price history, admission snapshot & final invoicing | Done | uncommitted | Migration `0028_phase6_billing_pricing`, `tariff_price_versions`, `admissions.price_snapshot`/`admitted_price_date`, `uq_final_invoice_per_bill` partial unique index, idempotent `OPD`/`IPD_final` invoicing, `409` on `void` bills & pre-discharge `IPD_final`, `supplementary` invoices, `bed_stay_billing_policy` (`REQUIRES HOSPITAL DECISION`), `GET /admissions/{id}/billing-preview`, `GET/POST /tariffs/{id}/prices`, `GET /tariffs/bed-rates`, auto `IPD_final` on discharge, `test_phase6_billing_pricing.py` |
