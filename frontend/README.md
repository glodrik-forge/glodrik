# sindri-frontend

The Sindri UI: React, TypeScript and PatternFly 6, built with Vite. In the container, nginx serves it and forwards `/api` to the API.

**Status:** roadmap step 4. Template folders with search, creating, editing, moving and launching templates, and jobs with live output. Credentials, inventories and projects are managed through the API for now.

## Development

Needs Node.js 26 (`dnf install nodejs26 nodejs26-npm`) and the API running on the host (see `../sindri-deploy`, "Development services").

```
npm install
npm run dev          # http://127.0.0.1:5173, forwards /api to SINDRI_API_URL (default http://127.0.0.1:8000)
                     # and /grafana to SINDRI_GRAFANA_URL (default http://127.0.0.1:3000)
npm test             # unit tests (vitest)
npm run build        # typecheck and build into dist/
```

Sign in with the API's admin token (`SINDRI_ADMIN_TOKEN`); there are no user accounts yet. The token is kept in the tab's sessionStorage, so it's gone when the tab closes. A 401 from the API signs out.

The browser tests (Playwright) are in `../sindri-deploy/tests/system/test_ui.py`. They run this repo's container image against a test API.

## Pages

| Path | Page |
|---|---|
| `/templates?folder=<id>` | Folder tree, the open folder's subfolders and templates with their latest job, and actions to create, rename, move and delete folders and templates. Launching opens the job. |
| `/templates?q=text` | Search across all folders by template name or playbook, with each template's folder |
| `/jobs` | Jobs, newest first; refreshes while any is pending or running |
| `/jobs/<id>` | Job details and live output |

Live output reads the API's server-sent events with `fetch`, because `EventSource` can't send the `Authorization` header (`src/sse.ts`). After a network error it reconnects with `Last-Event-ID`, so no event is lost or repeated.

## Container

```
podman build -t localhost/sindri-frontend:latest .
podman run -d --name sindri-frontend --network sindri -p 8080:8080 localhost/sindri-frontend:latest
```

- Built with `quay.io/hummingbird/nodejs:26-builder`, served by `quay.io/hummingbird/nginx:1.30`. Both run as 65532; nginx listens on 8080 and writes nothing outside `/tmp`.
- nginx forwards `/api/` to the upstream in `/etc/nginx/sindri/api-upstream.conf`, by default `sindri-api:8000` on the same podman network. Mount another file there to point elsewhere.
- Every other path serves `index.html`, so links to pages work. Built assets are cached for a year (their names contain hashes); `index.html` isn't cached.
- Security headers: a Content-Security-Policy that only allows the UI's own scripts and styles (plus inline styles, which PatternFly uses), `X-Frame-Options: DENY`, `nosniff` and no referrer.
