# Implementation Log

Each phase records: design decision → dependencies → implementation → tests → verification → result → outstanding technical debt.

Environment used for verification: Windows 11, Python 3.12.10, Node 24, SQLite 3 (tests) and PostgreSQL 18 available locally for production parity.

---

## Phase 0 — Frontend audit & legacy repair

- **Decision:** keep `SFD_Football_Data_Academy.html` as an offline fallback and extract its content rather than re-typing it.
- **Finding:** the legacy inline script contained double-escaped strings (`\\'M-001`), a JavaScript `SyntaxError` that stopped the dashboard booting in a browser. The UI also claimed "16 modules" while the data has **17**.
- **Implementation:** `scripts/extract_legacy_curriculum.mjs` (Node `vm` extraction to `backend/app/db/seed_data/curriculum_bootcamp.json`), `scripts/fix_legacy_escapes.mjs` (collapses doubled backslashes in the three content arrays only).
- **Verification:** `node --check` on the extracted script fails before the fix and passes after; extraction reports 17 lessons, 10 questions, 4 projects.
- **Result:** legacy dashboard boots again and the API seeds the exact same content.
- **Debt:** the legacy page still uses `localStorage` and hard-coded counts; superseded by the React app (TD-1).

## Phase 1 — Platform skeleton

- **Decision:** FastAPI + SQLAlchemy 2.0 modular monolith, sync sessions (simplicity, threadpool), `pydantic-settings` with `SFD_` prefix, JSON structured logging with `X-Request-ID` correlation.
- **Dependencies:** `fastapi`, `uvicorn[standard]`, `sqlalchemy`, `alembic`, `pydantic-settings`, `httpx`, `pandas`, `psycopg[binary]` (prod driver).
- **Implementation:** `app/core/{config,logging,errors,security,permissions}.py`, `app/db/{base,session}.py`, `app/main.py` (middleware, error envelope, CORS, `/legacy` route), `app/api/v1/endpoints/health.py`.
- **Tests:** `tests/test_system.py` — liveness, readiness (DB + AI provider), meta, error envelope on 404/422, OpenAPI served, legacy route.
- **Verification:** `pytest -q` → all pass; `alembic upgrade head` on a fresh SQLite file creates 32 tables + `alembic_version`.
- **Result:** `uvicorn app.main:app` serves `/docs` and `/api/v1/health/*`.
- **Debt:** startup imports pandas (≈5 s) because the dataset service imports it at module load — lazy-import or move parsing to the worker (TD-7).

## Phase 2 — Identity & access

- **Decision:** JWT access tokens (30 min) + **opaque hashed refresh tokens with rotation and family revocation**; permissions resolved from the database per request (role changes apply immediately); bcrypt(12); per-email login throttling.
- **Dependencies:** `PyJWT`, `bcrypt`, `email-validator`.
- **Implementation:** `models/identity.py`, `services/auth_service.py`, `api/v1/endpoints/auth.py`, `api/deps.py` (`get_current_user`, `require_permissions`), `core/permissions.py` catalogue.
- **Tests:** `tests/test_auth.py` (11) — registration policy, duplicate email, weak password, login failure, `/auth/me`, rotation + re-use detection, logout revocation, bad token, learner→admin boundary `403`, throttle `429`.
- **Verification:** all pass; audit rows written for register/login/logout.
- **Result:** three roles (`learner`, `instructor`, `admin`) with 16 permissions seeded by `app.db.seed`.
- **Debt:** throttling counters are in-process (TD-5).

## Phase 3 — Curriculum (outline, plug-and-play)

- **Decision:** model the outline (`programme → module → lesson → typed blocks`) instead of one flat array, so lessons can be added, reordered and re-imported without code changes. Curriculum is seeded from the extracted legacy JSON via a canonical outline document.
- **Dependencies:** none beyond Phase 1.
- **Implementation:** `models/curriculum.py`, `services/curriculum_service.py` (CRUD, `import_outline`, `export_programme`, response builders), `api/v1/endpoints/curriculum.py`, `db/seed.py` (legacy → canonical transform, competency map, quiz + projects).
- **Tests:** `tests/test_curriculum.py` (8) — seeded counts (4 modules / 17 lessons), block kinds and code newlines, learner `403`, authoring flow, export, idempotent import bumping version, invalid document `400`, slug validation `422`.
- **Verification:** importer is idempotent (re-import keeps 1 lesson, version 1 → 2).
- **Result:** 16 competencies, 17 lessons × 5 blocks, 1 quiz (10 questions with competency mapping), 4 projects.
- **Debt:** no draft/publish workflow for individual blocks; no revision history table (TD-8).

## Phase 4 — Enrolment, progression & notebook

- **Decision:** progress is **derived** (count of completed published lessons), never a stored percentage; `PUT lesson progress` auto-enrols; completion flips enrolment to `completed`; notes replace `localStorage`.
- **Implementation:** `models/learning.py`, `services/learning_service.py`, `api/v1/endpoints/learning.py`.
- **Tests:** `tests/test_learning.py` (5) — empty dashboard, enroll + progress rounding, 404 on unknown lesson, all-lessons completion, notebook CRUD + cross-user `403`.
- **Result:** dashboard exposes streak, latest quiz score and competency evidence.
- **Debt:** lesson time tracking is client-reported (TD-9).

## Phase 5 — Assessment, grading, rubrics & competencies

- **Decision:** grading is server-side and explicit about **who graded what**: `auto` (MCQ / keyword), `instructor`, and `ai_proposed` (advisory). AI proposals are stored in dedicated columns and excluded from scores until an instructor accepts them. Competency evidence uses a running mean with level bands 0-4.
- **Implementation:** `models/assessment.py`, `services/assessment_service.py`, `api/v1/endpoints/assessment.py`.
- **Tests:** `tests/test_assessment.py` (7) — answer keys hidden before submission, perfect/wrong grading, attempt limit, competency evidence, attempt privacy, and the full AI-proposal → instructor-acceptance flow asserting the score stays 0 until the instructor commits.
- **Result:** quiz completion creates competency evidence; manual quizzes wait in `submitted` with `pending_review`.
- **Debt:** `Rubric`/`RubricCriterion` tables exist but criteria authoring is not exposed yet (TD-10).

## Phase 6 — AI tutor, context assembly & cost monitoring

- **Decision:** provider abstraction over any OpenAI-compatible endpoint (DeepSeek default), with a deterministic **OfflineTutorProvider** so the product works and tests run without a key. Context = lesson blocks + learner profile + keyword retrieval + recent turns, truncated to `SFD_AI_MAX_CONTEXT_CHARS`. Budget and per-user rate limits are checked before the call; every call writes `ai_usage_events`.
- **Implementation:** `ai/{provider,prompts,context}.py`, `services/tutor_service.py`, `api/v1/endpoints/tutor.py`.
- **Tests:** `tests/test_tutor.py` (7) — offline info, message persistence + usage accounting, conversation privacy, usage permission boundary, budget guard `429`, unknown conversation `404`; plus code review in `test_lab.py`.
- **Result:** tutor answers are grounded in the active lesson; usage summary is available to admins only.
- **Debt:** retrieval is keyword overlap (TD-4); prompt versions live in code only (TD-2).

## Phase 7 — Secure coding laboratory

- **Decision:** learner code runs in a **separate process** (`python -I app/workers/sandbox_worker.py`) with a minimal environment, fresh temp directory, POSIX rlimits, import allow-list for learner frames, truncated output capture and a parent-enforced timeout. The API never executes learner source.
- **Implementation:** `workers/sandbox_worker.py`, `workers/executor.py`, `services/lab_service.py`, `api/v1/endpoints/labs.py`.
- **Tests:** `tests/test_lab.py` (9) — success, syntax error, runtime error, allowed import, blocked import (`rejected`), timeout, per-minute rate limit, AI review, cross-user `403`.
- **Result:** runs are persisted with status/stdout/stderr/duration for audit and AI review.
- **Debt:** no container/namespace isolation; Windows has no rlimits (TD-6).

## Phase 8 — Dataset registry (CSV/JSON plug-and-play)

- **Decision:** adapter-based formats (`csv`, `json`, `ndjson`), storage-key indirection (local disk or R2), pandas profiling stored as JSON metadata, public/private visibility checked in the service.
- **Implementation:** `models/dataset.py`, `integrations/storage.py` (local + R2 via optional boto3), `services/dataset_service.py`, `api/v1/endpoints/datasets.py`, seeded synthetic datasets (`sfd-player-registry`, `sfd-player-match-stats`, `sfd-match-events`).
- **Tests:** `tests/test_datasets.py` (6) — seeded listing, preview/profile/download, learner `403` upload, instructor upload→preview→delete, unsupported type `400`, JSON upload.
- **Result:** uploads are checksummed, profiled and previewable; the R2 driver activates with `SFD_STORAGE_DRIVER=r2`.
- **Debt:** no per-role dataset ACL table (TD-11); R2 driver untested against a live bucket (TD-12).

## Phase 9 — Projects, review & portfolio

- **Decision:** submissions move `draft → submitted → graded/changes_requested`; only `projects:review` can commit a grade; graded submissions are immutable.
- **Implementation:** `models/project.py`, `services/project_service.py`, `api/v1/endpoints/projects.py`.
- **Tests:** `tests/test_projects.py` (5) — seeded checklists, full lifecycle incl. self-review `403` and post-grade immutability `400`, submission privacy, portfolio add/list/delete with cross-user `403`, unknown project `404`.
- **Result:** portfolio items are separate evidence records; instructors can list all submissions.
- **Debt:** project submissions do not yet feed competency evidence (TD-13).

## Phase 10 — Administration, audit & operations

- **Decision:** append-only `audit_logs` for privileged mutations; admin-only user/role management; instructor learner overview; systemd + `pg_dump` backup runbook without extra infrastructure.
- **Implementation:** `models/audit.py`, `services/{audit_service,identity_service}.py`, `api/v1/endpoints/admin.py`, `docs/06-operations-runbook.md`.
- **Tests:** `tests/test_admin.py` (5) — users/roles/audit listing, instructor `403`, programme learners, user lifecycle (create → login → deactivate → `401`), self-deactivation `409`.
- **Result:** **69 backend tests passing** (`pytest -q`).

## Phase 11 — React + TypeScript frontend

- **Decision:** keep the legacy visual language (dark green/cyan theme, sidebar navigation, same content structure) but every piece of state is backed by the API. Vite + React Router; typed API client with automatic refresh.
- **Implementation:** `frontend/src/api/{client,types}.ts`, `auth/AuthContext.tsx`, `components/{Layout,ProtectedRoute,CodeLab,TutorPanel}.tsx`, `pages/{Login,Overview,Curriculum,LessonRoom,Assessments,Projects,Datasets,Notebook,Admin}.tsx`.
- **Verification:** `npm run build` (TypeScript strict + Vite build).
- **Result:** learner flows (programme, lesson with side-by-side code lab and tutor, assessments, projects, datasets, notebook) and instructor/admin flows (curriculum import/export, learner progress, audit, AI cost).
- **Debt:** no component tests yet (TD-3); curriculum authoring is JSON-driven rather than form-driven (TD-14).

---

## Technical debt register

| ID | Item | Impact | Trigger / plan |
|---|---|---|---|
| TD-1 | Legacy dashboard still shipped at `/legacy` | Two UI code paths | Remove after SPA acceptance; keep the file in git history |
| TD-2 | Prompt templates versioned in code only | No per-prompt evaluation history | Move to DB + offline eval set when tutor usage grows |
| TD-3 | No frontend test suite | UI regressions caught only by `tsc`/build | Add Playwright smoke tests when CI exists |
| TD-4 | Keyword retrieval instead of embeddings | Weaker retrieval on large curricula | Add Postgres `tsvector` then `pgvector` behind `retrieve_reference()` |
| TD-5 | Login throttling counters in process memory | Not shared across API workers | Move to Redis/DB when more than one API instance runs |
| TD-6 | Sandbox is process-level, not container-level | Weaker isolation on shared hosts | Run the worker in a network-less container with read-only rootfs on the VM |
| TD-7 | pandas imported at API startup | ~5 s startup, ~150 MB RSS | Lazy import in dataset service or move parsing into a worker |
| TD-8 | No block-level draft/publish history | Reverts are manual | Add `lesson_block_revisions` when authors edit concurrently |
| TD-9 | Time-on-task is client-reported | Inflatable metric | Server-side heartbeat when study-time analytics matter |
| TD-10 | Rubric authoring API missing | Rubrics cannot be created via API | Expose criteria CRUD and attach to project review |
| TD-11 | Dataset visibility is public/owner only | No team-level sharing | Add `dataset_grants` when cohorts need private datasets |
| TD-12 | R2 driver not exercised against a live bucket | First-run surprises | Smoke test against the real bucket before production cutover |
| TD-13 | Project grades do not create competency evidence | Portfolio not in mastery model | Link rubric criteria to competencies |
| TD-14 | Curriculum authoring via JSON outline, no forms | Less friendly for non-technical authors | Build a form editor on top of the existing PATCH endpoints |


