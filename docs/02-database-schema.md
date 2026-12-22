# Phase 2 — Database Schema & Entity Relationships

**Target:** PostgreSQL 16+ (production), SQLite 3 (local development, automated tests).
**Primary keys:** UUID v4 (`sa.Uuid`) on every table except pure association tables.
**Timestamps:** `created_at` / `updated_at` are timezone-aware UTC and set by the ORM mixin.
**Portability:** `JSON` columns use `sqlalchemy.JSON().with_variant(JSONB, "postgresql")` so production gets JSONB indexing while SQLite stays usable.

## 1. Entity relationship map

```
roles ──< role_permissions >── permissions
  │
  └──< user_roles >── users ──< refresh_tokens
                        │
                        ├──< enrollments ──> programmes ──< modules ──< lessons ──< lesson_blocks
                        │         │                                              │
                        │         └──< lesson_progress ────────────────────────────┘
                        │
                        ├──< learner_notes
                        ├──< conversations ──< messages
                        ├──< ai_usage_events
                        ├──< code_runs
                        ├──< quiz_attempts ──< quiz_attempt_answers ──> quiz_questions ──> quizzes
                        ├──< learner_competencies ──> competencies ──< lesson_competencies >── lessons
                        ├──< project_submissions ──> projects ──> programmes
                        └──< portfolio_items

quizzes ──> lessons (optional)      rubrics ──< rubric_criteria
datasets (standalone registry)      audit_logs (append-only)      reference_chunks (retrieval index)
```

## 2. Identity & access

| Table | Columns | Constraints / notes |
|---|---|---|
| `users` | `id`, `email`, `hashed_password`, `full_name`, `is_active`, `last_login_at`, `created_at`, `updated_at` | `email` unique, lower-cased, indexed. Never stores plaintext passwords. |
| `roles` | `id`, `name`, `description` | `name` unique (`learner`, `instructor`, `admin`). |
| `permissions` | `id`, `code`, `description` | `code` unique (`curriculum:write`, `assessment:grade`, …). |
| `user_roles` | `user_id`, `role_id` | Composite PK, both FKs `ON DELETE CASCADE`. |
| `role_permissions` | `role_id`, `permission_id` | Composite PK, both FKs `ON DELETE CASCADE`. |
| `refresh_tokens` | `id`, `user_id`, `token_hash`, `expires_at`, `revoked_at`, `replaced_by_id`, `user_agent`, `ip_address`, `created_at` | Only the SHA-256 hash is stored. Rotation revokes the old row and links the replacement. |

Permissions are resolved per request with a join (`users → user_roles → role_permissions → permissions`) so a role change or deactivation takes effect immediately, independent of token lifetime.

## 3. Curriculum (outline, plug-and-play)

The legacy dashboard flattened everything into one "module" array. The schema separates the **outline** (programme → modules → lessons) from the **lesson body** (ordered typed blocks), so a curriculum is data that can be authored, reordered, versioned and imported without a code change.

| Table | Columns | Constraints / notes |
|---|---|---|
| `programmes` | `id`, `slug`, `title`, `tagline`, `description`, `level`, `duration_weeks`, `version`, `is_published`, `position`, `created_at`, `updated_at` | `slug` unique. `version` increments on structural import. |
| `modules` | `id`, `programme_id`, `slug`, `title`, `description`, `position`, `is_published` | `programme_id → programmes.id ON DELETE CASCADE`; unique (`programme_id`, `slug`). Maps 1:1 to the legacy "week". |
| `lessons` | `id`, `module_id`, `slug`, `title`, `topic`, `objective`, `estimated_minutes`, `position`, `is_published`, timestamps | `module_id → modules.id ON DELETE CASCADE`; unique (`module_id`, `slug`). Maps 1:1 to a legacy "module". |
| `lesson_blocks` | `id`, `lesson_id`, `kind`, `title`, `body`, `code`, `position`, `meta` (JSON) | `kind ∈ {objective, concept, football_application, code_example, exercise, deliverable, callout, note}`. Ordered by `position`. |
| `competencies` | `id`, `code`, `name`, `description`, `domain` | `code` unique (e.g. `PY.DATA_STRUCTURES`). `domain ∈ {data, python, sql, statistics, analytics, tactics, recruitment, ml, communication}`. |
| `lesson_competencies` | `lesson_id`, `competency_id` | Composite PK. Declares which competencies a lesson develops. |

Legacy field mapping used by the seeder: `goal → lessons.objective`, `learn → concept`, `football → football_application`, `code → code_example`, `exercise → exercise`, `deliverable → deliverable`.

## 4. Enrolment, progression & notebook

| Table | Columns | Constraints / notes |
|---|---|---|
| `enrollments` | `id`, `user_id`, `programme_id`, `status`, `enrolled_at`, `completed_at` | Unique (`user_id`, `programme_id`). `status ∈ {active, completed, withdrawn}`. |
| `lesson_progress` | `id`, `enrollment_id`, `lesson_id`, `status`, `started_at`, `completed_at`, `time_spent_seconds`, `last_block_position` | Unique (`enrollment_id`, `lesson_id`). `status ∈ {in_progress, completed}`. |
| `learner_notes` | `id`, `user_id`, `lesson_id` (nullable), `title`, `content`, timestamps | Replaces the legacy `localStorage` notebook. |

Progress is **derived, never stored as a percentage**: the service counts published lessons versus completed `lesson_progress` rows, so adding or reordering lessons keeps every learner's progress truthful.

## 5. Assessment, rubrics & competency evidence

| Table | Columns | Constraints / notes |
|---|---|---|
| `rubrics` | `id`, `code`, `title`, `description`, `total_points` | `code` unique. Used for written work and code review. |
| `rubric_criteria` | `id`, `rubric_id`, `code`, `title`, `description`, `max_points`, `position` | `rubric_id → rubrics.id ON DELETE CASCADE`. |
| `quizzes` | `id`, `programme_id`, `module_id`, `lesson_id`, `slug`, `title`, `description`, `kind`, `passing_percentage`, `max_attempts`, `time_limit_minutes`, `is_published`, `position` | `kind ∈ {knowledge_check, lesson_check, practical}`. A quiz may attach to a lesson, a module or the whole programme. |
| `quiz_questions` | `id`, `quiz_id`, `kind`, `prompt`, `options` (JSON), `correct_index`, `expected_answer`, `explanation`, `points`, `position`, `competency_id`, `rubric_id` | `kind ∈ {multiple_choice, short_answer, code}`. Correct answers are **never** returned to learners before submission. |
| `quiz_attempts` | `id`, `quiz_id`, `user_id`, `enrollment_id`, `status`, `started_at`, `submitted_at`, `graded_at`, `score`, `max_score`, `percentage`, `passed` | `status ∈ {in_progress, submitted, graded}`. |
| `quiz_attempt_answers` | `id`, `attempt_id`, `question_id`, `response` (JSON), `is_correct`, `awarded_points`, `max_points`, `feedback`, `graded_by`, `graded_at` | Unique (`attempt_id`, `question_id`). `graded_by ∈ {auto, ai_proposed, instructor}`. |
| `learner_competencies` | `id`, `user_id`, `competency_id`, `score`, `level`, `evidence_count`, `updated_at` | Unique (`user_id`, `competency_id`). `score` 0-100, `level` 0-4 derived from score bands. |

**Grading rules (authoritative, server-side):**

1. `multiple_choice` — compared against `correct_index` on the server; the client never sees the key before submission.
2. `short_answer` — normalised keyword/answer match when `expected_answer` is configured; otherwise it is stored as `is_correct = NULL` and flagged for instructor review.
3. `code` — never auto-graded from text. It is graded by an instructor (optionally using an AI proposal) and may reference a `code_runs` record.
4. `ai_proposed` scores are **never included** in `score`, `percentage`, `passed` or competency evidence until an instructor accepts them.
5. Mastery band: `< 50 → 0 (not yet)`, `50-64 → 1 (emerging)`, `65-79 → 2 (developing)`, `80-89 → 3 (proficient)`, `≥ 90 → 4 (advanced)`.

## 6. AI tutor, context & usage

| Table | Columns | Constraints / notes |
|---|---|---|
| `conversations` | `id`, `user_id`, `title`, `lesson_id`, `mode`, `is_archived`, `created_at`, `updated_at` | `mode ∈ {tutor, code_review, grading}`. A conversation is always scoped to a learner. |
| `messages` | `id`, `conversation_id`, `role`, `content`, `model`, `prompt_tokens`, `completion_tokens`, `latency_ms`, `context_digest`, `meta` (JSON), `created_at` | `role ∈ {user, assistant, system}`. Ordered by `created_at`, `id`. |
| `ai_usage_events` | `id`, `user_id`, `conversation_id`, `request_id`, `provider`, `model`, `purpose`, `prompt_tokens`, `completion_tokens`, `total_tokens`, `cost_usd`, `latency_ms`, `status`, `error_code`, `created_at` | Append-only. Drives cost monitoring and the monthly budget guard. Indexed on (`created_at`) and (`user_id`, `created_at`). |
| `reference_chunks` | `id`, `source_type`, `source_id`, `title`, `content`, `keywords`, `updated_at` | Retrieval index built from lessons, competencies and dataset documentation. Rebuilt when curriculum is imported. |

The AI layer may write only to these four tables. There is no code path from the AI module to `users`, `enrollments`, `lesson_progress`, `quiz_attempt_*` or `learner_competencies`.

## 7. Coding laboratory

| Table | Columns | Constraints / notes |
|---|---|---|
| `code_runs` | `id`, `user_id`, `lesson_id`, `language`, `source_code`, `stdin`, `status`, `stdout`, `stderr`, `exit_code`, `duration_ms`, `timed_out`, `ai_review`, `created_at` | `status ∈ {succeeded, runtime_error, syntax_error, timeout, rejected, error}`. Output truncated to `SFD_SANDBOX_MAX_OUTPUT_CHARS`. Indexed on (`user_id`, `created_at`) for rate limiting. |

## 8. Datasets

| Table | Columns | Constraints / notes |
|---|---|---|
| `datasets` | `id`, `slug`, `name`, `description`, `format`, `storage_key`, `file_name`, `size_bytes`, `row_count`, `column_count`, `columns` (JSON), `profile` (JSON), `checksum_sha256`, `is_public`, `owner_id`, `tags` (JSON), `version`, timestamps | `slug` unique. `format ∈ {csv, json, ndjson}` (registry is adapter-based; adding a format is one adapter class). |

`columns` stores `[{name, dtype, non_null, null_count, unique_count, sample}]` so a learner can choose a dataset without downloading it. `storage_key` is an opaque object key resolved by the storage driver (local disk or Cloudflare R2) — the database never stores absolute paths.

## 9. Projects, submissions & portfolio

| Table | Columns | Constraints / notes |
|---|---|---|
| `projects` | `id`, `programme_id`, `module_id`, `slug`, `title`, `description`, `brief`, `checklist` (JSON), `rubric_id`, `position`, `is_published`, `required_for_completion` | `slug` unique. Replaces the legacy `localStorage` checklists. |
| `project_submissions` | `id`, `project_id`, `user_id`, `enrollment_id`, `title`, `content`, `dataset_id`, `status`, `submitted_at`, `score`, `max_score`, `feedback`, `reviewed_by_id`, `reviewed_at`, timestamps | `status ∈ {draft, submitted, in_review, changes_requested, graded}`. Only `graded` submissions contribute competency evidence. |
| `portfolio_items` | `id`, `user_id`, `title`, `summary`, `kind`, `ref_type`, `ref_id`, `is_public`, `created_at` | `kind ∈ {project_submission, code_run, dataset_analysis, note}`. Learners publish evidence; visibility is a backend decision. |

## 10. Audit trail

| Table | Columns | Constraints / notes |
|---|---|---|
| `audit_logs` | `id`, `actor_user_id`, `action`, `resource_type`, `resource_id`, `ip_address`, `user_agent`, `metadata` (JSON), `created_at` | Append-only. Written for every privileged mutation: curriculum changes, grading, role changes, enrolment changes, AI budget changes, dataset uploads/deletions, sandbox invocations, submission reviews. |

## 11. Migration & seeding strategy

- Alembic owns the schema. `alembic upgrade head` is the only supported way to create or change tables; `Base.metadata.create_all` is used **only** by the test fixture.
- Seeding (`python -m app.db.seed`) is idempotent: roles/permissions upsert by natural key, curriculum upserts by slug, demo users only when `SFD_SEED_DEMO_DATA=true` and `SFD_ENVIRONMENT != production`.
- The bootstrap administrator is created from `SFD_BOOTSTRAP_ADMIN_EMAIL` / `SFD_BOOTSTRAP_ADMIN_PASSWORD`. In production the default password is refused at startup.


