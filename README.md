# Roshan Multispeciality Hospital — Hospital Management System (HMS)

Full-stack single-branch Hospital Management System built from `docs/HMS_Workflow_and_Architecture.pdf`.

## Stack
- **Backend:** Python, FastAPI, SQLAlchemy 2.0 (async), Alembic, PostgreSQL 16, Redis, Celery, pytest
- **Frontend:** Next.js 14 (App Router), TypeScript, Tailwind CSS, shadcn/ui, Recharts, `next-intl` (`en`, `hi`, `gu`)
- **Infrastructure:** Docker Compose (`postgres`, `redis`, `backend`, `celery_worker`, `celery_beat`, `frontend`)

## Quick Start (Docker)
1. Copy `.env.example` to `.env` and update secrets if needed.
2. Start services:
   ```bash
   make up
   ```
3. Run database migrations & seed:
   ```bash
   make migrate
   make seed
   ```
4. Access:
   - Frontend: `http://localhost:3000`
   - Backend OpenAPI Docs: `http://localhost:8000/docs`
   - Health Check: `http://localhost:8000/api/v1/health`

## Local Development (Without Docker)
### Backend
```bash
cd backend
python -m venv .venv
# Windows: .venv\Scripts\activate  |  Linux/macOS: source .venv/bin/activate
pip install -e ".[dev]"
pytest -v
uvicorn app.main:app --reload
```

### Frontend
```bash
cd frontend
npm install
npm run dev
```

## Documentation
- [Architecture & Stack Decisions](docs/DECISIONS.md)
- [Assumptions & Open Decision Defaults](docs/ASSUMPTIONS.md)
- [Project Rules](.antigravity/rules.md)
- [Specification PDF](docs/HMS_Workflow_and_Architecture.pdf)
