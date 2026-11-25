# glodrik-api

Glodrik's REST API: FastAPI, SQLAlchemy 2, Alembic and PostgreSQL, with Valkey for the job queue and live events. Only the API touches the database and holds the credential encryption key. See the architecture (docs: design/architecture.md).

**Status:** roadmap step 5: item "insights and dashboards" done; permissions built up to step 3 (organizations, teams, ownership, groups and grants, their UI). Internal users with sessions; job summaries, statistics views, output filters, host history and retention. Data model and CRUD API; launching puts a job on the Valkey queue, workers take it, their events (masked by the worker) are stored and streamed live, and the API signs each job's gateway certificate.

## Development

The API runs as a process on the host. PostgreSQL and Valkey run as rootless containers from `glodrik-deploy`:

```
../deploy/dev/dev.py up
set -a; . ~/.local/state/glodrik-dev/env; set +a

python3 -m venv .venv && .venv/bin/pip install -e '.[test]'
.venv/bin/alembic upgrade head
.venv/bin/python -m glodrik_api ensure-admin admin   # password from GLODRIK_ADMIN_PASSWORD
.venv/bin/python -m glodrik_api            # http://127.0.0.1:8000/api/docs
.venv/bin/pytest                         # uses its own throwaway database
```

## Settings

| Variable | Meaning |
|---|---|
| `GLODRIK_DATABASE_URL` | `postgresql+psycopg://...` |
| `GLODRIK_VALKEY_URL` | `redis://:<password>@host:port/0` |
| `GLODRIK_WORKER_TOKEN` | Bearer token for the worker's internal endpoints, at least 32 characters |
| `GLODRIK_SECRET_KEY` | 32 bytes, base64: encrypts stored credentials (AES-256-GCM) |
| `GLODRIK_URL` | Glodrik's address as users open it (the UI), e.g. `https://glodrik.example.com`: the links in notification mails. Without it mails have no links and the API warns at start. |
| `GLODRIK_CA_KEY` | SSH user CA that signs gateway certificates. In development, the lab's CA. |
| `GLODRIK_CERT_VALIDITY_HOURS` | How long a job's gateway certificate is valid, default 8. Open connections outlive it; only reconnects after that fail. |
| `GLODRIK_VALKEY_PREFIX` | Key prefix for the queue and event stream, default `glodrik`. Tests use their own. |
| `GLODRIK_EVENT_RETENTION_DAYS` | Days after a job finished until its raw events (the output) are deleted, default 90. Summaries stay. 0 keeps everything. |
| `GLODRIK_MAINTENANCE_INTERVAL` | Seconds between summarizing finished jobs, default 5. 0 turns it off (the API tests do that and run it themselves). |
| `GLODRIK_COMMIT_RETENTION_DAYS` | Workers keep the commits of jobs that finished within this many days, besides each branch's latest sync and the project's commit; older ones may go (`retention.py`). Default 90, 0 keeps everything. |
| `GLODRIK_WORKER_OFFLINE_SECONDS` | A worker without a heartbeat for this long is offline: no new jobs, its pending jobs are assigned again; default 60 |
| `GLODRIK_NO_WORKER_TIMEOUT_SECONDS` | A pending job no worker could take for this long (no worker online, none with its commit) ends with an error naming why; the clock starts when dispatch first finds no worker for it (`no_worker_since` on the job); default 3600, 0: it waits |

## Data model

| Resource | Notes |
|---|---|
| Organizations | Completely isolated from each other. Names are unique. Only empty organizations can be deleted; their jobs go with them. The migration creates "Default". |
| Teams | In one organization, names unique there; they own folders, templates and other objects. A team can't move to another organization. Only empty teams can be deleted; their jobs stay with the organization. The migration creates "Default". |
| Users | Username (lowercase letters, digits, `.`, `_`, `-`), name, email, admin or not, disabled or not. Passwords are stored as Argon2id hashes and never returned. See "Users and sessions". |
| Credentials | Kind `ssh` (machine: username plus SSH key, password and become password), `scm` (source control: password or token, or SSH key with an optional passphrase) `proxy` (an HTTP(S) proxy: `url`, optionally a username with a password), `ca` (certificate authorities: `certificates`, PEM, checked and stored normalized, no secrets), `galaxy` (a Galaxy or Automation Hub server: `url`, optionally a token as `password` and an `auth_url` for Automation Hub's SSO), `netbox` (a NetBox server for inventory sources: `url` and a token as `password`), `entra` (a Microsoft Entra app for Teams notifiers: `url` the authority `https://login.microsoftonline.com/<tenant>`, `username` the client ID, `password` the client secret) or `environment` (for inventory sources: `environment`, up to 50 entries `{name, file, value}`, a variable or a file whose path the variable names; names are shell-like and not Glodrik's or Ansible's own, such as `ANSIBLE_*`, `PATH` or `NETBOX_TOKEN`). `url`, `auth_url`, `certificates` and the entries' names aren't secret and are returned, the entries' values are. In a PATCH, `environment` replaces the entries, and an entry without `value` keeps the stored value of its name. Usernames of machine credentials are name-like; source control and proxy logins may be e-mail addresses or `DOMAIN\user`. Secrets are encrypted with AES-256-GCM (the row's id is bound as associated data). Secrets that don't decrypt (another `GLODRIK_SECRET_KEY`, or saved before the rename to Glodrik) fail a job with the credential's name (409 on the job spec) instead of a 500; a PATCH that sets them again repairs the credential, other PATCHes are refused. The API never returns secret values, only `has_ssh_private_key`, `has_password`, `has_become_password` and `has_ssh_key_passphrase`. In a PATCH, `null` clears a secret. |
| Gateways | Address and port, optionally reached through another gateway (`via_id`) |
| Inventories | Hosts (address, port, variables, credential, gateway) and groups (hosts and child groups by name, variables, priority, credential, gateway) |
| Projects | `git` (URL, optional branch, tag or commit, optional source control credential) or `local` (a directory on the worker, for the lab and tests). A git project keeps its last synced commit and the playbooks found in it. Optionally it syncs before every launch (update on launch, with a cache time) and lets templates name a branch of their own, whose launches always sync that branch first without changing the project. Projects install `collections/requirements.yml` and `roles/requirements.yml` by default (`install_requirements`): the sync reports a content commit (the synced commit plus `.glodrik/collections` and `.glodrik/roles`), kept as `content_revision`, and jobs record and run theirs (`project_content_revision`). Organizations list their Galaxy servers in order (`galaxy_credential_ids`, credentials of kind `galaxy`; organization admins). Further options: track submodules, Git LFS, a proxy (`proxy_credential_id`), extra CAs (`ca_credential_id`) and a sync timeout (`sync_timeout_seconds`, default 300, 0: none). Templates have a job timeout (`timeout_seconds`, default 0: none); jobs record theirs. The API dispatches jobs to workers (`dispatch.py`, docs: design/workers.md): right after launches, finished syncs and copy reports, and every 3 s in a thread. A sync goes to an online worker taking syncs, the one that synced the project last if it can; a playbook job of a git project to an online worker that has its commit (it ran the sync, or its copy from that sync's source started after the sync finished); the one with the fewest jobs gets it, on `<prefix>:worker:<name>`. Without one, the job stays pending with `pending_reason`; a pending job whose worker went offline is assigned again. Every 30 s, a thread fails jobs still running a minute past their timeout (their worker is gone), with what a finished sync does for its project and waiting jobs (`lifecycle.py`). Projects and jobs record the submodule commits synced (`submodules`, `project_submodules`). See docs: design/projects.md. |
| Folders | A tree of template folders. Names are free text without `/`, unique among siblings (also at the top level). Only empty folders can be deleted, and a folder can't move into its own subtree. |
| Templates | Folder (none: top level), project, playbook, inventory, EE image, limit, `delegate_hosts`, extra variables. Names are unique per folder. Responses include `folder_path` and `last_job`. |
| Jobs | Launched from a template, with optional limit and extra variables, and the answers to its survey (`survey`; see docs: design/surveys.md): checked by `survey.py`, they win over the template's extra variables; with a survey, extra variables at launch need edit on the template. Secret answers are stored encrypted (`secret_vars`, only their names shown) and reach the worker in the spec's `secret_vars`, which it masks. Records who launched it (`launched_by`, kept if the user is deleted). Kept with the template's name if the template is deleted. Records the template's inventory at launch, so a host's history stays right when the template changes. |
| Schedules | Launch a template, or sync a git project or an inventory source, by a rule in a time zone (`recurrence.py`): once, every N minutes (at least 5), hours, days, weeks (weekdays) or months (days, the last day, or the nth weekday), at times of the day, until a date; wall-clock times across daylight saving. `POST /schedules/preview` gives a rule's next runs. The scheduler (`schedules.py`, a thread per API process, `GLODRIK_SCHEDULER_INTERVAL`, default 15 s, 0: off) locks due schedules (`SKIP LOCKED`) and starts their jobs (`trigger` `schedule`, `schedule_id`, `schedule_name`): skipped while the last job runs (`overlap` `skip`, the default), skipped if more than an hour late, and with the owner's rights (who created or last changed it), checked at every run; why a run didn't start stays in `last_error`. A template's schedule has a limit, extra variables and survey answers, checked as a launch checks them; password answers are stored encrypted (`secret_vars`). Creating or changing one needs run on the template or use on the project or inventory; seeing one, seeing its target. See docs: design/schedules.md. |
| Notifications | E-mail notifiers (`notifiers`, owned like credentials): a credential of kind `smtp` (`smtps://`, `smtp://` with STARTTLS required, or `smtp+insecure://`; optional login and CA), a sender, recipients and optionally whoever launched the job. Attached (`notification_subscriptions`, edit on the place, use on the notifier) to an organization, team, folder, template, project or inventory for `started`, `succeeded`, `failed` and `not_started` (a scheduled run that didn't start). `notifications.py` queues them in the job's transaction (an outbox, `notifications`); a sender thread per API process (`GLODRIK_NOTIFICATION_INTERVAL`, default 5 s, 0: off) mails them with `smtplib`, once per notifier, retried after 1, 5 and 30 min, waiting up to 90 s for the job's host summary; `GLODRIK_URL` adds links. `mail.py` renders them as plain text and HTML (failed tasks with hosts, file and line and output; host results; changes; details in the notifier's `timezone`; output left out with `include_output` off; the logo attached). Teams notifiers (`kind: teams`) post `teams.py`'s Adaptive Card to a Workflows webhook (`webhook_url`, write-only, stored encrypted; only Power Automate's hosts), optionally with an Entra app credential's token (client credentials, scope `https://service.flow.microsoft.com//.default`). Slack notifiers (`kind: slack`) post `slack.py`'s Block Kit message to a Slack app's incoming webhook (`webhook_url`, write-only, stored encrypted; only `hooks.slack.com` and `hooks.slack-gov.com`). `POST /notifiers/{id}/test` sends one at once; `GET /notifiers/{id}/preview?job_id=` renders one without sending. See docs: design/notifications.md. |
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
- **Retention:** once an hour, the events of summarized jobs older than `GLODRIK_EVENT_RETENTION_DAYS` are deleted and the job gets `output_deleted_at`. Jobs without summaries keep their events. Commits in workers' clones have their own retention (`GLODRIK_COMMIT_RETENTION_DAYS`, `retention.py`; docs: design/projects.md, "Cleanup and retention").
- **Statistics views:** the schema `stats` has read-only views for an operator's own tools (Glodrik's charts use the API): `organizations`, `teams`, `folders`, `inventories`, `templates`, `jobs`, `job_hosts`, `job_tasks`, `job_modules`, and `task_results` (single results while the events are kept). They contain no output, results, extra variables or secrets. The role `glodrik_stats` (no login) can read them, for every organization, and nothing else; make a login role a member of it to use them. The migration creates the role, which needs `CREATEROLE`. Until migration 0026 they were filtered per organization for Grafana.

## Users and sessions

`auth.py`. Users are internal, with a username and password; there's no SSO yet.

- **Access:** every user can read their account (`GET /api/me`) and change their password (`PUT /api/me/password`, which needs the current one). Everything else follows their grants (see "Permissions"). System admins (`is_admin`) may do everything and manage users under `/api/users`. They can't remove that from, disable or delete themselves, so there's always one left.
- **First admin:** `python -m glodrik_api ensure-admin <username>` creates that user as an admin, or makes an existing one an enabled admin with a new password (and ends their sessions). The password comes from `GLODRIK_ADMIN_PASSWORD` or the terminal. Also the way back in when no admin can sign in. An admin that's already set up with that password stays untouched, so it can run on every start.
- **Passwords:** at least 12 characters, not the username. Argon2id (RFC 9106 low-memory profile); old hashes are upgraded when the user signs in.
- **Signing in:** `POST /api/session` with username and password returns a session token, to send as `Authorization: Bearer`. Usernames are case-insensitive. Wrong password, unknown user and disabled user all get the same 401, and unknown users take as long, so neither the answer nor its timing tells whether a username exists.
- **Throttling:** after 10 failed sign-ins for a username within 15 minutes, signing in as that user answers 429 (with `Retry-After`) until the 15 minutes are over, even with the right password. This also lets anyone lock out a known username for that long.
- **Sessions** are rows in PostgreSQL with the token's SHA-256 hash, so a database copy can't be used to sign in. They end after 12 hours, when signing out (`DELETE /api/session`), and all of a user's sessions end when the user is disabled or deleted or their password is set by an admin. Changing your own password ends your other sessions. Expired rows are deleted hourly.
- **Worker:** the worker's endpoints under `/api/internal` take only `GLODRIK_WORKER_TOKEN`; users' endpoints refuse it.

## Permissions

`access.py`; the model is in the docs (design/folders-and-permissions.md).

- **Groups** (`/api/groups`, with `member_count` in the list; members under `/api/groups/{id}/members`, added by username) belong to an organization. Members keep their source (`local` for now).
- **Grants** (`/api/grants`) give a user (`user_id` or `username`) or a group a role on a scope: `organization`, `team`, `folder`, `template`, `credential`, `gateway`, `inventory` or `project`. Roles: `viewer` (view), `use` (view, use), `operator` (view, run), `editor` (view, use, run, edit), `admin` (all, and grants). One role per user or group and scope; change it with `PATCH`. `GET /api/grants?scope_type=&scope_id=&inherited=true` lists who has which role there, including the scopes above, marked `inherited`. `POST /api/grants/batch` (`scope_type`, `scope_id`, `grants`: up to 100 of `{user_id|username|group_id, role}`) adds several at once, all or none. `GET /api/grants/candidates?scope_type=&scope_id=&q=` helps admins of a scope pick users: members of its organization (a role or a group there) whose username or name contains `q`, and anyone whose username is exactly `q` (granting by username reaches anyone already); at most 10, with id, username and name. Deleting the user, group or scope deletes its grants.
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

## Endpoints

A missing or unknown token answers 401; a known token on the wrong endpoints (the worker token on admin endpoints, or the other way round) answers 403.

| Endpoint | Auth | Purpose |
|---|---|---|
| `GET /api/health` | none | Database and Valkey reachability |
| `GET /api/me` | admin | Who the token belongs to |
| `/api/folders` | admin | List (flat, with `path` and `template_count`; clients build the tree from `parent_id`), create, get, PATCH (rename; `parent_id` moves, `null` to the top level), delete (409 unless empty) |
| `GET /api/templates?folder=<id>\|top&recursive=true&q=text` | admin | Templates in a folder (and its subfolders), or whose name or playbook contains `q`; `?project=`: those using the project |
| `/api/credentials`, `/api/gateways`, `/api/inventories`, `/api/projects`, `/api/templates` | admin | List, create, get, PATCH, delete |
| `/api/inventories/{id}/hosts`, `/api/inventories/{id}/groups` | admin | Same, within an inventory. Hosts and groups show the variables in effect from every layer, `manual` and the `sources` that report them; sourced ones only change their credential and gateway (groups: also their hand-made members) and can't be deleted (docs: design/inventory-sources.md) |
| `/api/inventories/{id}/sources` | admin | Inventory sources: list (in order), create, get, PATCH, delete (removes what only that source holds; `exclusive_host_count` says how many hosts; `sync_step` while a sync runs, as for projects). Needs edit on the inventory and use on the project and credentials (`netbox` and `environment`, none setting the same variable twice) |
| `POST /api/inventories/{id}/sources/order` | admin | `{"ids": [...]}`: the sources' order; later sources' variables win |
| `POST /api/inventories/{id}/sources/{id}/sync` | admin | Start a sync job (kind `inventory_sync`) of the project's last synced commit; needs use on the inventory, one at a time per source. The worker reports `ansible-inventory --list --export` with `finish`; the API applies it to the source's claims (`inventories.apply`, one sync at a time per inventory) and records `inventory_changes` and warnings on the job. A result that can't be applied fails the sync and changes nothing. Sources with `sync_after_project` sync (trigger `project`) when a sync of their project brings a new commit, or again after their running sync; a launch syncs the sources with `update_on_launch` first (outside `update_cache_seconds`) and waits for them (`inventory_sync_ids` on the job), except a relaunch of the same commit |
| `POST /api/templates/{id}/launch` | admin | Create a pending job and put it on the queue. A git project's job runs the last synced commit (409 if never synced). With update on launch or a template branch, the job is `waiting` for a sync instead (a new one, or one of the same branch already pending or running, unless a successful one is within the cache time, which only update on launch has), and goes on the queue with that sync's commit when it succeeds; when it fails, the job ends with `error`. |
| `GET /api/projects/sync-activity` | admin | `?start=&end=&tz=&organization=&team=`: the syncs of the projects the user can see, per day in `tz` by result (successful, failed with error, canceled); for the projects list |
| `POST /api/projects/{id}/sync` | admin | Start a sync job (kind `project_sync`) of a git project; needs use, one at a time |
| `GET /api/projects/{id}/content` | admin | `?branch=`: what the latest successful sync of that branch found (without: the project's own branch): playbooks with the first play's name, roles and collections with source (repository or requirements), version and description; 404 before a sync that listed it |
| `GET /api/projects/{id}/playbooks` | admin | `?branch=`: the playbooks the latest successful sync of that branch found (without: the project's own branch); 404 if it was never synced. For templates with a branch of their own. |
| `POST /api/projects/{id}/webhook`, `DELETE` | admin | Sync on push on (a new secret, shown in this answer only, with the URL path) or off; needs edit on the project |
| `POST /api/webhooks/projects/{id}` | none | Push events from GitHub, GitLab, Gitea or Forgejo, checked with the project's secret (`webhooks.py`); a push to the project's branch syncs it, or once more after a running sync. Answers 202 with what it did. |
| `POST /api/jobs/{id}/cancel` | admin | Cancels a waiting or pending job at once (a sync with the jobs waiting for it); for a running job, records the request and tells its worker (`<prefix>:cancel:<job>`), which stops it and reports `canceled`. The reaper cancels it if the worker doesn't confirm within 60 s. Needs run on the template, use on a sync's project; 409 for finished jobs. |
| `POST /api/jobs/{id}/relaunch` | admin | `{"revision": "same"\|"latest"}`: the job's template again with its limit and extra variables, and its own commit (never syncs) or what a launch runs now (latest). A sync job syncs the same branch again. |
| `GET /api/jobs`, `GET /api/jobs/{id}` | admin | Jobs (with `number`, shown as #1847, and `trigger`: manual, relaunch, webhook, launch or project), newest first; `?organization=`, `?team=`, `?project=` (the project's syncs and the jobs that ran it) |
| `GET /api/job-runs` | admin | The job runs list: `?project=`, `?organization=`, `?start=`, `?end=` (created), `?status=` (successful, failed with error, canceled, running, queued: pending and waiting; repeatable), `?template=` (ids or `sync`), `?inventory=`, `?trigger=` (manual, relaunch, webhook, launch, project), `?q=` (template, playbook, launched by, `#number`), `?id=`, `?sort=` (newest, oldest, longest, shortest), `?limit=` (≤ 100), `?offset=`. Answers `total`, the page's `items` (jobs with `inventory_name` and `hosts`: hosts by worst result, in scope and processed so far; playbook jobs only), `statuses` (matches per status, ignoring the status filter) and the period's `templates` and `inventories` to filter by. |
| `GET /api/overview` | admin | The Overview page: `?organization=&start=&end=&tz=`; the period's playbook jobs (completed, by result, median and 95th percentile duration) and the period as long before, per day, the active jobs (newest few, with hosts reached), what needs attention (templates whose latest job failed, projects and sources whose latest sync failed, schedules whose last run didn't start), the latest finished jobs, projects' and sources' sync states. Only what the user sees. |
| `GET /api/job-runs/export` | admin | The same filters as CSV, at most 10,000 runs |
| `GET /api/jobs/{id}/events?after=N` | admin | Stored events after counter N. Filters: `host`, `status` (repeatable), `task` (part of the name). Filtered output keeps the headers of matching tasks, the play headers and the recap. |
| `GET /api/jobs/{id}/events/stream` | admin | Server-sent events: each stored event (`job_event`, id = counter), then `end` with status and rc. Resumes after `Last-Event-ID`. Same filters. |
| `GET /api/jobs/{id}/hosts`, `GET /api/jobs/{id}/tasks` | admin | Results per host and per task; live while the job runs |
| `GET /api/inventories`, `GET /api/inventories/{id}` | admin | With `vars` (its own for `all`, set with PATCH; `vars_in_effect` adds the sources' on a GET of one), `host_count`, `group_count`, `manual_host_count` (made by hand) and `sources` (in order: name, sync status and error, latest sync job, `synced_at`, `sync_started_at`) |
| `GET /api/variables/reserved` | admin | The variables Glodrik sets itself (connections), refused in hosts', groups', inventories' and templates' variables |
| `GET /api/inventories/sync-activity` | admin | As `/api/projects/sync-activity`, for the syncs of the sources of the inventories the user can see; for the inventories list |
| `GET /api/inventories/{id}/hosts/{id}/jobs` | admin | The host's jobs, newest first, with its results in each |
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
