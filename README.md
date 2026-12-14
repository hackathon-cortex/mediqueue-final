# Roshan Multispeciality Hospital — Hospital Management System (HMS)

Complete single-branch Hospital Management System built strictly from `docs/HMS_Workflow_and_Architecture.pdf`.

## Stack & Architecture
- **Backend:** Python, FastAPI, SQLAlchemy 2.0 (async), Alembic (16 migrations), PostgreSQL 16, Redis, Celery, ReportLab, OpenPyXL, pytest
- **Frontend:** Next.js 14 (App Router), TypeScript, Tailwind CSS, Recharts, `next-intl` (`en`, `hi`, `gu`), installable Patient Portal PWA
- **Real-Time WebSockets (Redis pub/sub + in-memory fallback):** `/ws/queue`, `/ws/beds`, `/ws/alarms`, `/ws/admin`
- **Production Infrastructure:** `docker-compose.prod.yml` + Nginx (`infra/nginx/nginx.conf`) + `infra/scripts/{backup.sh,restore.sh}`

### Modularity & Safety Conventions
- 16 modular domain packages under `backend/app/modules/` communicate exclusively through `service.py` DTO functions and `event_bus`, never by cross-importing another module's ORM models.
- Soft delete only (`is_deleted`), UTC timestamps, sequential business IDs (`PAT-`, `VIS-`, `RX-`, `LAB-`, `RAD-`, `ADM-`, `BILL-`, `INV-`, `STF-`), and mandatory audit trail (`audit_logs`) on writes and clinical reads.
- **AI Safety:** AI never takes autonomous clinical action (`ai_outputs` stored with inputs, `model_version`, timestamps, and human confirmation/override). Placeholder clinical thresholds are admin-configurable and marked `REQUIRES CLINICAL SIGN-OFF`.

## Quick Start (Docker)
1. Copy `.env.example` to `.env` and replace placeholder secrets (`SECRET_KEY`, `POSTGRES_PASSWORD`, etc.).
2. Start services:
   ```bash
   make up
   make migrate
   make seed        # 14 roles + default users
   make seed-demo   # doctors with rosters, 50 patients, medicines/batches, beds, labs, tariffs
   ```
3. Run tests & lint:
   ```bash
   make test
   make lint
   ```
4. Production deployment with Nginx:
   ```bash
   docker compose -f docker-compose.prod.yml up -d --build
   ./infra/scripts/backup.sh
   ```

## Local Development (Without Docker)
Backend tests default to async SQLite (`sqlite+aiosqlite:///:memory:`) when `TEST_DATABASE_URL` is unset:
```bash
cd backend
.venv/Scripts/pytest -v   # Linux/macOS: .venv/bin/pytest -v
```
To run Postgres-only row-lock concurrency tests (`SELECT ... FOR UPDATE` on FEFO pharmacy dispensing):
```bash
TEST_DATABASE_URL="postgresql+asyncpg://hms_user:hms_password@localhost:5432/hms_test_db" pytest -v -m postgres
```

## Seeded Dev Credentials (Password: `Roshan@2026`)
| Role | Username | Home Route |
|---|---|---|
| `admin` (`super_admin`) | `admin@roshanhospital.in` | `/admin` |
| `front_desk` | `frontdesk@roshanhospital.in` | `/reception` |
| `opd_nurse` | `opdnurse@roshanhospital.in` | `/nurse` |
| `icu_nurse` | `icunurse@roshanhospital.in` | `/icu` |
| `doctor` | `doctor@roshanhospital.in` | `/doctor` |
| `lab_staff` | `labstaff@roshanhospital.in` | `/lab` |
| `lab_doctor` | `labdoctor@roshanhospital.in` | `/lab` |
| `radiology_staff` | `radstaff@roshanhospital.in` | `/radiology` |
| `radiologist` | `radiologist@roshanhospital.in` | `/radiology` |
| `pharmacist` | `pharmacist@roshanhospital.in` | `/pharmacy` |
| `bed_manager` | `bedmanager@roshanhospital.in` | `/beds` |
| `housekeeping` | `housekeeping@roshanhospital.in` | `/housekeeping` |
| `billing` | `billing@roshanhospital.in` | `/billing` |
| `patient` | `patient@roshanhospital.in` (or OTP `+919800000014`) | `/portal` |

## Documentation
- [Build Progress](docs/PROGRESS.md)
- [REST & WebSocket API Contract](docs/API_CONTRACT.md)
- [Per-Role Operational User Guides](docs/guides/ROLE_GUIDES.md)
- [Architecture Decisions](docs/DECISIONS.md) · [Assumptions](docs/ASSUMPTIONS.md) · [Project Rules](.antigravity/rules.md)
