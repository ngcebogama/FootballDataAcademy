# Operations Runbook (Linux VM)

## 1. Roles in the deployment

| Component | Process | Notes |
|---|---|---|
| `sfd-api` | `uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2` | systemd unit, env from `/etc/sfd/sfd.env` (0600) |
| `sfd-web` | nginx serving `frontend/dist` + proxying `/api` to `sfd-api` | TLS terminated here |
| PostgreSQL | local service or managed instance | `SFD_DATABASE_URL=postgresql+psycopg://…` |
| Object storage | Cloudflare R2 bucket via S3 API | `SFD_STORAGE_DRIVER=r2` |
| Sandbox | child processes of `sfd-api` (`python -I sandbox_worker.py`) | no network egress needed |

## 2. First deployment

```bash
sudo useradd --system --create-home sfd
sudo -u sfd git clone <repo> /opt/sfd-academy
cd /opt/sfd-academy/backend
sudo -u sfd python3.12 -m venv .venv
sudo -u sfd .venv/bin/pip install -U pip
sudo -u sfd .venv/bin/pip install fastapi 'uvicorn[standard]' 'sqlalchemy>=2' alembic \
    pydantic pydantic-settings PyJWT bcrypt email-validator python-multipart httpx pandas \
    'psycopg[binary]' 'boto3'   # boto3 only needed when SFD_STORAGE_DRIVER=r2
```

`/etc/sfd/sfd.env` (mode 0600, owner `sfd`):
```
SFD_ENVIRONMENT=production
SFD_DATABASE_URL=postgresql+psycopg://sfd_app:…@127.0.0.1:5432/sfd_academy
SFD_SECRET_KEY=<openssl rand -base64 48>
SFD_BOOTSTRAP_ADMIN_EMAIL=admin@your-domain
SFD_BOOTSTRAP_ADMIN_PASSWORD=<one-time strong password>
SFD_CORS_ORIGINS=["https://academy.your-domain"]
SFD_AI_BASE_URL=https://api.deepseek.com/v1
SFD_AI_API_KEY=<provider key>
SFD_AI_MODEL=deepseek-chat
SFD_STORAGE_DRIVER=r2
SFD_R2_ENDPOINT_URL=…
SFD_R2_BUCKET=sfd-academy
SFD_R2_ACCESS_KEY_ID=…
SFD_R2_SECRET_ACCESS_KEY=…
```

Database bootstrap:
```bash
sudo -u postgres psql -c "CREATE ROLE sfd_app LOGIN PASSWORD '<strong>';"
sudo -u postgres createdb -O sfd_app sfd_academy
cd /opt/sfd-academy/backend
set -a; . /etc/sfd/sfd.env; set +a
.venv/bin/alembic upgrade head
.venv/bin/python -m app.db.seed --no-demo
```

Frontend:
```bash
cd /opt/sfd-academy/frontend
npm ci && VITE_API_BASE_URL=/api/v1 npm run build   # outputs dist/
```

`sfd-api.service`:
```ini
[Unit]
Description=SFD Academy API
After=network.target postgresql.service

[Service]
User=sfd
WorkingDirectory=/opt/sfd-academy/backend
EnvironmentFile=/etc/sfd/sfd.env
ExecStart=/opt/sfd-academy/backend/.venv/bin/uvicorn app.main:app --host 127.0.0.1 --port 8000 --workers 2
Restart=on-failure
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=strict
ProtectHome=true
ReadWritePaths=/var/lib/sfd /opt/sfd-academy/backend/var

[Install]
WantedBy=multi-user.target
```

nginx (excerpt):
```nginx
server {
    listen 443 ssl http2;
    server_name academy.your-domain;
    root /opt/sfd-academy/frontend/dist;

    location /api/ { proxy_pass http://127.0.0.1:8000; proxy_set_header X-Forwarded-For $remote_addr; }
    location /docs { proxy_pass http://127.0.0.1:8000; }
    location / { try_files $uri /index.html; }
}
```

## 3. Configuration rules

- Production startup refuses the default `SFD_SECRET_KEY`, the default admin password, or wildcard CORS (`Settings.validate_runtime`).
- The frontend build receives only `VITE_API_BASE_URL`; no secret is ever compiled into assets.
- Change any value by editing `/etc/sfd/sfd.env` and running `systemctl restart sfd-api`.

## 4. Backups & restore

Nightly dump + upload (systemd timer `sfd-backup.timer`, 02:15 UTC):
```bash
#!/usr/bin/env bash
set -euo pipefail
STAMP=$(date -u +%Y%m%dT%H%M%SZ)
FILE=/var/lib/sfd/backups/sfd_academy_${STAMP}.sql.gz
pg_dump --no-owner --format=plain "${SFD_DATABASE_URL}" | gzip -9 > "$FILE"
rclone copy "$FILE" r2:sfd-academy/backups/db/ --no-traverse
find /var/lib/sfd/backups -name '*.sql.gz' -mtime +14 -delete
```
- **Objects:** R2 versioning on the `sfd-academy` bucket (lifecycle: keep 30 days of non-current versions).
- **RPO:** 24 h for the database (nightly dump); objects are versioned continuously.
- **Restore drill (quarterly):**
  ```bash
  rclone copy r2:sfd-academy/backups/db/sfd_academy_<stamp>.sql.gz /tmp/
  createdb -O sfd_app sfd_academy_restore
  gunzip -c /tmp/sfd_academy_<stamp>.sql.gz | psql postgresql://sfd_app:***@127.0.0.1/sfd_academy_restore
  ```
  Validate row counts (`SELECT count(*) FROM users;`) and `/health/ready` against the restored database before promotion.

## 5. Monitoring & health

- `GET /api/v1/health/live` — process liveness (systemd / uptime probe).
- `GET /api/v1/health/ready` — DB connectivity + AI provider name; alert if `database != ok`.
- Logs are JSON on stdout (`journalctl -u sfd-api -o cat`), correlated by `request_id`; the same id is returned to the browser in `X-Request-ID`.
- AI spend: `GET /api/v1/tutor/usage` (admin) or the Administration page. Budget exhaustion returns `429 ai_budget_exceeded`; raise `SFD_AI_MONTHLY_BUDGET_USD` deliberately.
- Sandbox: alert on sustained `code_runs.status = 'timeout'` volume.

## 6. Common operations

| Task | Command |
|---|---|
| Apply migrations | `.venv/bin/alembic upgrade head` |
| Re-seed curriculum (idempotent) | `.venv/bin/python -m app.db.seed --no-demo` |
| Force re-import of curriculum content | `.venv/bin/python -m app.db.seed --force --no-demo` |
| Export OpenAPI | `curl -s http://127.0.0.1:8000/api/v1/openapi.json > docs/openapi.json` |
| Rotate a user's password | Admin page → `PATCH /api/v1/admin/users/{id}` with `password` |
| Revoke all sessions for a user | `UPDATE refresh_tokens SET revoked_at = now() WHERE user_id = '…' AND revoked_at IS NULL;` |

## 7. Sandbox hardening on the VM (recommended next step)

The worker already runs as an isolated process with a clean environment. On the production VM, run it in a container with no network and a read-only rootfs:

```yaml
services:
  sandbox:
    image: python:3.12-slim
    read_only: true
    network_mode: none
    mem_limit: 512m
    pids_limit: 32
    tmpfs: [/tmp]
```
`SFD_SANDBOX_PYTHON=/usr/local/bin/sfd-sandbox-python` where the wrapper runs:
`docker run --rm -i --network none --memory 512m -v /opt/sfd-academy/backend/app/workers:/worker:ro python:3.12-slim python -I /worker/sandbox_worker.py`.
This closes TD-6 without changing the API contract.

## 8. Incident playbook

| Symptom | First checks | Action |
|---|---|---|
| `502` from nginx | `systemctl status sfd-api`, journal | restart unit; if crash-looping check `SFD_*` env and migrations |
| `health/ready` shows `degraded` | Postgres status, disk space | verify `SFD_DATABASE_URL`, pg logs |
| Tutor returns `429 ai_budget_exceeded` | `/tutor/usage` | raise budget or wait for month rollover |
| Tutor returns `502 ai_provider_error` | provider status page, key validity | rotate `SFD_AI_API_KEY`; remove the key to fall back to the offline provider |
| Code lab all `error` | `SFD_SANDBOX_PYTHON` path, disk/tmp | manual check: `echo '{"code":"print(1)"}' \| python -I app/workers/sandbox_worker.py` |
| Login throttled for a real user | counters are in-process | restarting the API clears them (TD-5) |

