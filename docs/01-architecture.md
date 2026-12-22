# Phase 1 — Proposed Architecture

**Status:** agreed baseline for all implementation phases.
**Companion documents:** `02-database-schema.md`, `03-api-contracts.md`, `04-security-and-configuration.md`, `05-implementation-phases.md`, `06-operations-runbook.md`.

## 1. Design goals

| Goal | Consequence |
|---|---|
| The backend is the single authority over permissions, grades, progression and data access | The AI layer never writes authoritative tables. It produces *proposals*; a backend service or a human with the right permission commits them. |
| Untrusted learner code never runs inside the API process | Code execution happens in a short-lived, resource-limited child process spawned by a worker module; the API only exchanges JSON with it. |
| Curriculum is content, not code | Programmes, modules, lessons, blocks and quizzes live in the database, are seeded from JSON, and are importable/exportable so a new curriculum is a file, not a deployment. |
| One repository, deployable on a single Linux VM | Modular monolith with explicit module boundaries and one separate worker process. No Kubernetes, no service mesh, no message broker. |
| SQLite locally, PostgreSQL in production | Portable SQLAlchemy column types (`Uuid`, `JSON` with a JSONB variant) and no database-specific SQL in the hot paths. |
| Everything is testable without external keys | The AI provider has an offline deterministic implementation; object storage has a local-disk driver; tests run on SQLite. |

## 2. System context

```
+----------------------+        HTTPS / JSON         +-----------------------------------+
|  React + TypeScript  | --------------------------> |  FastAPI application (sfd-api)    |
|  SPA (Vite build)    | <-------------------------- |  /api/v1, OpenAPI 3.1 contract    |
+----------------------+                             +-----------------------------------+
                                                          |        |          |
                        +---------------------------------+        |          +------------------+
                        |                                          |                             |
                +-------v--------+                  +--------------v-----------+     +-----------v-----------+
                | PostgreSQL     |                  | AI orchestration layer   |     | Sandbox worker process|
                | (SQLite dev)   |                  | OpenAI-compatible client |     | python -m app.workers |
                | Alembic        |                  | + offline provider       |     | .sandbox_worker       |
                +----------------+                  +--------------+-----------+     +-----------+-----------+
                                                                   |                             |
                                                        +----------v-----------+     +-----------v-----------+
                                                        | OpenAI / DeepSeek    |     | Temp cwd, rlimits,    |
                                                        | (any compatible URL) |     | allow-listed imports  |
                                                        +----------------------+     +-----------------------+

                +-------------------------+
                | Object storage (R2/S3)  |  <-- dataset files, portfolio artifacts (local disk in dev)
                +-------------------------+
```

## 3. Backend modules (bounded contexts)

The application is a **modular monolith**: one deployable, eight modules, each with its own models, services and router, communicating only through service interfaces (never through another module's tables).

| # | Module | Responsibility | Key tables | Future service split? |
|---|---|---|---|---|
| 1 | `identity` | users, roles, permissions, sessions, password policy | `users`, `roles`, `permissions`, `user_roles`, `role_permissions`, `refresh_tokens` | Yes — auth service |
| 2 | `curriculum` | programmes → modules → lessons → blocks, competencies, import/export | `programmes`, `modules`, `lessons`, `lesson_blocks`, `competencies`, `lesson_competencies` | Yes — content service |
| 3 | `learning` | enrolments, lesson progress, notebook, progress roll-up | `enrollments`, `lesson_progress`, `learner_notes` | Yes — progress service |
| 4 | `assessment` | quizzes, questions, rubrics, attempts, grading, competency evidence | `quizzes`, `quiz_questions`, `rubrics`, `rubric_criteria`, `quiz_attempts`, `quiz_attempt_answers`, `learner_competencies` | Yes — assessment service |
| 5 | `tutor` | conversations, messages, context assembly, retrieval, AI usage & cost | `conversations`, `messages`, `ai_usage_events`, `reference_chunks` | Yes — AI gateway |
| 6 | `lab` | code runs, sandbox invocation, AI code review | `code_runs` | Yes — execution service |
| 7 | `datasets` | dataset registry, format adapters, profiling, preview, storage keys | `datasets` | Yes — data catalogue |
| 8 | `portfolio` | projects, submissions, instructor review, portfolio items | `projects`, `project_submissions`, `portfolio_items` | Yes — portfolio |
| — | `audit` (cross-cutting) | append-only audit trail for privileged mutations | `audit_logs` | Yes — observability |

**Why not microservices today?** Grading, progress and enrolment updates must be atomic in one transaction; a single team, a single VM and no independent scaling pressure make network boundaries pure cost. The module seams above are the extraction path: each module owns its tables and exposes a service API, so extracting one later is a deployment change, not a rewrite. The **sandbox worker is split now** because it is the only boundary where a hostile input crosses (untrusted code).

## 4. Layering rule (applies to every module)

```
api/v1/endpoints/*.py   HTTP only: parse, authorise, delegate, serialise. No business rules.
schemas/*.py            Pydantic request/response contracts. Authoritative OpenAPI source.
services/*.py           Business logic, transaction boundary, permission checks, audit calls.
models/*.py             SQLAlchemy ORM. No logic beyond relationships and constraints.
core/                   config, security primitives, logging, error envelope, permission deps.
ai/                     Outbound AI: provider abstraction, prompt building, context assembly.
workers/                Separately executed processes (sandbox runner).
integrations/           External infrastructure adapters (object storage).
```

Rules enforced by review and tests: endpoints never import models for writes; services never build HTTP responses; the AI layer never receives a database session for authoritative tables other than `conversations`, `messages`, `ai_usage_events`.

## 5. Request lifecycle

1. `RequestContextMiddleware` assigns/propagates `X-Request-ID`, starts a timer, binds it to the log context.
2. Exception handlers convert `AppError` and unexpected exceptions into the standard error envelope (`04-security-and-configuration.md §4`).
3. `get_current_user` decodes the JWT, loads the user and their effective permissions from the database (not from token claims, so revocation and role changes apply immediately).
4. `require_permissions(...)` guards each endpoint.
5. The endpoint delegates to a service; the service owns the transaction, records audit entries, commits.
6. The response is serialised through a Pydantic schema.

## 6. AI orchestration layer

- **Provider abstraction** (`app/ai/provider.py`): `ChatProvider.complete(messages, model, temperature, max_tokens) -> ChatResult`.
  - `OpenAICompatibleProvider` — `httpx` client against `SFD_AI_BASE_URL` (default DeepSeek `https://api.deepseek.com/v1`); works unchanged with OpenAI, Groq, Together or a local vLLM.
  - `OfflineTutorProvider` — deterministic, lesson-grounded responses used when `SFD_AI_API_KEY` is absent and in tests. The platform stays functional without a paid key.
- **Context assembly** (`app/ai/context.py`): system persona → pedagogy rules → lesson/blocks → learner profile (progress, competencies, recent attempt scores, weak competencies) → retrieved reference chunks → last N conversation turns. Deterministic, truncation-aware, digest logged.
- **Retrieval**: keyword/overlap scoring over `reference_chunks` (portable across SQLite and PostgreSQL). A PostgreSQL `tsvector`/`pgvector` upgrade is isolated in one function (TD-4).
- **Guardrails**: character/token budget, monthly cost budget (`SFD_AI_MONTHLY_BUDGET_USD`), per-user rate limit, and prompt rules forbidding the tutor from claiming to change grades, enrolment or records. Every call writes an `ai_usage_events` row for cost monitoring.
- **Non-authoritative by construction**: tutor endpoints can only write `conversations`, `messages` and `ai_usage_events`. AI grading proposals are stored with `graded_by='ai_proposed'` and require an instructor decision before they count.

## 7. Execution sandbox

`lab` service → `subprocess` → `python -I -m app.workers.sandbox_worker` inside a fresh temp directory:

- JSON job on stdin, JSON result on stdout; no shared memory, no database credentials in the child environment (`env` is rebuilt from scratch).
- Wall-clock timeout enforced by the parent (`SFD_SANDBOX_TIMEOUT_SECONDS`, default 5 s); the process tree is killed on expiry.
- POSIX resource limits via `resource.setrlimit` in the worker (address space, CPU seconds, file size, process count). On Windows these are skipped and only the timeout applies — **production targets Linux**; the containerised-worker migration path is recorded as TD-6.
- Import allow-list enforced for user frames only (`math`, `statistics`, `json`, `csv`, `random`, `datetime`, `collections`, `itertools`, `functools`, `decimal`, `fractions`, `re`, `textwrap`, `numpy`, `pandas`), so libraries can still load their own dependencies.
- The API process never imports or executes learner source. `code_runs` records source, output, exit code, duration and status for audit and AI review.

## 8. Deployment topology (initial Linux VM)

```
nginx :443  ->  frontend/dist (static, immutable assets)
            ->  /api  ->  gunicorn/uvicorn (2-4 workers)  sfd-api.service
PostgreSQL 16 (local or managed)                        sfd-postgres
R2 bucket sfd-academy  (datasets, artefacts, backups)   via boto3 (optional extra)
systemd timer  sfd-backup.timer -> pg_dump -> R2 (nightly, 30-day retention)
```

No orchestration platform is introduced: the workload is a handful of stateless HTTP workers plus one database. Horizontal scale = more uvicorn workers behind nginx.

## 9. Repository layout

```
SFD_Football_Data_Academy.html   legacy single-file dashboard (preserved, repaired, offline fallback)
docs/                            architecture, schema, contracts, security, phases, runbook
scripts/                         one-off tooling (curriculum extraction, backend bootstrap)
backend/
  app/core/       config, security, logging, errors, permissions
  app/db/         engine/session, declarative base, seeders, seed_data/*.json
  app/models/     ORM per bounded context
  app/schemas/    Pydantic contracts
  app/services/   business logic
  app/api/v1/     versioned routers
  app/ai/         provider abstraction, prompts, context assembly, tutor orchestration
  app/workers/    sandbox_worker (separate process)
  app/integrations storage driver (local / R2)
  alembic/        migrations
  tests/          pytest suite (SQLite, no external services)
frontend/
  src/api/        typed client + token refresh
  src/auth/       session context
  src/pages/      overview, curriculum, lesson room, assessment, projects, notebook, datasets, admin
  src/components/ layout, cards, progress, code lab, tutor panel
```

## 10. Out of scope for this iteration

Video content, real-time collaboration, payments, mobile apps, vector-search infrastructure, container orchestration. Each is recorded with a trigger condition in `05-implementation-phases.md` under technical debt.

