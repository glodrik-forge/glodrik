# glodrik-frontend

The Glodrik UI: React, TypeScript and PatternFly 6, built with Vite. In the container, nginx serves it and forwards `/api` to the API.

**Status:** roadmap step 5: items "insights and dashboards" and the users part of "simple permissions" done. Signing in with users, managing users; template folders with search; creating, editing, moving and launching templates; jobs with live, filterable output, results per host and task; inventories with each host's job history; statistics as Glodrik's own charts (`src/charts`, Apache ECharts loaded on demand). Credentials (machine, source control, proxy, CA, Galaxy) and git projects with syncs, update on launch, a branch per template, submodules, LFS, proxy and CAs; launching again with a job's own commit or the latest one. Editing inventories goes through the API for now.

## Development

Needs Node.js 26 (`dnf install nodejs26 nodejs26-npm`) and the API running on the host (see `../deploy`, "Development services").

```
npm install
npm run dev          # http://127.0.0.1:5173, forwards /api to GLODRIK_API_URL (default http://127.0.0.1:8000)
npm test             # unit tests (vitest)
npm run build        # typecheck and build into dist/
```

The sign-in page is split: a dark panel with the logo and an illustration (inline SVG in `src/components/Logo.tsx` and `ForgeArt.tsx`, styles in `src/pages/login.css`), and the form; on narrow screens only the form. Sign in with a username and password (in development `admin` and `GLODRIK_ADMIN_PASSWORD` from the env file). The session token is kept in the tab's sessionStorage, so it's gone when the tab closes; a 401 from the API (an expired or ended session) signs out. Signing out ends the session. The account menu in the masthead changes your password and signs out.

What users see and can do follows their grants: every object from the API carries `access` (view, use, run, edit, admin), and the UI only offers what's allowed (launch with run; create, edit, move and delete with edit). Users without any grant see "No access yet". Users are managed by system admins. Statistics are Glodrik's own charts with data from the API, so they follow the same permissions. The organization switcher in the masthead picks the organization the pages show (remembered in the browser); system admins create organizations there.

The browser tests (Playwright) are in `../deploy/tests/system/test_ui.py`. They run this repo's container image against a test API.

## Theme

The UI's rules (one table footer, badges, details beside the list, charts, …) are in `AGENTS.md`; follow them for every change.

PatternFly 6 with Glodrik's look (docs: design/ui-cli-and-tui.md): `src/theme.css` overrides PatternFly's semantic tokens (brand colour, backgrounds, fonts, corner radius) for light and dark, so components follow without per-component styling; the few components that ignore the tokens are overridden there too, with a comment. Dark is the default; `src/theme.tsx` applies the choice from the user menu (dark, light, like the system; kept in the browser's local storage) with PatternFly's `pf-v6-theme-dark` class, and the charts read their colours from `theme.css`. Fonts (Inter, JetBrains Mono) come from `@fontsource-variable`, served as files: the Content-Security-Policy refuses `data:` fonts, so Vite never inlines them. The shell (`src/App.tsx`): the sidebar with the logo, organization, grouped navigation and the user; on narrow screens a top bar with the menu button.

## Pages

| Path | Page |
|---|---|
| `/templates` | The teams with their template counts. Templates belong to teams; teams are created through the API for now. |
| `/templates?team=<id>`, `/templates?folder=<id>` | Teams with their folder trees, the open place's subfolders and templates with their latest job, and actions to create, rename, move and delete folders and templates. Launching opens the job. |
| `/templates?q=text` | Search across all teams by template name or playbook, with each template's team and folder. Moving goes to any team or folder of the same organization; a template's projects and inventories come from its organization and show their owner. |
| `/jobs` | Jobs and project syncs, newest first, with their team, who launched them and their commit; refreshes while any is pending or running. A job of a git project shows its commit; "Launch again" offers the same commit or the latest one (syncing first with update on launch or a template branch), with the job's limit and extra variables. A job that waits for its sync shows `waiting` and links to the sync; jobs show the branch and submodule commits they used. Unfinished jobs and syncs have Cancel (with confirmation; a running one shows "Canceling…" until its worker stopped it), and canceled ones say who canceled them. Warnings from the worker (LFS files that stayed pointer files) show on the job; syncs have no statistics link. |
| `/jobs/<id>?host=web1&status=failed&task=deploy&tab=hosts` | Job details, a chart of its results, and three tabs. **Output:** live, filtered by host, results (several at once) and task name; filtered output keeps task and play headers and the recap. **Hosts:** results and duration per host, as in the recap. **Tasks:** each task's module, file and line, results, slowest host and total time. Filters and tab are in the URL, so links can open a job filtered; selecting a slice of the chart or "Show output" on a host or task sets them. |
| `/topology` | System admins: every component and its state, refreshed every 5 s. A diagram (API instances; PostgreSQL and Valkey; workers, with dashed lines to the worker they copy from) coloured by state, the components with details (versions, sizes, connections, queues), and the workers with role, state, last heartbeat, running jobs and version, their copies per project (expandable), Resync, Disable/Enable, Remove (offline) and self-healing with its interval. A job waiting for a worker shows why. |
| `/users` | Users with role, status and last sign-in; creating, editing, setting passwords, disabling and deleting them. Admins can't disable, delete or demote themselves. |
| `/inventories`, `/inventories/new`, `/inventories/<id>/edit` | Inventory coverage (host entries per inventory as one bar; a part opens its inventory), the list with search, owner filter, hosts and groups per inventory, owner, and a "…" menu (edit, access, delete); creating and editing on a page of its own. Inventory sources (type, last sync, source status, sync activity) come with sources. |
| `/organization` | The current organization: teams (organization admins create and delete them, team admins edit theirs), groups and their members (organization admins), and the roles on the whole organization The Galaxy servers tab lists the organization's Galaxy and Automation Hub servers in order; its admins add, reorder and remove them. |
| Access (teams, folders, templates, inventories) | Who has which role, including roles inherited from above with where they come from; admins of the scope add roles for a group or a user, change and remove them. Projects and credentials have it too; gateways have no page yet. |
| `/inventories/<id>` | Its details, hosts, groups, variables, sources, schedules and notifications (with sources), permissions; the jobs that ran on it with its sources' syncs (Jobs), and Statistics: the template's figures and charts, with template usage, the hosts that failed most (a bar opens the host) and source sync health |
| `/projects`, `/projects/<id>` | Above the list, sync health (the projects by state as one bar; its legend filters the list) and sync activity (syncs per day of the last 7 days by result). Projects with their source, last sync and commit; creating and editing git projects (URL, branch, source control credential, update on launch with a cache time, a branch per template, install requirements, track submodules, Git LFS, a proxy and certificate authorities as credentials, a sync timeout), syncing (a job, linked from its status), the automation content of the last sync in tabs (playbooks with their first play's name, roles and collections with version, source and description, with a filter), submodules, Access. Projects and templates have a description. Templates of a synced git project choose their playbook from these; with a branch of their own (if the project allows it), they type a path, with that branch's playbooks from its latest sync as suggestions (each playbook shows its first play's name) and a warning for a path that wasn't there. A failed sync shows its reason in the list. Sync on push: turning it on shows the webhook URL and secret once; a new secret or turning it off needs edit. |
| `/credentials` | Machine, source control, proxy, CA (certificates pasted or added as files) and Galaxy / Automation Hub credentials with their owner and which secrets are stored; secrets are write-only (empty keeps them, "Remove" clears one) |
| `/inventories/<id>/hosts/<id>` | A host, its variables, two charts of its last 50 runs (results, duration; a bar opens that job's output for the host) and every job it took part in with its results there. Each job opens with only this host's output. Jobs appear a few seconds after they finish, once they're summarized. |

The results chart uses PatternFly's charts (Victory 37); it's loaded only on job pages, as a separate chunk. Live output reads the API's server-sent events with `fetch`, because `EventSource` can't send the `Authorization` header (`src/sse.ts`). After a network error it reconnects with `Last-Event-ID`, so no event is lost or repeated.

## Container

```
podman build -t localhost/glodrik-frontend:latest .
podman run -d --name glodrik-frontend --network glodrik -p 8080:8080 localhost/glodrik-frontend:latest
```

- Built with `quay.io/hummingbird/nodejs:26-builder`; served by nginx, installed into the `quay.io/hummingbird/python:3.15` runtime (as Hummingbird builds its images, so no package manager). Runs as 65532; nginx listens on 8080 and writes nothing outside `/tmp`.
- The first process is the reporter (`reporter/glodrik_frontend_reporter.py`, only the standard library): it starts nginx, passes signals on and ends with it, and every `GLODRIK_METRICS_INTERVAL` seconds (15) sends the container's CPU and memory (its cgroup) and nginx's connections and requests (`stub_status`) to the API's metrics store, for the topology view. Both go through nginx's internal server on `127.0.0.1:8081`, which only the container itself reaches: `/status` and `/report`, forwarded to the API with the frontend's host name. Its tests: `python3 -m pytest reporter`.
- The UI reports what the browser saw (page loads, its API calls' times, calls that failed) every minute while signed in, to `POST /api/browser` (`src/browserFigures.ts`).
- nginx forwards `/api/` to the upstream in `/etc/nginx/glodrik/api-upstream.conf`, by default `glodrik-api:8000` on the same podman network. Mount another file there to point elsewhere.
- Every other path serves `index.html`, so links to pages work. Built assets are cached for a year (their names contain hashes); `index.html` isn't cached.
- Security headers: a Content-Security-Policy that only allows the UI's own scripts and styles (plus inline styles, which PatternFly uses), `X-Frame-Options: DENY`, `nosniff` and no referrer.
