# sindri-frontend

The Sindri UI: React, TypeScript and PatternFly 6, built with Vite. In the container, nginx serves it and forwards `/api` to the API.

**Status:** roadmap step 5: items "insights and dashboards" and the users part of "simple permissions" done. Signing in with users, managing users; template folders with search; creating, editing, moving and launching templates; jobs with live, filterable output, results per host and task; inventories with each host's job history; links to Grafana's dashboards and Grafana panels embedded on host pages. Credentials (machine, source control, proxy, CA, Galaxy) and git projects with syncs, update on launch, a branch per template, submodules, LFS, proxy and CAs; launching again with a job's own commit or the latest one. Editing inventories goes through the API for now.

## Development

Needs Node.js 26 (`dnf install nodejs26 nodejs26-npm`) and the API running on the host (see `../sindri-deploy`, "Development services").

```
npm install
npm run dev          # http://127.0.0.1:5173, forwards /api to SINDRI_API_URL (default http://127.0.0.1:8000)
                     # and /grafana to SINDRI_GRAFANA_URL's origin (default http://127.0.0.1:3000),
                     # with the session check nginx does (vite.config.ts)
npm test             # unit tests (vitest)
npm run build        # typecheck and build into dist/
```

The sign-in page is split: a dark panel with the logo and an illustration (inline SVG in `src/components/Logo.tsx` and `ForgeArt.tsx`, styles in `src/pages/login.css`), and the form; on narrow screens only the form. Sign in with a username and password (in development `admin` and `SINDRI_ADMIN_PASSWORD` from the env file). The session token is kept in the tab's sessionStorage, so it's gone when the tab closes; a 401 from the API (an expired or ended session) signs out. The API also sets the token as an HttpOnly cookie, which only opens Grafana. Signing out ends the session for both. The account menu in the masthead changes your password and signs out.

What users see and can do follows their grants: every object from the API carries `access` (view, use, run, edit, admin), and the UI only offers what's allowed (launch with run; create, edit, move and delete with edit). Users without any grant see "No access yet". Users are managed by system admins. Statistics (the Statistics link, dashboard links and embedded panels) open the Grafana organization of the object's Sindri organization (`orgId`), which only has that organization's data; they show once the API has synced it. The organization switcher in the masthead picks the organization the pages show (remembered in the browser); system admins create organizations there.

The browser tests (Playwright) are in `../sindri-deploy/tests/system/test_ui.py`. They run this repo's container image against a test API.

## Theme

PatternFly 6 with Sindri's look (docs: design/ui-cli-and-tui.md): `src/theme.css` overrides PatternFly's semantic tokens (brand colour, backgrounds, fonts, corner radius) for light and dark, so components follow without per-component styling; the few components that ignore the tokens are overridden there too, with a comment. Dark is the default; `src/theme.tsx` applies the choice from the user menu (dark, light, like the system; kept in the browser's local storage) with PatternFly's `pf-v6-theme-dark` class, and tells embedded Grafana panels. Fonts (Inter, JetBrains Mono) come from `@fontsource-variable`, served as files: the Content-Security-Policy refuses `data:` fonts, so Vite never inlines them. The shell (`src/App.tsx`): the sidebar with the logo, organization, grouped navigation and the user; on narrow screens a top bar with the menu button.

## Pages

| Path | Page |
|---|---|
| `/templates` | The teams with their template counts. Templates belong to teams; teams are created through the API for now. |
| `/templates?team=<id>`, `/templates?folder=<id>` | Teams with their folder trees, the open place's subfolders and templates with their latest job, and actions to create, rename, move and delete folders and templates. Launching opens the job. |
| `/templates?q=text` | Search across all teams by template name or playbook, with each template's team and folder. Moving goes to any team or folder of the same organization; a template's projects and inventories come from its organization and show their owner. |
| `/jobs` | Jobs and project syncs, newest first, with their team, who launched them and their commit; refreshes while any is pending or running. A job of a git project shows its commit; "Launch again" offers the same commit or the latest one (syncing first with update on launch or a template branch), with the job's limit and extra variables. A job that waits for its sync shows `waiting` and links to the sync; jobs show the branch and submodule commits they used. Unfinished jobs and syncs have Cancel (with confirmation; a running one shows "Canceling…" until its worker stopped it), and canceled ones say who canceled them. Warnings from the worker (LFS files that stayed pointer files) show on the job; syncs have no statistics link. |
| Statistics ↗ | Grafana's overview in a new tab. Job and host pages and the templates' menu link to their own dashboard. |
| `/jobs/<id>?host=web1&status=failed&task=deploy&tab=hosts` | Job details, a chart of its results, and three tabs. **Output:** live, filtered by host, results (several at once) and task name; filtered output keeps task and play headers and the recap. **Hosts:** results and duration per host, as in the recap. **Tasks:** each task's module, file and line, results, slowest host and total time. Filters and tab are in the URL, so links can open a job filtered; selecting a slice of the chart or "Show output" on a host or task sets them. |
| `/topology` | System admins: every component and its state, refreshed every 5 s. A diagram (API instances; PostgreSQL, Valkey, Grafana; workers, with dashed lines to the worker they copy from) coloured by state, the components with details (versions, sizes, connections, queues, Grafana's last sync), and the workers with role, state, last heartbeat, running jobs and version, their copies per project (expandable), Resync, Disable/Enable, Remove (offline) and self-healing with its interval. A job waiting for a worker shows why. |
| `/users` | Users with role, status and last sign-in; creating, editing, setting passwords, disabling and deleting them. Admins can't disable, delete or demote themselves. |
| `/inventories` | Inventories with their owner (a team, or the organization) |
| `/organization` | The current organization: teams (organization admins create and delete them, team admins edit theirs), groups and their members (organization admins), and the roles on the whole organization The Galaxy servers tab lists the organization's Galaxy and Automation Hub servers in order; its admins add, reorder and remove them. |
| Access (teams, folders, templates, inventories) | Who has which role, including roles inherited from above with where they come from; admins of the scope add roles for a group or a user, change and remove them. Projects and credentials have it too; gateways have no page yet. |
| `/inventories/<id>` | Its hosts, searchable |
| `/projects`, `/projects/<id>` | Projects with their source, last sync and commit; creating and editing git projects (URL, branch, source control credential, update on launch with a cache time, a branch per template, install requirements, track submodules, Git LFS, a proxy and certificate authorities as credentials, a sync timeout), syncing (a job, linked from its status), the automation content of the last sync in tabs (playbooks with their first play's name, roles and collections with version, source and description, with a filter), submodules, Access. Projects and templates have a description. Templates of a synced git project choose their playbook from these; with a branch of their own (if the project allows it), they type a path, with that branch's playbooks from its latest sync as suggestions (each playbook shows its first play's name) and a warning for a path that wasn't there. A failed sync shows its reason in the list. Sync on push: turning it on shows the webhook URL and secret once; a new secret or turning it off needs edit. |
| `/credentials` | Machine, source control, proxy, CA (certificates pasted or added as files) and Galaxy / Automation Hub credentials with their owner and which secrets are stored; secrets are write-only (empty keeps them, "Remove" clears one) |
| `/inventories/<id>/hosts/<id>` | A host, its variables, two embedded Grafana panels (results over time, duration per run) and every job it took part in with its results there. Each job opens with only this host's output. Jobs appear a few seconds after they finish, once they're summarized. |

The results chart uses PatternFly's charts (Victory 37); it's loaded only on job pages, as a separate chunk. Live output reads the API's server-sent events with `fetch`, because `EventSource` can't send the `Authorization` header (`src/sse.ts`). After a network error it reconnects with `Last-Event-ID`, so no event is lost or repeated.

## Container

```
podman build -t localhost/sindri-frontend:latest .
podman run -d --name sindri-frontend --network sindri -p 8080:8080 localhost/sindri-frontend:latest
```

- Built with `quay.io/hummingbird/nodejs:26-builder`, served by `quay.io/hummingbird/nginx:1.30`. Both run as 65532; nginx listens on 8080 and writes nothing outside `/tmp`.
- nginx forwards `/api/` and `/grafana/` to the upstreams in `/etc/nginx/sindri/api-upstream.conf`, by default `sindri-api:8000` and `sindri-grafana:3000` on the same podman network. Mount another file there to point elsewhere.
- **Grafana only with a session:** for `/grafana/`, nginx asks the API whether the session cookie is valid (`auth_request` to `/api/session/check`) and sends the user name the API returns to Grafana in `X-WEBAUTH-USER`, replacing any such header from the browser. Without a session, pages are redirected to Sindri's sign-in and other requests get a 401; users who aren't admins get a 403. Grafana Live's WebSocket is forwarded too.
- Every other path serves `index.html`, so links to pages work. Built assets are cached for a year (their names contain hashes); `index.html` isn't cached.
- Security headers: a Content-Security-Policy that only allows the UI's own scripts and styles (plus inline styles, which PatternFly uses), `X-Frame-Options: DENY`, `nosniff` and no referrer. Grafana's responses get `frame-ancestors 'self'` instead, so only Sindri's pages can embed its panels.
