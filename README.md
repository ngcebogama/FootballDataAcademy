# SFD Football Data Academy

AI-powered football data science learning platform: FastAPI backend, PostgreSQL persistence, DeepSeek-compatible AI tutor, sandboxed Python laboratory, rubric/competency tracking and a React + TypeScript frontend. The original single-file dashboard is preserved (and repaired) as an offline fallback at `/legacy` and at the repository root.

## Repository layout

```
SFD_Football_Data_Academy.html   legacy standalone dashboard (offline fallback)
backend/                         FastAPI application (modular monolith) + tests + migrations
frontend/                        React + TypeScript + Vite SPA
docs/                            audit, architecture, schema, API contracts, security, phases, runbook
scripts/                         curriculum extraction, legacy repair, backend bootstrap, test runner
```

## Quick start (local, SQLite)

```powershell
# 1. Backend dependencies (creates backend/.venv)
pwsh -File scripts\setup_backend.ps1

# 2. Configure (optional locally — sensible defaults exist)
Copy-Item backend\.env.example backend\.env

# 3. Schema + seed (roles, admin, 4-week curriculum, sample datasets)
cd backend
.venv\Scripts\python.exe -m alembic upgrade head
.venv\Scripts\python.exe -m app.db.seed

# 4. Run the API
.venv\Scripts\python.exe -m uvicorn app.main:app --reload --port 8000
```

API docs: http://localhost:8000/docs · OpenAPI: http://localhost:8000/api/v1/openapi.json

```powershell
# 5. Frontend (separate terminal)
cd frontend
npm install
npm run dev          # http://localhost:5173, proxies /api to localhost:8000
```

### Seeded accounts (development only)

| Role | Email | Password |
|---|---|---|
| Learner | `learner@sfd.academy` | `Learner!2026` |
| Instructor | `instructor@sfd.academy` | `Instructor!2026` |
| Admin | `admin@sfd.academy` (from `SFD_BOOTSTRAP_ADMIN_*`) | `ChangeMe!2026` |

Production seeding (`SFD_ENVIRONMENT=production`) creates only the admin and refuses default secrets.

## Tests

```powershell
pwsh -File scripts\run_tests.ps1          # backend pytest suite → backend/pytest.log
cd frontend; npm run build                # TypeScript strict check + production build
```

## Switching to PostgreSQL

Set `SFD_DATABASE_URL=postgresql+psycopg://sfd_app:<password>@localhost:5432/sfd_academy`, then:

```bash
cd backend && .venv/bin/alembic upgrade head && .venv/bin/python -m app.db.seed --no-demo
```

No code changes are required: models use portable `Uuid` and JSON-with-JSONB-variant column types.

## Configuration

Every setting is environment-driven with the `SFD_` prefix — see `backend/.env.example` and `docs/04-security-and-configuration.md`. Secrets (JWT key, DB URL, AI provider key, R2 credentials) live only in the backend environment; the frontend receives only `VITE_API_BASE_URL`.

## AI provider

`SFD_AI_BASE_URL` defaults to DeepSeek (`https://api.deepseek.com/v1`). Any OpenAI-compatible endpoint works. With no `SFD_AI_API_KEY` the deterministic **offline tutor** answers from lesson context so the platform (and the test suite) works without an external key.

## Documentation

| Document | Contents |
|---|---|
| `docs/00-frontend-audit.md` | Audit of the legacy dashboard (+ repaired defect) |
| `docs/01-architecture.md` | Modules, layering, AI orchestration, sandbox, deployment |
| `docs/02-database-schema.md` | 32 tables, relationships, grading rules |
| `docs/03-api-contracts.md` | Versioned REST contract per module |
| `docs/04-security-and-configuration.md` | Env vars, auth model, RBAC matrix, error envelope |
| `docs/05-implementation-phases.md` | Phase-by-phase decisions, tests, verification, debt register |
| `docs/06-operations-runbook.md` | Deployment, backups, monitoring, incident playbook |
