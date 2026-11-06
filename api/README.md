# sindri-api

Sindri's REST API: FastAPI, SQLAlchemy 2, Alembic and PostgreSQL, with Valkey for the job queue and live events. Only the API touches the database and holds the credential encryption key. See the architecture (docs: design/architecture.md).

**Status:** roadmap step 3a. The skeleton exists: settings, token authentication and a health endpoint. Data model, jobs and events follow.

## Development

The API runs as a process on the host. PostgreSQL and Valkey run as rootless containers from `sindri-deploy`:

```
../sindri-deploy/dev/dev.py up
set -a; . ~/.local/state/sindri-dev/env; set +a

python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/alembic upgrade head
.venv/bin/python -m sindri_api            # http://127.0.0.1:8000/api/docs
.venv/bin/pytest                         # uses its own throwaway database
```

## Settings

| Variable | Meaning |
|---|---|
| `SINDRI_DATABASE_URL` | `postgresql+psycopg://...` |
| `SINDRI_VALKEY_URL` | `redis://:<password>@host:port/0` |
| `SINDRI_ADMIN_TOKEN` | Bearer token for API users, at least 32 characters. Real users come later. |
| `SINDRI_WORKER_TOKEN` | Bearer token for the worker's internal endpoints. Must differ from the admin token. |
| `SINDRI_SECRET_KEY` | 32 bytes, base64: encrypts stored credentials (AES-256-GCM) |
| `SINDRI_CA_KEY` | SSH user CA that signs gateway certificates. In development, the lab's CA. |

## Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | Database and Valkey reachability |
| `GET /api/me` | admin | Who the token belongs to |
