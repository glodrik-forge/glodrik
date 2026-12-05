# :electric_plug: Glodrik API

The REST API stores Glodrik's data, checks permissions, dispatches jobs through Valkey, and streams job events.
It uses FastAPI, SQLAlchemy, Alembic, and PostgreSQL. The API encrypts stored credentials and signs the
short-lived SSH certificates used by jobs that connect through gateways.

For API requests and response schemas, open `/api/docs` on a running instance. Read on for local setup and
implementation details.

## :computer: Develop locally

Use Python 3.15. From this directory, start the services in the [development guide](../dev/README.md)
and run the API on the host.

```
../dev/dev.py up
set -a; . ~/.local/state/glodrik-dev/env; set +a

python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/alembic upgrade head
.venv/bin/python -m glodrik_api ensure-admin admin   # password from GLODRIK_ADMIN_PASSWORD
.venv/bin/python -m glodrik_api            # http://127.0.0.1:8000/api/docs
```

Run `.venv/bin/pytest` from this directory in a separate terminal with the development environment loaded.
The tests use a throwaway database.

## Where it listens

The backend listens on `127.0.0.1:8000` (`--host`, `--port`); in a container, on an internal container network
without a published port. Everyone else comes through the frontend's nginx, which forwards `/api/` and answers
`/api/internal/` with 404: only the workers call those, using the backend's internal address.

## :package: Run in a container

```sh
podman build -t localhost/glodrik-api:latest -f api/Containerfile .    # from the repository's root
```

It runs as user 65532 with no package manager, and contains the CLI and the collection it serves. A new version first
migrates the database; the first start also needs an admin:

```sh
podman run --rm --env-file api.env --network glodrik localhost/glodrik-api:latest alembic upgrade head
podman run --rm -it --env-file api.env --network glodrik localhost/glodrik-api:latest \
    python3.15 -m glodrik_api ensure-admin admin
podman run -d --name glodrik-api --env-file api.env --network glodrik localhost/glodrik-api:latest
```

It listens on every address of its container network, port 8000; don't publish the port.

## :gear: Settings

System administrators can also set options marked ⚙ in the UI. An environment variable takes precedence and
locks the corresponding field. The other options can only be set in the environment.

| Variable | Meaning |
|---|---|
| `GLODRIK_DATABASE_URL` | `postgresql+psycopg://...` |
| `GLODRIK_VALKEY_URL` | `redis://:<password>@host:port/0` |
| `GLODRIK_WORKER_TOKEN` | Bearer token for the worker's internal endpoints, at least 32 characters |
| `GLODRIK_SECRET_KEY` | 32 bytes, base64: encrypts stored credentials (AES-256-GCM) |
| ⚙ `GLODRIK_URL` | Glodrik's address as users open it (the UI), e.g. `https://glodrik.example.com`: the links in notification mails, and where single sign-on sends users back to (`<GLODRIK_URL>/api/oidc/callback`, needed with `GLODRIK_OIDC_ISSUER`). Without it mails have no links and the API warns at start. |
| ⚙ `GLODRIK_OIDC_ISSUER` | Single sign-on through an OpenID Connect provider (`oidc.py`) when set: the provider's issuer, e.g. `https://keycloak.example.com/realms/glodrik`. https, except on 127.0.0.1 and localhost. |
| ⚙ `GLODRIK_OIDC_CLIENT_ID`, `GLODRIK_OIDC_CLIENT_SECRET` | The confidential client at the provider (client_secret_basic); needed with the issuer |
| ⚙ `GLODRIK_OIDC_NAME` | The login page's button: "Sign in with …", default "Single sign-on" |
| ⚙ `GLODRIK_OIDC_ADMIN_GROUPS` | Comma-separated provider groups whose members are system admins (set at each sign-in; without it, the admin right of SSO users is set in Glodrik) |
| ⚙ `GLODRIK_OIDC_GROUPS_CLAIM` | The claim with the user's groups, default `groups`; a dotted name reads a nested claim (`realm_access.roles`) |
| ⚙ `GLODRIK_OIDC_USERNAME_CLAIM` | The claim that names a new user, default `preferred_username` |
| ⚙ `GLODRIK_OIDC_SCOPES` | Default `openid profile email` |
| ⚙ `GLODRIK_OIDC_LINK_BY_NAME` | `true`: a first sign-in may take over a local user of the same name (never a system admin); its password is removed. Default off: such a sign-in is refused. |
| ⚙ `GLODRIK_OIDC_CA_FILE` | The provider's CA (PEM), besides the system's |
| ⚙ `GLODRIK_TEST_RUN_MAX_MB` | The largest working copy a test run may upload (compressed), default 50; it may unpack to 4 times that, at most 20,000 files |
| `GLODRIK_CLI_DIR` | The CLI's source (`cli/src`), served as `glodrik.pyz` at `/api/cli/glodrik.pyz`; default this repository's |
| `GLODRIK_COLLECTION_DIR` | A checkout of the `glodrik.report` collection's repository ([ansible-collection-glodrik.report](https://github.com/glodrik-forge/ansible-collection-glodrik.report)), served as a tarball at `/api/external/collection` without what its `galaxy.yml` lists in `build_ignore`. The image has the version `api/Containerfile` pins; without it, none is served (404). |
| `GLODRIK_CA_KEY` | SSH user CA that signs gateway certificates. In development, the lab's CA. |
| ⚙ `GLODRIK_CERT_VALIDITY_HOURS` | How long a job's gateway certificate is valid, default 8. Open connections outlive it; only reconnects after that fail. |
| `GLODRIK_MANAGEMENT_EE` | The image of Glodrik's management EE, as on the workers: every organization gets it as a built-in execution environment for jobs. Without it, none does. |
| `GLODRIK_API_NAME` | The API's name in the topology, default the hostname |
| `GLODRIK_VALKEY_PREFIX` | Key prefix for the queue and event stream, default `glodrik`. Tests use their own. |
| ⚙ `GLODRIK_DATE_FORMAT` | How dates and times read, in the UI (it gets it with `/me`) and in texts such as schedule descriptions and notifications: `iso` 2026-11-28 15:00 (default), `eu` 28.11.2026 15:00, `uk` 28/11/2026 15:00, `us` 11/28/2026 3:00 PM (`dates.py`). Date and time fields take them in that form. |
| ⚙ `GLODRIK_EVENT_RETENTION_DAYS` | Days after a job finished until its raw events (the output) are deleted, default 90. Summaries stay. 0 keeps everything. |
| `GLODRIK_MAINTENANCE_INTERVAL` | Seconds between summarizing finished jobs, default 5. 0 turns it off (the API tests do that and run it themselves). |
| ⚙ `GLODRIK_COMMIT_RETENTION_DAYS` | Workers keep the commits of jobs that finished within this many days, besides each branch's latest sync and the project's commit; older ones may go (`retention.py`). Default 90, 0 keeps everything. |
| ⚙ `GLODRIK_MASK_PATTERNS` | Regular expressions (Python), one per line, that workers mask in job output besides their built-in detectors (worker: `mask.py`); with a group, only the group's text. Each must compile and must not match empty text; at most 50. They reach every job spec as `mask_patterns`. |
| ⚙ `GLODRIK_WORKER_OFFLINE_SECONDS` | A worker without a heartbeat for this long is offline: no new jobs, its pending jobs are assigned again; default 60 |
| ⚙ `GLODRIK_NO_WORKER_TIMEOUT_SECONDS` | A pending job no worker could take for this long (no worker online, none with its commit) ends with an error naming why; the clock starts when dispatch first finds no worker for it (`no_worker_since` on the job); default 3600, 0: it waits |
| ⚙ `OTEL_EXPORTER_OTLP_ENDPOINT`, ⚙ `OTEL_EXPORTER_OTLP_HEADERS` and the other standard `OTEL_*` variables | OpenTelemetry over OTLP/HTTP (`telemetry.py`). The endpoint (a collector's base address) and headers (key=value, comma-separated, stored encrypted) are also the settings page's, applied at once and given to workers with their heartbeat answer (`telemetry`); without an endpoint (or one per signal, `OTEL_EXPORTER_OTLP_TRACES_ENDPOINT` and so on) nothing is sent. Traces: a span per request (not health checks or live streams) with a span per database statement, named by its operation, never its values; the worker's calls belong to its job's trace. Metrics: `http.server.*`, the process's CPU and memory, `glodrik.db.connections` (the pool), `glodrik.events.stored`, `glodrik.job.wait` (launch to start, by kind), `glodrik.jobs.finished` (by kind and status). Logs: Glodrik's from INFO, with their trace. `OTEL_SDK_DISABLED=true` leaves OpenTelemetry out, `OTEL_<SIGNAL>_EXPORTER=none` a signal; `OTEL_SERVICE_NAME` (default `glodrik-api`), `OTEL_RESOURCE_ATTRIBUTES`, `OTEL_EXPORTER_OTLP_HEADERS` and `OTEL_METRIC_EXPORT_INTERVAL` (default 60000 ms) as the SDK reads them. Each instance is `service.instance.id`, as in the topology. |
| ⚙ `GLODRIK_METRICS_RETENTION_15S_DAYS`, ⚙ `…_1M_DAYS`, ⚙ `…_1H_DAYS` | Days the metrics store keeps its 15 s values (default 3, 1–30), its minutes (7, 1–90) and its hours (90, 1–3650); expired days are dropped as whole partitions |
| `GLODRIK_METRICS_DATABASE_URL` | The metrics store in a database of its own (a plain instance is enough: no high availability or backups needed); unset, it's the schema `metrics` of Glodrik's database. The store creates its tables itself (`metrics_store.py`). |
| `GLODRIK_METRICS_INTERVAL` | Seconds between the store's points, default 15 (tests use less); also the workers' |

## :card_file_box: Data model

| Resource | Notes |
|---|---|
| Organizations | Completely isolated from each other. Names are unique. Only empty organizations can be deleted; their jobs go with them. The migration creates "Default". |
| Teams | In one organization, names unique there; they own folders, templates and other objects. A team can't move to another organization. Only empty teams can be deleted; their jobs stay with the organization. The migration creates "Default". |
| External runs | Jobs of kind `external` (trigger `external`): `ansible-playbook` runs on other machines, reported by the `glodrik.report` collection's callback plugin (its own repository, `external.py`) with a team's reporting token (`report_tokens`: created by team admins, shown once, stored as SHA-256, `glodrik_rt_…`). A token may only create runs in its team, send their events in batches (ansible-runner's shape, into the same stream as the worker's, so output, host results, summaries and notifications work as for jobs) and finish them; it reaches no other endpoint. `external` holds the controller, user, directory, versions, check/diff mode, tags, inventories and git commit, branch, remote and uncommitted changes. They have no template (`template_name` is the playbook's file name), can't be canceled or launched again, and end as `error` after 10 minutes without a report (`reported_at`, the reaper). Events are cut to size (host names to 253 characters, an event over 1 MB loses its result), at most 500,000 per run. |
| Users | Username (lowercase letters, digits, `.`, `_`, `-`, `@`), name, email, admin or not, disabled or not. Passwords are stored as Argon2id hashes and never returned. See "Users and sessions". |
| Credentials | Kind `ssh` (machine: username plus SSH key, password and become password), `scm` (source control: password or token, or SSH key with an optional passphrase) `proxy` (an HTTP(S) proxy: `url`, optionally a username with a password), `ca` (certificate authorities: `certificates`, PEM, checked and stored normalized, no secrets), `galaxy` (a Galaxy or Automation Hub server: `url`, optionally a token as `password` and an `auth_url` for Automation Hub's SSO), `netbox` (a NetBox server for inventory sources: `url` and a token as `password`), `entra` (a Microsoft Entra app for Teams notifiers: `url` the authority `https://login.microsoftonline.com/<tenant>`, `username` the client ID, `password` the client secret), `registry` (a container registry's login for pulling execution environments: `url` `https://<host>[:port]`, `username`, `password` or token), `vault` (an Ansible Vault password as `password`, its vault ID as `username`, empty for the default; templates', test runs' and inventory sources' `vault_credential_ids` reach the job spec's `vaults`, with the team's and organization's `default_vault_credential_ids` for vault IDs they don't have) or `environment` (for inventory sources: `environment`, up to 50 entries `{name, file, value}`, a variable or a file whose path the variable names; names are shell-like and not Glodrik's or Ansible's own, such as `ANSIBLE_*`, `PATH` or `NETBOX_TOKEN`). `url`, `auth_url`, `certificates` and the entries' names aren't secret and are returned, the entries' values are. In a PATCH, `environment` replaces the entries, and an entry without `value` keeps the stored value of its name. Usernames of machine credentials are name-like; source control and proxy logins may be e-mail addresses or `DOMAIN\user`. Secrets are encrypted with AES-256-GCM (the row's id is bound as associated data). Secrets that don't decrypt (another `GLODRIK_SECRET_KEY`, or saved before the rename to Glodrik) fail a job with the credential's name (409 on the job spec) instead of a 500; a PATCH that sets them again repairs the credential, other PATCHes are refused. The API never returns secret values, only `has_ssh_private_key`, `has_password`, `has_become_password` and `has_ssh_key_passphrase`. In a PATCH, `null` clears a secret. |
| Gateways | Address and port, optionally reached through another gateway (`via_id`) |
| Inventories | Hosts (address, port, variables, credential, gateway) and groups (hosts and child groups by name, variables, priority, credential, gateway) |
| Projects | `git` (URL, optional branch, tag or commit, optional source control credential) or `local` (a directory on the worker, for the lab and tests). A git project keeps its last synced commit and the playbooks found in it. Optionally it syncs before every launch (update on launch, with a cache time) and lets templates name a branch of their own, whose launches always sync that branch first without changing the project. Projects install `collections/requirements.yml` and `roles/requirements.yml` by default (`install_requirements`): the sync reports a content commit (the synced commit plus `.glodrik/collections` and `.glodrik/roles`), kept as `content_revision`, and jobs record and run theirs (`project_content_revision`). Organizations list their Galaxy servers in order (`galaxy_credential_ids`, credentials of kind `galaxy`; organization admins). Further options: track submodules, Git LFS, a proxy (`proxy_credential_id`), extra CAs (`ca_credential_id`) and a sync timeout (`sync_timeout_seconds`, default 300, 0: none). Templates have a job timeout (`timeout_seconds`, default 0: none); jobs record theirs. The API dispatches jobs to workers (`dispatch.py`): right after launches, finished syncs and copy reports, and every 3 s in a thread. A sync goes to an online worker taking syncs, the one that synced the project last if it can; a playbook job of a git project to an online worker that has its commit (it ran the sync, or its copy from that sync's source started after the sync finished); the one with the fewest jobs gets it, on `<prefix>:worker:<name>`. Without one, the job stays pending with `pending_reason`; a pending job whose worker went offline is assigned again. Every 30 s, a thread fails jobs still running a minute past their timeout (their worker is gone), with what a finished sync does for its project and waiting jobs (`lifecycle.py`). Projects and jobs record the submodule commits synced (`submodules`, `project_submodules`). |
| Folders | A tree of template folders. Names are free text without `/`, unique among siblings (also at the top level). Only empty folders can be deleted, and a folder can't move into its own subtree. |
| Execution environments | `environments.py`: owned like credentials (grants with `scope_type` `execution_environment`), a name, description, `image` (as podman pulls it), `pull` (`missing`, `always`, `never`) and an optional `registry_credential_id` (kind `registry`, for the image's registry). Templates (required), inventory sources (none: the management EE) and test runs reference one, with use on it; jobs record its id and image at launch, and the spec carries `ee_image`, `ee_pull`, `ee_registry`. Inspections: pending on create, on a change of image, pull or registry, on `POST /execution-environments/{id}/inspect` and when a job reports another digest; workers take them with their heartbeat (`inspect` in the answer), get `GET /internal/execution-environments/{id}/spec` and report to `PUT …/inspection` (digest, Python, ansible-core, ansible-runner, collections, tools, OS); `missing` lists what jobs need and the image lacks. Workers report their images with the heartbeat: `GET /execution-environments/{id}/workers`; `…/usage` lists templates and sources. |
| Templates | Folder (none: top level), project, playbook, inventory, `execution_environment_id` (its image is `ee_image`), limit, `delegate_hosts`, extra variables. Names are unique per folder. Responses include `folder_path` and `last_job`. |
| Jobs | Launched from a template, with optional limit and extra variables, and the answers to its survey (`survey`): checked by `survey.py`, they win over the template's extra variables; with a survey, extra variables at launch need edit on the template. Secret answers are stored encrypted (`secret_vars`, only their names shown) and reach the worker in the spec's `secret_vars`, which it masks. Records who launched it (`launched_by`, kept if the user is deleted). Kept with the template's name if the template is deleted. Records the template's inventory at launch, so a host's history stays right when the template changes. |
| Schedules | Launch a template, or sync a git project or an inventory source, by a rule in a time zone (`recurrence.py`): once, every N minutes, hours, days, weeks (weekdays) or months (days, the last day, or the nth weekday), at times of the day, until a date; wall-clock times across daylight saving. `POST /schedules/preview` gives a rule's next runs. The scheduler (`schedules.py`, a thread per API process, `GLODRIK_SCHEDULER_INTERVAL`, default 15 s, 0: off) locks due schedules (`SKIP LOCKED`) and starts their jobs (`trigger` `schedule`, `schedule_id`, `schedule_name`): skipped while the last job runs (`overlap` `skip`, the default), skipped if more than an hour late, and with the owner's rights (who created or last changed it), checked at every run; why a run didn't start stays in `last_error`. A template's schedule has a limit, extra variables and survey answers, checked as a launch checks them; password answers are stored encrypted (`secret_vars`). Creating or changing one needs run on the template or use on the project or inventory; seeing one, seeing its target. |
| Notifications | E-mail notifiers (`notifiers`, owned like credentials): a credential of kind `smtp` (`smtps://`, `smtp://` with STARTTLS required, or `smtp+insecure://`; optional login and CA), a sender, recipients and optionally whoever launched the job. Attached (`notification_subscriptions`, edit on the place, use on the notifier) to an organization, team, folder, template, project or inventory for `started`, `succeeded`, `failed` and `not_started` (a scheduled run that didn't start). `notifications.py` queues them in the job's transaction (an outbox, `notifications`); a sender thread per API process (`GLODRIK_NOTIFICATION_INTERVAL`, default 5 s, 0: off) mails them with `smtplib`, once per notifier, retried after 1, 5 and 30 min, waiting up to 90 s for the job's host summary; `GLODRIK_URL` adds links. `mail.py` renders them as plain text and HTML (failed tasks with hosts, file and line and output; host results; changes; details in the notifier's `timezone`; output left out with `include_output` off; the logo attached). Teams notifiers (`kind: teams`) post `teams.py`'s Adaptive Card to a Workflows webhook (`webhook_url`, write-only, stored encrypted; only Power Automate's hosts), optionally with an Entra app credential's token (client credentials, scope `https://service.flow.microsoft.com//.default`). Slack notifiers (`kind: slack`) post `slack.py`'s Block Kit message to a Slack app's incoming webhook (`webhook_url`, write-only, stored encrypted; only `hooks.slack.com` and `hooks.slack-gov.com`). `POST /notifiers/{id}/test` sends one at once; `GET /notifiers/{id}/preview?job_id=` renders one without sending. |
| Job events | ansible-runner events as the worker sent them (masked). When stored, each result's status (`ok`, `changed`, `failed`, `ignored`, `unreachable`, `skipped`), module, task UUID, start, end and duration go into columns. |
| Job summaries | Per host (as in the PLAY RECAP, plus start, end, duration), per task (hosts, results, total and longest duration, file and line) and per module (count, results, total duration). Written once a job is finished and its events are stored; kept after the events are deleted. |

**Owners:** credentials, gateways, inventories and projects belong to a team (`team_id`), or to the whole organization (`organization_id` alone, `team_id` null). Creating one needs `team_id` or `organization_id`. A `PATCH` with `team_id` moves it to another team of the same organization, or with `null` to the organization. Folders and templates always belong to a team: at a team's top level they need `team_id`, otherwise they take their parent folder's team. Moving a folder to another team takes its subfolders and templates along. Names are unique per owner, so every team can have its own "prod". References never cross organizations: a host's credential and gateway, a gateway's `via_id`, and a template's project and inventory must be in the same organization (another team's objects are fine until grants exist). Lists take `?organization=` and `?team=` filters; templates also `?folder=top&team=` for a team's top level. Jobs record the template's organization and team at launch.

Validation matches the worker's job spec rules: host and group names, addresses, and no connection variables such as `ansible_host` or `ansible_password` in variables. Deleting something still referenced answers 409.

## Queue and events

- **Queue:** `<prefix>:jobs` is a Valkey stream that workers read as the consumer group `workers`. A worker acknowledges an entry once the job is done.
- **Events:** workers write each ansible-runner event to `<prefix>:events` while the job runs. A background thread in every API instance reads it as the consumer group `store` and inserts the events into `job_events`. Inserts are idempotent (job and counter are unique), so each event is stored once, also with several instances. Entries another instance read but never acknowledged are taken over after a minute.
- **Live output** reads from PostgreSQL, so it works with any number of API instances. A finished job's stream ends once all the events the worker reported are stored, or after 30 seconds.

## Summaries, retention and statistics

`summaries.py` does the work:

- **Summarizing:** a background thread in every API instance summarizes finished jobs once all events the worker reported are stored, or two minutes after the job finished if some never arrive. Rows are locked with `SKIP LOCKED`, so several instances never summarize the same job. For a running job, the host and task endpoints compute the same summaries from the stored events.
- **Counts follow Ansible's recap:** `ok` includes `changed`, and the recap's numbers win where both exist (the recap is the only source for `rescued`). Delegated results count for the host the task runs for, not the delegate.
- **Retention:** once an hour, the events of summarized jobs older than `GLODRIK_EVENT_RETENTION_DAYS` are deleted and the job gets `output_deleted_at`. Jobs without summaries keep their events. Commits in workers' clones have their own retention (`GLODRIK_COMMIT_RETENTION_DAYS`, `retention.py`).
- **Statistics views:** the schema `stats` has read-only views for an operator's own tools (Glodrik's charts use the API): `organizations`, `teams`, `folders`, `inventories`, `templates`, `jobs`, `job_hosts`, `job_tasks`, `job_modules`, and `task_results` (single results while the events are kept). They contain no output, results, extra variables or secrets. The role `glodrik_stats` (no login) can read them, for every organization, and nothing else; make a login role a member of it to use them. The migration creates the role, which needs `CREATEROLE`. Until migration 0026 they were filtered per organization for Grafana.

## Users and sessions

`auth.py`. Users are internal, with a username and password, or come from an OpenID Connect provider (`oidc.py`, below).

- **Access:** every user can read their account (`GET /api/me`) and change their password (`PUT /api/me/password`, which needs the current one). Everything else follows their grants (see "Permissions"). System admins (`is_admin`) may do everything and manage users under `/api/users`. They can't remove that from, disable or delete themselves, so there's always one left.
- **First admin:** `python -m glodrik_api ensure-admin <username>` creates that user as an admin, or makes an existing one an enabled admin with a new password (and ends their sessions). The password comes from `GLODRIK_ADMIN_PASSWORD` or the terminal. Also the way back in when no admin can sign in. An admin that's already set up with that password stays untouched, so it can run on every start.
- **Passwords:** at least 12 characters, not the username. Argon2id (RFC 9106 low-memory profile); old hashes are upgraded when the user signs in.
- **Signing in:** `POST /api/session` with username and password returns a session token, to send as `Authorization: Bearer`. Usernames are case-insensitive. Wrong password, unknown user and disabled user all get the same 401, and unknown users take as long, so neither the answer nor its timing tells whether a username exists.
- **Throttling:** after 10 failed sign-ins for a username within 15 minutes, signing in as that user answers 429 (with `Retry-After`) until the 15 minutes are over, even with the right password. This also lets anyone lock out a known username for that long.
- **Sessions** are rows in PostgreSQL with the token's SHA-256 hash, so a database copy can't be used to sign in. They end after 12 hours, when signing out (`DELETE /api/session`), and all of a user's sessions end when the user is disabled or deleted or their password is set by an admin. Changing your own password ends your other sessions. Expired rows are deleted hourly.
- **Worker:** the worker's endpoints under `/api/internal` take only `GLODRIK_WORKER_TOKEN`; users' endpoints refuse it.
- **Personal API tokens** (`api_tokens`, `testruns.py`): a user's own tokens (`glodrik_pat_…`, shown once, stored as SHA-256) for the CLI and scripts, accepted wherever a session is, with the user's permissions; they end at their expiry (30, 90, 365 days or never), when revoked, and while the user is disabled. Created and revoked by the user (`/api/me/tokens`), audited (`api_token.created`, `api_token.revoked`).
- **Single sign-on** (`GLODRIK_OIDC_*`): the authorization code flow with PKCE as a confidential client. `GET /api/oidc/login?next=` keeps state, nonce and PKCE verifier in Valkey for 10 minutes and sets a cookie bound to them (`glodrik_oidc`, HttpOnly, path `/api/oidc`); `GET /api/oidc/callback` takes the state once, checks the cookie, exchanges the code, verifies the ID token (RS/PS/ES signatures against the provider's JWKS, refetched for an unknown key; issuer, audience, expiry with 60 s leeway, nonce), adds the userinfo, finds or creates the user and sends the browser to `<GLODRIK_URL>/login/sso?code=…&next=…`. The UI swaps that one-time code (60 s, once) for the session token with `POST /api/oidc/exchange`; tokens never are in a URL. Failures go to `/login?sso_error=…` and are audited as `session.failed` with `via: oidc`.
- **SSO users** are found by issuer and subject (`user_identities`), not by name. A first sign-in creates the user from `GLODRIK_OIDC_USERNAME_CLAIM` (lowercased; usernames may contain `@`), or links a local user of the same name only with `GLODRIK_OIDC_LINK_BY_NAME` and never a system admin (audited `user.linked`). Name and e-mail (unless `email_verified` is false) follow the provider at every sign-in, the admin right too with `GLODRIK_OIDC_ADMIN_GROUPS`. SSO users have no password: setting one answers 422, and disabling them in Glodrik still keeps them out.
- **Directory groups:** a group's `directory_groups` lists provider groups (with or without Keycloak's leading `/`); at every sign-in, members of those are added with `source: oidc` and removed when no longer in them. Members added by hand (`source: local`) stay.

## Permissions

`access.py`.

- **Groups** (`/api/groups`, with `member_count` in the list; members under `/api/groups/{id}/members`, added by username) belong to an organization. Members keep their source (`local` for now).
- **Grants** (`/api/grants`) give a user (`user_id` or `username`) or a group a role on a scope: `organization`, `team`, `folder`, `template`, `credential`, `gateway`, `inventory` or `project`. Roles: `viewer` (view), `use` (view, use), `operator` (view, run), `tester` (view, use, test: test runs with the CLI on a team), `editor` (view, use, run, edit), `admin` (all, and grants). One role per user or group and scope; change it with `PATCH`. `GET /api/grants?scope_type=&scope_id=&inherited=true` lists who has which role there, including the scopes above, marked `inherited`. `POST /api/grants/batch` (`scope_type`, `scope_id`, `grants`: up to 100 of `{user_id|username|group_id, role}`) adds several at once, all or none. `GET /api/grants/candidates?scope_type=&scope_id=&q=` helps admins of a scope pick users: members of its organization (a role or a group there) whose username or name contains `q`, and anyone whose username is exactly `q` (granting by username reaches anyone already); at most 10, with id, username and name. Deleting the user, group or scope deletes its grants.
- **Inheritance:** organization → team → folder → subfolders → templates, and organization → team → the team's objects. Organization-owned objects: view and use for every member. Hosts and inventory groups count as their inventory; jobs as their launch team and their template.
- **Checks:** every route checks the capability it needs: view to read, use to reference (a host's credential and gateway, a gateway's `via_id`, a template's project and inventory; keeping an existing reference needs none), run to launch (nothing on what's behind the template), edit to create (on the owner, folder or team), change, move (also where it goes) and delete, admin for grants. Teams are created by organization admins; groups and members are managed by them too. Organizations and users by system admins.
- **Answers:** 404 for anything the user can't see, so existence doesn't leak; 403 when they can see it but lack the capability. Lists contain only what the user can see. Every object carries `access`, the user's capabilities on it, for the UI.
- **Tests:** `tests/test_access.py` builds an organization with teams, groups and users in every role; `test_users.py` runs every endpoint as a user without grants, which must only get empty lists or errors.

## Gateway certificates

The API holds Glodrik's SSH user CA (`GLODRIK_CA_KEY`) and signs each job's gateway key, using `cryptography` rather than `ssh-keygen`. It signs:

- only while the job is running, and only once per job
- only for destinations in the job's inventory: its hosts, and gateways reached through another gateway
- with the key ID `glodrik-job=<id>;open=<destinations>`, principal `glodrik` and only the `permit-port-forwarding` extension

The worker asks only for its scope, which is a subset.

## :books: Endpoint reference

A missing or unknown token returns HTTP 401. A valid token with insufficient permissions returns HTTP 403.
Routes marked **signed in** require a user session or personal API token. Individual routes also check what
that user can do with the requested resource.

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | Database and Valkey reachability |
| `GET /api/me` | signed in | Who the token belongs to |
| `GET /api/oidc` | none | `{enabled, name}`: whether the login page offers single sign-on |
| `GET /api/oidc/login?next=`, `GET /api/oidc/callback` | none | Single sign-on through the provider (see "Users and sessions"); redirects |
| `GET /api/me/tokens`, `POST`, `DELETE /api/me/tokens/{id}` | user | The user's personal API tokens; creating answers the token once (`name`, `expires_days`: 1–3650 or null for never) |
| `POST /api/test-runs` | user | A test run of a working copy (the CLI's `glodrik run`): `inventory_id`, `team_id` (default: the inventory's), `playbook`, `ee_image`, `limit`, `extra_vars`, `credential_id`, `delegate_hosts`, `strict_scope`, `timeout_seconds`, `upload` {`sha256`, `size`} and where it comes from (`external`). Needs test on the team (Tester or Admin), use on the inventory and the credential. The job (kind `playbook`, trigger `cli`, no template; its settings in `run_settings`) waits for its upload, at most 10 minutes. |
| `PUT /api/test-runs/{id}/upload` | user | The working copy (tar.gz, the body), by whoever created the run: the announced size and SHA-256, plain files, directories and links inside it only; the job is then pending and dispatched. The worker gets it from `GET /api/internal/jobs/{id}/upload`; it's deleted when the job ends. Audited as `job.test_run` with the hash. Test runs send no notifications, aren't in the Overview, can be canceled by their creator or a tester of the team, not launched again. |
| `GET /api/cli/glodrik.pyz` | none | The CLI as one file (a Python zip application) |
| `GET /api/report-tokens?organization=`, `POST`, `DELETE /api/report-tokens/{id}` | signed in | Reporting tokens for external runs: those of the teams the user is an admin of; creating needs admin on the team and answers the token once |
| `POST /api/external/runs`, `POST /api/external/runs/{id}/events`, `POST /api/external/runs/{id}/finish` | reporting token | An external run: start it (201 with `id`, `number` and `url`), send up to 1000 events per batch (an empty batch: still alive; 409 once finished), finish it (`status`, `rc`, `event_count`, `error`). Only the token's own runs (404 otherwise) |
| `GET /api/external/collection` | none | The `glodrik.report` collection as a tarball for `ansible-galaxy collection install` |
| `POST /api/oidc/exchange` | none | `{code}`: the callback's one-time code for `{token, user}`; 401 when unknown or used |
| `/api/folders` | signed in | List (flat, with `path` and `template_count`; clients build the tree from `parent_id`), create, get, PATCH (rename; `parent_id` moves, `null` to the top level), delete (409 unless empty) |
| `GET /api/templates?folder=<id>\|top&recursive=true&q=text` | signed in | Templates in a folder (and its subfolders), or whose name or playbook contains `q`; `?project=`: those using the project |
| `/api/credentials`, `/api/gateways`, `/api/inventories`, `/api/projects`, `/api/templates` | signed in | List, create, get, PATCH, delete |
| `/api/inventories/{id}/hosts`, `/api/inventories/{id}/groups` | signed in | Same, within an inventory. Hosts and groups show the variables in effect from every layer, `manual` and the `sources` that report them; sourced ones only change their credential and gateway (groups: also their direct members) and can't be deleted |
| `GET /api/inventories/{id}/host-results` | signed in | Each host's latest result on the inventory (`failed`, `unreachable`, `changed` or `ok`: its worst in the newest job with results for it the user can see, with that job), by host name; hosts without any aren't listed |
| `GET /api/inventories/{id}/usage` | signed in | The templates using the inventory (name and playbook) the user sees, and `hidden`: how many others; while any does, it can't be deleted |
| `/api/inventories/{id}/sources` | signed in | Inventory sources: list (in order), create, get, PATCH, delete (removes what only that source holds; `exclusive_host_count` says how many hosts; `sync_step` while a sync runs, as for projects). Needs edit on the inventory and use on the project and credentials (`netbox` and `environment`, none setting the same variable twice) |
| `POST /api/inventories/{id}/sources/order` | signed in | `{"ids": [...]}`: the sources' order; later sources' variables win |
| `POST /api/inventories/{id}/sources/{id}/sync` | signed in | Start a sync job (kind `inventory_sync`) of the project's last synced commit; needs use on the inventory, one at a time per source. The worker reports `ansible-inventory --list --export` with `finish`; the API applies it to the source's claims (`inventories.apply`, one sync at a time per inventory) and records `inventory_changes` and warnings on the job. A result that can't be applied fails the sync and changes nothing. Sources with `sync_after_project` sync (trigger `project`) when a sync of their project brings a new commit, or again after their running sync; a launch syncs the sources with `update_on_launch` first (outside `update_cache_seconds`) and waits for them (`inventory_sync_ids` on the job), except a relaunch of the same commit |
| `POST /api/templates/{id}/launch` | signed in | Create a pending job and put it on the queue. A git project's job runs the last synced commit (409 if never synced). With update on launch or a template branch, the job is `waiting` for a sync instead (a new one, or one of the same branch already pending or running, unless a successful one is within the cache time, which only update on launch has), and goes on the queue with that sync's commit when it succeeds; when it fails, the job ends with `error`. |
| `GET /api/projects/sync-activity` | signed in | `?start=&end=&tz=&organization=&team=`: the syncs of the projects the user can see, per day in `tz` by result (successful, failed with error, canceled); for the projects list |
| `POST /api/projects/{id}/sync` | signed in | Start a sync job (kind `project_sync`) of a git project; needs use, one at a time |
| `GET /api/projects/{id}/content` | signed in | `?branch=`: what the latest successful sync of that branch found (without: the project's own branch): playbooks with the first play's name, roles and collections with source (repository or requirements), version and description; 404 before a sync that listed it |
| `GET /api/projects/{id}/playbooks` | signed in | `?branch=`: the playbooks the latest successful sync of that branch found (without: the project's own branch); 404 if it was never synced. For templates with a branch of their own. |
| `POST /api/projects/{id}/webhook`, `DELETE` | signed in | Sync on push on (a new secret, shown in this answer only, with the URL path) or off; needs edit on the project |
| `POST /api/webhooks/projects/{id}` | none | Push events from GitHub, GitLab, Gitea or Forgejo, checked with the project's secret (`webhooks.py`); a push to the project's branch syncs it, or once more after a running sync. Answers 202 with what it did. |
| `POST /api/jobs/{id}/cancel` | signed in | Cancels a waiting or pending job at once (a sync with the jobs waiting for it); for a running job, records the request and tells its worker (`<prefix>:cancel:<job>`), which stops it and reports `canceled`. The reaper cancels it if the worker doesn't confirm within 60 s. Needs run on the template, use on a sync's project; 409 for finished jobs. |
| `POST /api/jobs/{id}/relaunch` | signed in | `{"revision": "same"\|"latest"}`: the job's template again with its limit and extra variables, and its own commit (never syncs) or what a launch runs now (latest). A sync job syncs the same branch again. |
| `GET /api/jobs`, `GET /api/jobs/{id}` | signed in | Jobs (with `number`, shown as #1847, and `trigger`: manual, relaunch, webhook, launch or project), newest first; `?organization=`, `?team=`, `?project=` (the project's syncs and the jobs that ran it) |
| `GET /api/job-runs` | signed in | The job runs list: `?project=`, `?in_inventory=` (the jobs on an inventory and its sources' syncs), `?organization=`, `?start=`, `?end=` (created), `?status=` (successful, failed with error, canceled, running, queued: pending and waiting; repeatable), `?template=` (ids or `sync`), `?inventory=`, `?trigger=` (manual, relaunch, webhook, launch, project), `?q=` (template, playbook, launched by, `#number`), `?id=`, `?sort=` (newest, oldest, longest, shortest), `?limit=` (≤ 100), `?offset=`. Answers `total`, the page's `items` (jobs with `inventory_name` and `hosts`: hosts by worst result, in scope and processed so far; playbook jobs only), `statuses` (matches per status, ignoring the status filter) and the period's `templates` and `inventories` to filter by. |
| `GET /api/overview` | signed in | The Overview page: `?organization=&start=&end=&tz=`; the period's playbook jobs (completed, by result, median and 95th percentile duration) and the period as long before, per day, the active jobs (newest few, with hosts reached), what needs attention (templates whose latest job failed, projects and sources whose latest sync failed, schedules whose last run didn't start), the latest finished jobs, projects' and sources' sync states. Only what the user sees. |
| `GET /api/job-runs/export` | signed in | The same filters as CSV, at most 10,000 runs |
| `GET /api/inventories/{id}/stats` | view | An inventory's Statistics tab: the playbook jobs on it (`syncs=true`: its sources' syncs too) between `start` and `end`, filtered by `template` and `ee` (repeatable), as a project's statistics, with `templates` (the 8 most run, with failures), `failing_hosts` (the 8 hosts with most jobs where they failed or were unreachable) and its sources' sync health in `syncs` |
| `GET /api/jobs/{id}/events?after=N` | signed in | Stored events after counter N. Filters: `host`, `status` (repeatable), `task` (part of the name), `task_uuid` (one task, as compare names it). Filtered output keeps the headers of matching tasks, the play headers and the recap. |
| `GET /api/jobs/{id}/events/stream` | signed in | Server-sent events: each stored event (`job_event`, id = counter), then `end` with status and rc. Resumes after `Last-Event-ID`. Same filters. |
| `GET /api/jobs/{id}/hosts`, `GET /api/jobs/{id}/tasks` | signed in | Results per host and per task; live while the job runs |
| `GET /api/jobs/compare?a=&b=` | signed in | Two runs compared (`compare.py`, both visible): `differences` (how they were launched differently: template, playbook, inventory, limit, branch, commits, execution environment and digest, strict scope, timeout, secret answers' names, launched by, trigger, worker, and each extra variable), `hosts` (each host's recap in both, null where it didn't run), `tasks` (matched by play, name and occurrence, each run's task uuid or null) and `cells` (`[task, host, A's result, A's seconds, B's result, B's seconds]`). |
| `GET /api/jobs/{id}/previous` | signed in | The finished run of the same template before this one (`{id, number}`), or null |
| `GET /api/metrics/series?component=` | system admin | The metrics store's series: component (`frontend`, `api`, `worker`, `postgresql`, `valkey`), instance, name, labels, unit, last seen |
| `GET /api/metrics?component=&instance=&name=&period=` | system admin | Figures' series (`name` repeatable, up to 30) over `1h`, `24h` (15 s values), `7d` (minutes) or `90d` (hours): `{name, labels, unit, resolution, points: [[time, average, minimum, maximum]]}` |
| `POST /api/frontends/report` | a frontend's nginx (`X-Glodrik-Frontend`) | A frontend container's figures from its reporter: CPU, memory, nginx's connections and requests (`frontends.py`); only its known figures are taken |
| `POST /api/browser` | signed in | What the UI saw since its last report: `page_loads` and `calls` (seconds), `failed`; recorded as the API's `glodrik.browser.*` figures |
| `GET /api/inventories`, `GET /api/inventories/{id}` | signed in | With `vars` (its direct variables for `all`, set with PATCH; on a GET of one `vars_in_effect`, merged with the sources', and `source_vars`, each source's `group_vars/all` that sets any, in order: `id`, `name`, `position`, `vars`), `host_count`, `group_count`, `manual_host_count` (direct) and `sources` (in order: name, sync status and error, latest sync job, `synced_at`, `sync_started_at`) |
| `GET /api/variables/reserved` | signed in | The variables Glodrik sets itself (connections), refused in hosts', groups', inventories' and templates' variables |
| `GET /api/inventories/sync-activity` | signed in | As `/api/projects/sync-activity`, for the syncs of the sources of the inventories the user can see; for the inventories list |
| `GET /api/inventories/{id}/hosts/{id}/jobs` | signed in | The host's jobs, newest first, with its results in each; `start`, `end`: only those created in that period, `limit`: at most 1000 (100 by default) |
| `GET /api/inventories/{id}/groups/{id}/jobs` | signed in | The jobs of the group's hosts (also through child groups), newest first: per job its hosts by their worst result and the slowest's duration; `start`, `end`, `limit` as for a host |
| `GET /api/inventories/{id}/groups/{id}/history` | signed in | The group's changes, newest first |
| `POST /api/templates/{id}/variable-previews` | run on the template | `{"host"}`: has a worker work out what the playbook gives the host's plays, with Ansible in the template's EE |
| `GET /api/templates/{id}/variable-previews/{id}` | run on the template | The preview: pending, running, done (each play's variables with their layer, file and what they replaced; the connection as references) or failed |
| `GET /api/topology` | system admin | Every component and its state: API instances (heartbeats in Valkey, with their threads), PostgreSQL, Valkey (with queue lengths), workers with their copies |
| `GET /api/workers`, `PATCH /api/workers/{id}`, `POST /api/workers/{id}/resync`, `DELETE /api/workers/{id}` | system admin | Workers with their copies; `enabled` (disabled: no new jobs), self-healing (`self_heal`, `self_heal_minutes`); a resync makes a copying worker copy everything again; forgetting a worker that's gone |
| `POST /api/internal/workers/{name}/heartbeat` | worker | Registers the worker or updates it (role, source, version, running jobs); answers its state, a requested resync (once) and its self-healing setting |
| `GET /api/internal/workers/{name}/projects` | worker | The git projects to copy, with the source of their latest successful sync |
| `GET /api/internal/workers/{name}/retention` | worker | Per git project (or `?project=`), the commits workers keep and whether a sync is under way (`retention.py`); clones of projects not listed go |
| `PUT /api/internal/workers/{name}/copies/{project_id}` | worker | A copy's state (`copying`, `ok` with the time it started, `failed` with the error). Failed takes the worker down; a down worker whose copies are all ok is online again |
| `POST /api/internal/jobs/{id}/start` | worker | Take the job; 409 unless it's pending, assigned to this worker, and the worker is online |
| `GET /api/internal/jobs/{id}/spec` | worker | The job spec v1 with decrypted credentials |
| `POST /api/internal/jobs/{id}/certificate` | worker | Sign the job's gateway key (see below) |
| `PUT /api/internal/jobs/{id}/scope` | worker | `{"hosts": [...]}`: a running job's hosts in scope, before its playbook starts, for "hosts processed" in the job runs list; 409 unless running |
| `POST /api/internal/jobs/{id}/finish` | worker | Status, rc, EE digest, scope, error and the number of events sent; a sync also its commit, playbooks, submodules and source (where other workers copy the clone from). It releases or fails the jobs waiting for it, and a successful sync is announced on `<prefix>:synced` |

The OpenAPI docs are at `/api/docs`.
