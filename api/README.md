# sindri-api

Sindri's REST API: FastAPI, SQLAlchemy 2, Alembic and PostgreSQL, with Valkey for the job queue and live events. Only the API touches the database and holds the credential encryption key. See the architecture (docs: design/architecture.md).

**Status:** roadmap step 3 done. Data model and CRUD API; launching puts a job on the Valkey queue, workers take it, their events (masked by the worker) are stored and streamed live, and the API signs each job's gateway certificate.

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
| `SINDRI_CERT_VALIDITY_HOURS` | How long a job's gateway certificate is valid, default 8. Open connections outlive it; only reconnects after that fail. |
| `SINDRI_VALKEY_PREFIX` | Key prefix for the queue and event stream, default `sindri`. Tests use their own. |

## Data model

| Resource | Notes |
|---|---|
| Credentials | Username plus SSH key, password and become password, encrypted with AES-256-GCM (the row's id is bound as associated data). The API never returns secret values, only `has_ssh_private_key`, `has_password` and `has_become_password`. In a PATCH, `null` clears a secret. |
| Gateways | Address and port, optionally reached through another gateway (`via_id`) |
| Inventories | Hosts (address, port, variables, credential, gateway) and groups (hosts and child groups by name, variables, priority, credential, gateway) |
| Projects | A local directory for now; git comes later |
| Templates | Project, playbook, inventory, EE image, limit, `delegate_hosts`, extra variables |
| Jobs | Launched from a template, with optional limit and extra variables. Kept with the template's name if the template is deleted. |

Validation matches the worker's job spec rules: host and group names, addresses, and no connection variables such as `ansible_host` or `ansible_password` in variables. Deleting something still referenced answers 409.

## Queue and events

- **Queue:** `<prefix>:jobs` is a Valkey stream that workers read as the consumer group `workers`. A worker acknowledges an entry once the job is done.
- **Events:** workers write each ansible-runner event to `<prefix>:events` while the job runs. A background thread in every API instance reads it as the consumer group `store` and inserts the events into `job_events`. Inserts are idempotent (job and counter are unique), so each event is stored once, also with several instances. Entries another instance read but never acknowledged are taken over after a minute.
- **Live output** reads from PostgreSQL, so it works with any number of API instances. A finished job's stream ends once all the events the worker reported are stored, or after 30 seconds.

## Gateway certificates

The API holds Sindri's SSH user CA (`SINDRI_CA_KEY`) and signs each job's gateway key, using `cryptography` rather than `ssh-keygen`. It signs:

- only while the job is running, and only once per job
- only for destinations in the job's inventory: its hosts, and gateways reached through another gateway
- with the key ID `sindri-job=<id>;open=<destinations>`, principal `sindri` and only the `permit-port-forwarding` extension

The worker asks only for its scope, which is a subset.

## Endpoints

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | Database and Valkey reachability |
| `GET /api/me` | admin | Who the token belongs to |
| `/api/credentials`, `/api/gateways`, `/api/inventories`, `/api/projects`, `/api/templates` | admin | List, create, get, PATCH, delete |
| `/api/inventories/{id}/hosts`, `/api/inventories/{id}/groups` | admin | Same, within an inventory |
| `POST /api/templates/{id}/launch` | admin | Create a pending job and put it on the queue |
| `GET /api/jobs`, `GET /api/jobs/{id}` | admin | Jobs, newest first |
| `GET /api/jobs/{id}/events?after=N` | admin | Stored events after counter N |
| `GET /api/jobs/{id}/events/stream` | admin | Server-sent events: each stored event (`job_event`, id = counter), then `end` with status and rc. Resumes after `Last-Event-ID`. |
| `POST /api/internal/jobs/{id}/start` | worker | Take the job; 409 unless it's pending |
| `GET /api/internal/jobs/{id}/spec` | worker | The job spec v1 with decrypted credentials |
| `POST /api/internal/jobs/{id}/certificate` | worker | Sign the job's gateway key (see below) |
| `POST /api/internal/jobs/{id}/finish` | worker | Status, rc, EE digest, scope, error and the number of events sent |

The OpenAPI docs are at `/api/docs`.
