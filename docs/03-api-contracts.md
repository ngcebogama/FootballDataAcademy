# Phase 3 — API Contracts

**Base path:** `/api/v1` · **Machine-readable contract:** `GET /api/v1/openapi.json` · **Docs UI:** `/docs` (Swagger UI) and `/redoc`.
**Content type:** `application/json` except dataset download (`text/csv` / `application/json`).
**Auth:** `Authorization: Bearer <access_token>` on everything except `/health/*`, `/meta`, `/auth/register`, `/auth/login`, `/auth/refresh`.
**Errors:** every non-2xx response uses the envelope in `04-security-and-configuration.md §5`.
**Versioning:** additive changes stay in `/api/v1`; breaking changes introduce `/api/v2` with a deprecation window.

The live OpenAPI document is generated from the Pydantic schemas, so it cannot drift from the implementation.

## 1. System

| Method | Path | Auth | Description |
|---|---|---|---|
| GET | `/health/live` | – | Liveness probe (`status: ok`). |
| GET | `/health/ready` | – | Readiness: database connectivity, version, AI provider name. |
| GET | `/meta` | – | Application name, version, environment. |

## 2. Authentication (`/auth`)

| Method | Path | Auth | Body / notes |
|---|---|---|---|
| POST | `/auth/register` | – | `{email, password, full_name}` → `201 TokenPair`. Creates a **learner** only; staff accounts come from an admin. |
| POST | `/auth/login` | – | `{email, password}` → `TokenPair`. Throttled: 10 failures / 15 min → `429 rate_limited`. |
| POST | `/auth/refresh` | – | `{refresh_token}` → `TokenPair` with a **rotated** refresh token. Re-use revokes the family. |
| POST | `/auth/logout` | bearer | `{refresh_token}` → revokes it. |
| GET | `/auth/me` | bearer | `UserDetail` including effective `permissions`. |

`TokenPair` = `{access_token, refresh_token, token_type: "bearer", expires_in, user: UserDetail}`.

## 3. Curriculum (`/curriculum`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/curriculum/programmes` | `curriculum:read` | Unpublished included only for `curriculum:write`. |
| GET | `/curriculum/programmes/{slug}` | `curriculum:read` | Full outline: modules → lessons → competencies. |
| GET | `/curriculum/lessons/{lesson_id}` | `curriculum:read` | Lesson with ordered `blocks` and context titles. |
| GET | `/curriculum/competencies` | `curriculum:read` | Competency catalogue. |
| POST | `/curriculum/programmes` | `curriculum:write` | `ProgrammeCreate` (slug pattern `^[a-z0-9]+(-[a-z0-9]+)*$`). |
| PATCH | `/curriculum/programmes/{id}` | `curriculum:write` | Partial update. |
| POST | `/curriculum/programmes/{id}/modules` | `curriculum:write` | `ModuleCreate`. |
| PATCH | `/curriculum/modules/{id}` | `curriculum:write` | Partial update / reorder via `position`. |
| POST | `/curriculum/modules/{id}/lessons` | `curriculum:write` | `LessonCreate` incl. `competency_codes`. |
| PATCH | `/curriculum/lessons/{id}` | `curriculum:write` | Partial update. |
| PUT | `/curriculum/lessons/{id}/blocks` | `curriculum:write` | Replace all blocks. |
| POST | `/curriculum/import` | `curriculum:write` | **Plug-and-play** upsert of an outline document (`{payload, replace_existing}`). Idempotent; bumps `programme.version`. |
| GET | `/curriculum/export/{slug}` | `curriculum:write` | Canonical outline document (round-trips through `/import`). |

Block kinds: `objective`, `concept`, `football_application`, `code_example`, `exercise`, `deliverable`, `callout`, `note`.

## 4. Learning (`/learning`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/learning/dashboard` | `progress:read` | Aggregate progress, latest quiz score, streak, competency evidence. |
| GET | `/learning/enrollments` | `progress:read` | Own enrolments with derived progress. |
| POST | `/learning/enroll` | `progress:read` | `{programme_slug}` or `{programme_id}`. Idempotent. |
| PUT | `/learning/lessons/{lesson_id}/progress` | `progress:read` | `{status, time_spent_seconds, last_block_position}`. Auto-enrols; completing every published lesson marks the enrolment `completed`. |
| GET/POST | `/learning/notes` | `progress:read` | Notebook list / create. |
| PATCH/DELETE | `/learning/notes/{id}` | `progress:read` | Owner only (`403` otherwise). |

## 5. Assessment (`/assessments`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/assessments/quizzes` | `assessment:attempt` | Published quizzes. |
| GET | `/assessments/quizzes/{id}` | `assessment:attempt` | Questions **without** `correct_index`/`explanation`. |
| POST | `/assessments/quizzes/{id}/attempts` | `assessment:attempt` | `201 AttemptStartResponse`. `max_attempts` → `400 invalid_state`. |
| POST | `/assessments/attempts/{id}/submit` | `assessment:attempt` | `{answers:[{question_id, response}]}` → `AttemptOut`. Graded server-side; second submit → `400`. |
| GET | `/assessments/attempts/{id}` | owner or `assessment:read_all` | Attempt with per-question feedback (revealed after submission). |
| GET | `/assessments/attempts` | `assessment:attempt` | Own attempts (latest 50). |
| POST | `/assessments/attempts/{id}/grade` | `assessment:grade` | `ManualGradeRequest` — the only way to commit a manual or AI-proposed grade. |
| POST | `/assessments/attempts/{id}/questions/{qid}/ai-proposal` | `assessment:grade` + `ai:use` | Stores `ai_proposed_points`/`ai_feedback`; **never** changes `awarded_points`. |
| GET | `/assessments/competencies` | `assessment:attempt` | Own competency evidence (score, level 0-4, evidence count). |

Answer shapes: MCQ `{"selected_index": 2}`; short answer `{"text": "..."}`; code `{"code": "..."}`.

## 6. AI tutor (`/tutor`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/tutor/info` | `ai:use` | Provider, model, online flag, monthly budget/spend. |
| GET | `/tutor/conversations` | `ai:use` | Own conversations. |
| POST | `/tutor/conversations` | `ai:use` | `{lesson_id?, title?, mode}` — mode `tutor\|code_review\|grading`. |
| GET | `/tutor/conversations/{id}` | owner | Conversation with message history. |
| POST | `/tutor/conversations/{id}/messages` | `ai:use` | `{message}` → `ChatResponse` (assistant message + usage). Budget → `429 ai_budget_exceeded`; hourly limit → `429 rate_limited`; provider failure → `502 ai_provider_error` (the user message is still persisted). |
| POST | `/tutor/conversations/{id}/archive` | owner | Marks archived. |
| GET | `/tutor/usage?month=YYYY-MM` | `ai:admin` | Requests, tokens, cost, budget remaining, breakdown by purpose and user. |

## 7. Coding laboratory (`/labs`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| POST | `/labs/runs` | `lab:run` | `{code, lesson_id?, stdin?, language: "python"}` → `201 CodeRunOut`. Status: `succeeded`, `syntax_error`, `runtime_error`, `timeout`, `rejected`, `error`. Rate limit `429`. |
| GET | `/labs/runs` | `lab:run` | Own run history. |
| GET | `/labs/runs/{id}` | owner | Single run incl. `ai_review`. |
| POST | `/labs/runs/{id}/review` | owner + `ai:use` | AI code review; stores the review on the run and in a `code_review` conversation. |

## 8. Datasets (`/datasets`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/datasets` | `datasets:read` | Public datasets plus own private ones. |
| GET | `/datasets/{id}` | `datasets:read` | Metadata + column profile. |
| GET | `/datasets/{id}/preview?offset=&limit=` | `datasets:read` | Rows via the format adapter (limit ≤ 200). |
| GET | `/datasets/{id}/profile` | `datasets:read` | Numeric summary, missing cells, duplicate rows. |
| GET | `/datasets/{id}/download` | `datasets:read` | Raw file stream. |
| POST | `/datasets` | `datasets:write` | Multipart: `file`, `name`, `description?`, `is_public?`, `tags?` (CSV/JSON/NDJSON). |
| PATCH | `/datasets/{id}` | `datasets:write` + owner | Name/description/visibility/tags. |
| DELETE | `/datasets/{id}` | `datasets:write` + owner | Removes the object and the registry entry. |

## 9. Projects & portfolio

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET | `/projects?programme_id=` | `curriculum:read` | Published projects with checklists. |
| GET | `/projects/{id}` | `curriculum:read` | Single project. |
| POST | `/projects/submissions` | `projects:submit` | `{project_id, title, content, dataset_id?, submit}`. |
| GET | `/projects/submissions` | `projects:submit` | Own submissions; `all_learners=true` with `projects:review`. |
| GET/PATCH | `/projects/submissions/{id}` | owner (reviewer may read) | PATCH can submit a draft; graded submissions are immutable (`400`). |
| POST | `/projects/submissions/{id}/review` | `projects:review` | `{status, score, max_score, feedback}` — authoritative grade. |
| GET/POST | `/portfolio` | `projects:submit` | Own portfolio items. |
| DELETE | `/portfolio/{id}` | owner | Remove an item. |

## 10. Administration (`/admin`)

| Method | Path | Permission | Notes |
|---|---|---|---|
| GET/POST | `/admin/users` | `users:manage` | List / create users with roles. |
| PATCH | `/admin/users/{id}` | `users:manage` | Update name, roles, active flag, password. Self-deactivation → `409`. |
| GET | `/admin/roles` | `users:manage` | Roles with their permission codes. |
| GET | `/admin/audit-logs?limit=&action=` | `audit:read` | Audit trail (latest first). |
| GET | `/admin/programmes/{id}/learners` | `progress:read_all` | Instructor overview of enrolment and derived progress. |

## 11. Contract test coverage

`tests/test_system.py::test_openapi_contract_is_served` asserts the contract is served and lists the core paths. Every endpoint above has at least one behavioural test asserting status codes **and** the permission boundary (see `05-implementation-phases.md`).

