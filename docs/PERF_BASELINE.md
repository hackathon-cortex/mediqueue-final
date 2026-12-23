# HMS Performance Baseline (Phase 0 — Pre-Optimization)

**Recorded:** 2026-12-23  
**Repository State:** `main` @ `6d0df4a` (no application code changes)  
**Host Environment:** Windows, local production servers (`uvicorn app.main:app` without `--reload`, `next build` + `next start -p 3000`) against an isolated scratch copy of `backend/hms_local.db` (`52` patients, `17` user accounts, `4` doctor profiles, `8` beds, `10` medicines; `must_change_password=0` cleared only on the scratch copy for route traversal).

---

## 1. Infrastructure Status (Redis & PostgreSQL)

- **PostgreSQL in use?** **No** for local runtime/tests. Windows service `postgresql-x64-18` is listening on port `5432`, but `hms_user` credentials are not provisioned and `TEST_DATABASE_URL` is unset, so the local app ran on `sqlite+aiosqlite` (`backend/hms_local.db`) and `pytest` skipped the `5` `@pytest.mark.postgres` tests.
- **Redis in use?** **No.** Port `6379` is not listening and no Redis daemon/Docker service is running. WebSockets and rate limiting run on the in-memory fallbacks, and failed Redis publish connection attempts add ~180–200 ms latency on Windows (observed directly on `GET /api/v1/admin/overview`).

---

## 2. Verification & Build Checks

| Check | Result | Notes |
|---|---|---|
| `ruff check app tests` | `All checks passed!` | Clean |
| `pytest -q` | `88 passed, 5 skipped, 3 warnings in 311.69s` | `5` `@pytest.mark.postgres` tests skipped on SQLite |
| `npm run typecheck` (`tsc --noEmit`) | Exit `0` | Clean |
| `npm run build` (`next build`) | Exit `0` (`47s`) | Production build succeeded |

---

## 3. Next.js Production Bundle Sizes (`next build`)

- **First Load JS shared by all:** `87.4 kB` (`chunks/117`: `31.8 kB`, `chunks/fd9d1056`: `53.6 kB`, other: `2 kB`)
- **Middleware:** `39.7 kB`

| Route | Size | First Load JS |
|---|---|---|
| `/` | `143 B` | `87.5 kB` |
| `/_not-found` | `876 B` | `88.3 kB` |
| `/[locale]` | `2.46 kB` | `117 kB` |
| `/[locale]/admin` | `121 kB` | `255 kB` |
| `/[locale]/beds` | `8.21 kB` | `142 kB` |
| `/[locale]/billing` | `6.19 kB` | `143 kB` |
| `/[locale]/doctor` | `12.1 kB` | `149 kB` |
| `/[locale]/downtime` | `3.5 kB` | `137 kB` |
| `/[locale]/housekeeping` | `5.94 kB` | `139 kB` |
| `/[locale]/icu` | `8.28 kB` | `142 kB` |
| `/[locale]/kiosk` | `5.78 kB` | `134 kB` |
| `/[locale]/lab` | `5.83 kB` | `142 kB` |
| `/[locale]/login` | `4.48 kB` | `133 kB` |
| `/[locale]/nurse` | `6.31 kB` | `140 kB` |
| `/[locale]/pharmacy` | `10.9 kB` | `144 kB` |
| `/[locale]/portal` | `10.1 kB` | `147 kB` |
| `/[locale]/radiology` | `6.75 kB` | `143 kB` |
| `/[locale]/reception` | `13.2 kB` | `150 kB` |

---

## 4. Backend API Latency & SQL Statement Counts

Measured on scratch copy (`52` patients, `17` users, `10` medicines, `8` beds):
- **SQL counts:** median of 3 calls (after 1 warmup) via SQLAlchemy `before_cursor_execute` listener.
- **HTTP latency:** p50/p95 across 15 sequential calls (after 3 warmups) against `uvicorn app.main:app` (no `--reload`).

| Label | Role | Path | SQL Statements (median) | HTTP p50 (ms) | HTTP p95 (ms) | Payload (bytes) |
|---|---|---|---:|---:|---:|---:|
| `health` | `public` | `/api/v1/health` | `0` | `2.17` | `2.65` | `74` |
| `auth_me_admin` | `admin` | `/api/v1/auth/me` | `2` | `8.28` | `10.23` | `1,177` |
| `patients_search_doctor` | `doctor` | `/api/v1/patients?q=PAT-&limit=25` | `6` | `22.22` | `27.32` | `20,651` |
| `patients_search_lab` | `lab_staff` | `/api/v1/patients?q=PAT-&limit=25` | `6` | `23.28` | `29.37` | `16,398` |
| `lab_orders_staff` | `lab_staff` | `/api/v1/lab/orders` | `3` | `8.40` | `11.44` | `2` |
| `radiology_orders_staff` | `radiology_staff` | `/api/v1/radiology/orders` | `3` | `9.00` | `12.76` | `2` |
| `prescriptions_pharm` | `pharmacist` | `/api/v1/prescriptions` | `3` | `8.06` | `9.10` | `2` |
| `inventory_stock_pharm` | `pharmacist` | `/api/v1/inventory/stock` | `13` | `20.47` | `30.53` | `6,024` |
| `inventory_stock_doc` | `doctor` | `/api/v1/inventory/stock` | `13` | `20.41` | `26.90` | `6,024` |
| `beds_list` | `bed_manager` | `/api/v1/beds` | `4` | `12.58` | `15.27` | `2,540` |
| `icu_rounds` | `icu_nurse` | `/api/v1/icu/rounds` | `5` | `16.47` | `18.90` | `2` |
| `icu_alerts` | `icu_nurse` | `/api/v1/icu/alerts` | `3` | `9.94` | `12.41` | `2` |
| `visits_fd` | `front_desk` | `/api/v1/visits` | `4` | `10.60` | `13.89` | `530` |
| `bills_billing` | `billing` | `/api/v1/bills` | `3` | `9.65` | `11.68` | `2` |
| `notifications_admin` | `admin` | `/api/v1/notifications` | `3` | `8.57` | `10.77` | `2` |
| `staff_admin` | `admin` | `/api/v1/staff` | `3` | `8.64` | `10.53` | `7,164` |
| `admin_overview` | `admin` | `/api/v1/admin/overview` | `31` | `203.08` | `204.68` | `352` |
| `analytics_flow` | `admin` | `/api/v1/analytics/patient_flow` | `4` | `9.84` | `13.95` | `175` |
| `analytics_finance` | `admin` | `/api/v1/analytics/finance` | `4` | `9.52` | `10.18` | `140` |
| `patients_own` | `patient` | `/api/v1/patients` | `5` | `16.61` | `19.96` | `2` |
| `patient_history_doc` | `doctor` | `/api/v1/patients/{id}/history` | `10` | `24.52` | `27.45` | `896` |
| `doctor_slots` | `front_desk` | `/api/v1/doctors/{id}/slots` | `5` | `13.60` | `15.05` | `3,601` |

### Event-Loop Lag Under 8 Concurrent Logins (`H1` Baseline)
- Concurrent requests: `8` parallel `POST /api/v1/auth/login` calls while polling `GET /api/v1/health` every `50 ms`:
  - `login_p50_ms`: `2097.2 ms` (`login_max_ms`: `2156.0 ms`)
  - `/api/v1/health` baseline `p50`: `2.17 ms` -> during 8 concurrent logins: `health_p50_ms`: `5.4 ms`, **`health_max_ms`: `1432.5 ms`** (event loop stalled by synchronous 12-round bcrypt).

---

## 5. Frontend Browser Baseline (Headless Chrome CDP on `next start`)

Measured across 3 runs per role home (median reported):
- `lcp_ms`: `largest-contentful-paint` PerformanceObserver
- `tti_ms`: `PerformanceNavigationTiming.domInteractive` proxy
- `api_requests_load`: `/api/v1/*` requests triggered on initial mount

| Role / Screen | Route | FCP (ms) | LCP (ms) | TTI Proxy (ms) | Load Event (ms) | API Reqs on Load | Total Reqs on Load |
|---|---|---:|---:|---:|---:|---:|---:|
| `public_login` | `/en/login` | `116` | `116` | `97` | `98` | `0` | `17` |
| `public_kiosk` | `/en/kiosk` | `112` | `112` | `104` | `104` | `0` | `19` |
| `admin` | `/en/admin` | `120` | `200` | `111` | `113` | `24` | `45` |
| `front_desk` | `/en/reception` | `108` | `164` | `95` | `96` | `8` | `28` |
| `opd_nurse` | `/en/nurse` | `88` | `132` | `76` | `87` | `6` | `24` |
| `icu_nurse` | `/en/icu` | `96` | `236` | `92` | `93` | `14` | `33` |
| `doctor` | `/en/doctor` | `104` | `152` | `97` | `97` | `17` | `37` |
| `lab_staff` | `/en/lab` | `100` | `140` | `91` | `91` | `5` | `24` |
| `radiology_staff` | `/en/radiology` | `104` | `156` | `97` | `98` | `5` | `24` |
| `pharmacist` | `/en/pharmacy` | `104` | `164` | `94` | `104` | `6` | `25` |
| `bed_manager` | `/en/beds` | `108` | `152` | `91` | `93` | `8` | `26` |
| `housekeeping` | `/en/housekeeping` | `108` | `156` | `98` | `106` | `5` | `23` |
| `billing` | `/en/billing` | `96` | `148` | `88` | `95` | `6` | `25` |
| `patient` | `/en/portal` | `108` | `180` | `94` | `111` | `20` | `39` |

*(Observed in Uvicorn logs during `/en/admin` mount: `GET /api/v1/staff/leaves` returned `422 Unprocessable Content`, and `/en/admin` fired `24` API requests on initial load; `/en/portal` fired `20` API requests; `/en/doctor` fired `17` API requests; `/en/icu` fired `14` API requests.)*

### Idle Requests Over 60 Seconds
- `/en/admin`: `3` API requests (`GET /api/v1/notifications` every 20s from `NotificationBell`), `0` new WS handshakes after initial connect.
- `/en/icu`: `4` API requests (`GET /api/v1/notifications` polling), `0` new WS handshakes after initial connect.

### Memory After 20 Route Changes (Admin Navigation)
- `JSHeapUsedSize` before (post-GC): `5.82 MB`
- `JSHeapUsedSize` after 20 route changes (post-GC): `10.86 MB`
- Median navigation step time (full route loads): `872.8 ms`

---

## 6. Per-Role JSON Snapshots

Captured `22` JSON endpoint responses before any optimization under:
`C:\Users\LENOVO\.gemini\antigravity\brain\8bcf1b9a-171e-4ffe-a796-3c8c4bad3f6e\scratch\perf_baseline_snapshots\` (`health.json`, `auth_me_admin.json`, `patients_search_doctor.json`, `patients_search_lab.json`, `lab_orders_staff.json`, `radiology_orders_staff.json`, `prescriptions_pharm.json`, `inventory_stock_pharm.json`, `inventory_stock_doc.json`, `beds_list.json`, `icu_rounds.json`, `icu_alerts.json`, `visits_fd.json`, `bills_billing.json`, `notifications_admin.json`, `staff_admin.json`, `admin_overview.json`, `analytics_flow.json`, `analytics_finance.json`, `patients_own.json`, `patient_history_doc.json`, `doctor_slots.json`).
