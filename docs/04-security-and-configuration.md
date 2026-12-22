# Phase 4 — Security & Configuration Standards

**Rule 1:** every configurable value comes from the environment. Never a hard-coded key, URL, password or bucket name.
**Rule 2:** no secret ever reaches the browser. The frontend receives only `VITE_API_BASE_URL`.
**Rule 3:** the backend decides. AI output is a proposal, never an authoritative write.

## 1. Environment variables

All backend settings use the `SFD_` prefix and are validated by `pydantic-settings` at startup (`app/core/config.py`). Unknown variables are ignored; invalid values stop the process.

## 2. Configuration reference

| Variable | Default | Secret | Purpose |
|---|---|---|---|
| `SFD_ENVIRONMENT` | `local` | no | `local` / `test` / `staging` / `production`. Enables production hardening checks. |
| `SFD_DATABASE_URL` | `sqlite:///./sfd_academy.db` | yes* | SQLAlchemy URL. Production: `postgresql+psycopg://sfd_app:…@db:5432/sfd_academy`. |
| `SFD_SECRET_KEY` | dev-only placeholder | **yes** | HS256 signing key for access tokens. ≥ 32 chars; the placeholder is refused when `SFD_ENVIRONMENT=production`. |
| `SFD_ACCESS_TOKEN_TTL_MINUTES` | `30` | no | Access token lifetime. |
| `SFD_REFRESH_TOKEN_TTL_DAYS` | `14` | no | Refresh token lifetime. |
| `SFD_CORS_ORIGINS` | `["http://localhost:5173"]` | no | JSON list of allowed browser origins. |
| `SFD_BOOTSTRAP_ADMIN_EMAIL` | `admin@sfd.academy` | no | Bootstrap administrator. |
| `SFD_BOOTSTRAP_ADMIN_PASSWORD` | `ChangeMe!2026` | **yes** | Refused in production if unchanged. |
| `SFD_SEED_DEMO_DATA` | `true` | no | Creates demo learner/instructor accounts in non-production. |
| `SFD_AI_BASE_URL` | `https://api.deepseek.com/v1` | no | Any OpenAI-compatible endpoint. |
| `SFD_AI_API_KEY` | empty | **yes** | When empty the deterministic offline tutor provider is used. |
| `SFD_AI_MODEL` | `deepseek-chat` | no | Default chat model. |
| `SFD_AI_TIMEOUT_SECONDS` | `60` | no | Outbound request timeout. |
| `SFD_AI_MAX_CONTEXT_CHARS` | `12000` | no | Cap on assembled context. |
| `SFD_AI_MONTHLY_BUDGET_USD` | `25.0` | no | Hard monthly ceiling across all users. |
| `SFD_AI_USER_REQUESTS_PER_HOUR` | `60` | no | Per-user rate limit. |
| `SFD_AI_PRICE_PROMPT_PER_1M` / `SFD_AI_PRICE_COMPLETION_PER_1M` | `0.27` / `1.10` | no | Cost table used for `ai_usage_events.cost_usd`. |
| `SFD_SANDBOX_TIMEOUT_SECONDS` | `5` | no | Wall-clock limit per run. |
| `SFD_SANDBOX_MEMORY_MB` | `256` | no | POSIX address-space limit. |
| `SFD_SANDBOX_MAX_OUTPUT_CHARS` | `20000` | no | stdout/stderr truncation. |
| `SFD_SANDBOX_RUNS_PER_MINUTE` | `20` | no | Per-user run rate limit. |
| `SFD_STORAGE_DRIVER` | `local` | no | `local` or `r2`. |
| `SFD_STORAGE_LOCAL_ROOT` | `./var/storage` | no | Local object-store root. |
| `SFD_R2_ENDPOINT_URL` / `SFD_R2_BUCKET` / `SFD_R2_ACCESS_KEY_ID` / `SFD_R2_SECRET_ACCESS_KEY` | empty | **yes** | Cloudflare R2 (S3 API). |
| `SFD_MAX_UPLOAD_MB` | `25` | no | Dataset upload ceiling. |
| `SFD_LOG_LEVEL` | `INFO` | no | Structured log level. |

\* a connection string contains credentials, so it is treated as a secret even though it is not a token.

## 3. Authentication model

- **Passwords:** bcrypt (cost factor 12). Minimum 10 characters, at least one letter and one digit. Hashes are compared in constant time.
- **Access token:** JWT HS256, claims `sub`, `typ=access`, `jti`, `iat`, `exp`, `iss`. TTL from config (30 min). Sent as `Authorization: Bearer <token>`.
- **Refresh token:** 32 random bytes (URL-safe), stored **only as a SHA-256 hash** in `refresh_tokens` with expiry, user agent and IP. Rotation on every refresh: the presented token is revoked and linked to its replacement. Re-use of a revoked token revokes the user's whole token family (theft detection).
- **Logout:** revokes the presented refresh token.
- **Immediate effect:** roles and permissions are read from the database on every request, so deactivating a user or removing a role applies on the next call. Access tokens live at most 30 minutes — accepted and documented, mitigated by the short TTL.
- **Login throttling:** per-email failed-attempt counter (10 failures / 15 min) returns `429` with `Retry-After`. Counters are in-process for a single-VM deployment; TD-5 covers moving them to Redis/DB when the API is scaled out.

## 4. Authorisation model (RBAC)

| Permission | learner | instructor | admin |
|---|:--:|:--:|:--:|
| `curriculum:read` | ✓ | ✓ | ✓ |
| `curriculum:write` | – | ✓ | ✓ |
| `progress:read` (own) | ✓ | ✓ | ✓ |
| `progress:read_all` | – | ✓ | ✓ |
| `assessment:attempt` | ✓ | ✓ | ✓ |
| `assessment:grade` | – | ✓ | ✓ |
| `assessment:read_all` | – | ✓ | ✓ |
| `ai:use` | ✓ | ✓ | ✓ |
| `ai:admin` | – | – | ✓ |
| `lab:run` | ✓ | ✓ | ✓ |
| `datasets:read` | ✓ | ✓ | ✓ |
| `datasets:write` | – | ✓ | ✓ |
| `projects:submit` | ✓ | ✓ | ✓ |
| `projects:review` | – | ✓ | ✓ |
| `users:manage` | – | – | ✓ |
| `audit:read` | – | – | ✓ |

Enforcement: `require_permissions("code", …)` is a FastAPI dependency on every route. Ownership checks live in services (`_assert_owner`), so an IDOR requires a service bug, not a route typo. Every privileged mutation writes an `audit_logs` entry with actor, action, resource and request metadata.

## 5. Error envelope

```json
{
  "error": {
    "code": "validation_error",
    "message": "Request validation failed.",
    "details": [{"loc": ["body", "email"], "msg": "..."}],
    "request_id": "8a1c…"
  }
}
```

| HTTP | `code` examples |
|---|---|
| 400 | `bad_request`, `invalid_state` |
| 401 | `not_authenticated`, `invalid_credentials`, `token_expired` |
| 403 | `permission_denied`, `not_enrolled` |
| 404 | `not_found` |
| 409 | `conflict`, `already_enrolled`, `already_submitted` |
| 413 | `payload_too_large` |
| 422 | `validation_error` |
| 429 | `rate_limited`, `ai_budget_exceeded` |
| 502 | `ai_provider_error` |
| 500 | `internal_error` (details never leak stack traces) |

## 6. Logging

- JSON lines to stdout: `ts`, `level`, `logger`, `event`, `request_id`, `user_id`, `method`, `path`, `status`, `duration_ms`, plus event-specific fields.
- Request/response bodies are **not** logged; passwords, tokens, API keys and dataset contents never appear in logs.
- Exceptions log `error.type`, `error.message` and a trimmed traceback.
- Each response carries `X-Request-ID`; the frontend shows it in error toasts so support can correlate.

## 7. AI-specific controls

- Prompt templates are versioned in code (`app/ai/prompts.py`) and forbid the model from claiming to change grades, enrolment or records.
- Context assembly is capped by `SFD_AI_MAX_CONTEXT_CHARS`; the context digest is stored on the assistant message for reproducibility.
- Monthly budget and per-user rate limits are checked **before** the provider call and recorded after it, success or failure.
- Provider errors surface as `502 ai_provider_error`; the learner's message is still persisted so no work is lost.
- API keys live only in the API process environment. The browser calls the backend and never the AI provider directly.

## 8. Input & upload controls

- Uploads: allow-listed formats (`csv`, `json`, `ndjson`), max `SFD_MAX_UPLOAD_MB`, filename reduced to a slug, content stored under a generated key, SHA-256 checksum recorded.
- CSV/JSON parsing uses `pandas` on a size-capped byte stream; no `eval`, no `pickle`, no formula evaluation.
- Request bodies are validated by Pydantic schemas with explicit length limits on text fields.
- SQL is always parameterised through SQLAlchemy; no string-built queries.

## 9. Sandbox controls

See `01-architecture.md §7`. Additional rules: source size limit (20,000 characters), one process per run, no networking libraries in the allow-list, output truncation, per-user rate limit, and every invocation recorded in `code_runs`.

## 10. Secrets handling in the repository

- `.env` is git-ignored; `.env.example` documents every variable with safe local values.
- Frontend reads only `VITE_API_BASE_URL`; no `VITE_*` secret is ever defined.
- Production secrets are injected by systemd `EnvironmentFile=` with `0600` permissions (or a secret manager) — never committed, never baked into images.

