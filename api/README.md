# sindri-api

Sindri's REST API: FastAPI, SQLAlchemy 2, Alembic and PostgreSQL, with Valkey for the job queue and live events. Only the API touches the database and holds the credential encryption key. See the architecture (docs: design/architecture.md).

**Status:** roadmap step 5, item "insights and dashboards" done: job summaries, statistics views, output filters, host history, retention, and the session cookie for Grafana. Data model and CRUD API; launching puts a job on the Valkey queue, workers take it, their events (masked by the worker) are stored and streamed live, and the API signs each job's gateway certificate.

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
| `SINDRI_EVENT_RETENTION_DAYS` | Days after a job finished until its raw events (the output) are deleted, default 90. Summaries stay. 0 keeps everything. |
| `SINDRI_MAINTENANCE_INTERVAL` | Seconds between summarizing finished jobs, default 5. 0 turns it off (the API tests do that and run it themselves). |

## Data model

| Resource | Notes |
|---|---|
| Credentials | Username plus SSH key, password and become password, encrypted with AES-256-GCM (the row's id is bound as associated data). The API never returns secret values, only `has_ssh_private_key`, `has_password` and `has_become_password`. In a PATCH, `null` clears a secret. |
| Gateways | Address and port, optionally reached through another gateway (`via_id`) |
| Inventories | Hosts (address, port, variables, credential, gateway) and groups (hosts and child groups by name, variables, priority, credential, gateway) |
| Projects | A local directory for now; git comes later |
| Folders | A tree of template folders. Names are free text without `/`, unique among siblings (also at the top level). Only empty folders can be deleted, and a folder can't move into its own subtree. |
| Templates | Folder (none: top level), project, playbook, inventory, EE image, limit, `delegate_hosts`, extra variables. Names are unique per folder. Responses include `folder_path` and `last_job`. |
| Jobs | Launched from a template, with optional limit and extra variables. Kept with the template's name if the template is deleted. Records the template's inventory at launch, so a host's history stays right when the template changes. |
| Job events | ansible-runner events as the worker sent them (masked). When stored, each result's status (`ok`, `changed`, `failed`, `ignored`, `unreachable`, `skipped`), module, task UUID, start, end and duration go into columns. |
| Job summaries | Per host (as in the PLAY RECAP, plus start, end, duration), per task (hosts, results, total and longest duration, file and line) and per module (count, results, total duration). Written once a job is finished and its events are stored; kept after the events are deleted. |

Validation matches the worker's job spec rules: host and group names, addresses, and no connection variables such as `ansible_host` or `ansible_password` in variables. Deleting something still referenced answers 409.

## Queue and events

- **Queue:** `<prefix>:jobs` is a Valkey stream that workers read as the consumer group `workers`. A worker acknowledges an entry once the job is done.
- **Events:** workers write each ansible-runner event to `<prefix>:events` while the job runs. A background thread in every API instance reads it as the consumer group `store` and inserts the events into `job_events`. Inserts are idempotent (job and counter are unique), so each event is stored once, also with several instances. Entries another instance read but never acknowledged are taken over after a minute.
- **Live output** reads from PostgreSQL, so it works with any number of API instances. A finished job's stream ends once all the events the worker reported are stored, or after 30 seconds.

## Summaries, retention and statistics

`summaries.py` does the work:

- **Summarizing:** a background thread in every API instance summarizes finished jobs once all events the worker reported are stored, or two minutes after the job finished if some never arrive. Rows are locked with `SKIP LOCKED`, so several instances never summarize the same job. For a running job, the host and task endpoints compute the same summaries from the stored events.
- **Counts follow Ansible's recap:** `ok` includes `changed`, and the recap's numbers win where both exist (the recap is the only source for `rescued`). Delegated results count for the host the task runs for, not the delegate.
- **Retention:** once an hour, the events of summarized jobs older than `SINDRI_EVENT_RETENTION_DAYS` are deleted and the job gets `output_deleted_at`. Jobs without summaries keep their events.
- **Statistics views:** the schema `stats` has read-only views for Grafana: `folders`, `inventories`, `templates`, `jobs`, `job_hosts`, `job_tasks`, `job_modules`, and `task_results` (single results while the events are kept). They contain no output, results, extra variables or secrets. The role `sindri_stats` (no login) can read them and nothing else; a login role for Grafana is made a member of it. The migration creates the role, which needs `CREATEROLE`.

## Session cookie

`sessions.py`. Grafana panels in Sindri's pages can't send the bearer token, so signing in also sets a cookie, and nginx checks it before forwarding to Grafana. The cookie is `<expiry>.<user>.<HMAC>`, signed with a key derived from `SINDRI_SECRET_KEY`, and only accepted by `/api/session/check`: the API's own endpoints still need the bearer token, so the cookie can't be used against the API from other sites. It's stateless, so signing out deletes it in the browser, but a copied cookie stays valid until it expires or the secret key changes. Real users will need server-side sessions. The admin token's Grafana user is `sindri-admin` (Viewer), not Grafana's own `admin`.

## Gateway certificates

The API holds Sindri's SSH user CA (`SINDRI_CA_KEY`) and signs each job's gateway key, using `cryptography` rather than `ssh-keygen`. It signs:

- only while the job is running, and only once per job
- only for destinations in the job's inventory: its hosts, and gateways reached through another gateway
- with the key ID `sindri-job=<id>;open=<destinations>`, principal `sindri` and only the `permit-port-forwarding` extension

The worker asks only for its scope, which is a subset.

## Endpoints

A missing or unknown token answers 401; a known token on the wrong endpoints (the worker token on admin endpoints, or the other way round) answers 403.

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | Database and Valkey reachability |
| `GET /api/me` | admin | Who the token belongs to |
| `POST /api/session` | admin | Sets the session cookie (`sindri_session`, HttpOnly, SameSite=Strict, Secure behind HTTPS, 12 hours) that opens Grafana |
| `DELETE /api/session` | none | Deletes the cookie |
| `GET /api/session/check` | cookie | For nginx's `auth_request`: 204 with `X-Sindri-User`, or 401 |
| `/api/folders` | admin | List (flat, with `path` and `template_count`; clients build the tree from `parent_id`), create, get, PATCH (rename; `parent_id` moves, `null` to the top level), delete (409 unless empty) |
| `GET /api/templates?folder=<id>\|top&recursive=true&q=text` | admin | Templates in a folder (and its subfolders), or whose name or playbook contains `q` |
| `/api/credentials`, `/api/gateways`, `/api/inventories`, `/api/projects`, `/api/templates` | admin | List, create, get, PATCH, delete |
| `/api/inventories/{id}/hosts`, `/api/inventories/{id}/groups` | admin | Same, within an inventory |
| `POST /api/templates/{id}/launch` | admin | Create a pending job and put it on the queue |
| `GET /api/jobs`, `GET /api/jobs/{id}` | admin | Jobs, newest first |
| `GET /api/jobs/{id}/events?after=N` | admin | Stored events after counter N. Filters: `host`, `status` (repeatable), `task` (part of the name). Filtered output keeps the headers of matching tasks, the play headers and the recap. |
| `GET /api/jobs/{id}/events/stream` | admin | Server-sent events: each stored event (`job_event`, id = counter), then `end` with status and rc. Resumes after `Last-Event-ID`. Same filters. |
| `GET /api/jobs/{id}/hosts`, `GET /api/jobs/{id}/tasks` | admin | Results per host and per task; live while the job runs |
| `GET /api/inventories/{id}/hosts/{id}/jobs` | admin | The host's jobs, newest first, with its results in each |
| `POST /api/internal/jobs/{id}/start` | worker | Take the job; 409 unless it's pending |
| `GET /api/internal/jobs/{id}/spec` | worker | The job spec v1 with decrypted credentials |
| `POST /api/internal/jobs/{id}/certificate` | worker | Sign the job's gateway key (see below) |
| `POST /api/internal/jobs/{id}/finish` | worker | Status, rc, EE digest, scope, error and the number of events sent |

The OpenAPI docs are at `/api/docs`.
