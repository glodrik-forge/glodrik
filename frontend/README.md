# :desktop_computer: Glodrik web interface

The Glodrik web interface uses React, TypeScript, and PatternFly 6. Vite serves it during development and builds
the static assets for nginx.

## :computer: Run it locally

Use Node.js 26 and a running Glodrik API. The [development guide](../dev/README.md) starts the full stack,
including Vite. To start Vite on its own with the API already running, use these commands from this directory:

```sh
npm ci
npm run dev
```

Open <http://127.0.0.1:5173/>. Vite forwards `/api` to `http://127.0.0.1:8000` by default. Set
`GLODRIK_API_URL` before starting Vite to use a different backend.

Run `npm test` for the Vitest suite and `npm run build` to type-check and write the production build to `dist/`.

## :art: Work on the interface

- Read the [frontend guidelines](AGENTS.md) for shared layouts, components, and accessibility.
- Find routes and the application shell in [`src/App.tsx`](src/App.tsx), and page implementations in
  [`src/pages/`](src/pages/). The API provides the user's permissions for each resource.
- Use the light and dark tokens in [`src/theme.css`](src/theme.css) and the shared charts in
  [`src/charts/`](src/charts/), which use Apache ECharts.
- Live output uses server-sent events. [`src/sse.ts`](src/sse.ts) handles reconnects and resumes from the last
  event received.

Playwright tests live in [`tests/system/test_ui.py`](../tests/system/test_ui.py) and
[`test_ui_admin.py`](../tests/system/test_ui_admin.py). They run the frontend
container against a test API. See the [system test guide](../tests/system/README.md) for setup.

## :package: Build and run the container

From this directory, using the existing `glodrik` Podman network:

```sh
podman build -t localhost/glodrik-frontend:latest .
podman run -d --name glodrik-frontend --network glodrik -p 8080:8080 localhost/glodrik-frontend:latest
```

nginx serves the UI on port 8080 and forwards `/api/` to `glodrik-api:8000`. Mount a file at
`/etc/nginx/glodrik/api-upstream.conf` to use a different upstream. The
[Podman installation guide](../install/ansible/README.md) sets up the HTTPS reverse proxy. Port 8080 refuses the
workers' endpoints (`/api/internal/`); port 8082 serves only those and `/api/health`, for workers on other machines,
which the installer's proxy forwards there from its worker port.

nginx's own errors (an unknown asset, a request that's too large, the API not answering) keep their status and get a
page with an image for browsers and `{"detail": "..."}` for `/api/`; the API's own errors pass through. The build
writes the pages from `src/errors.json` and the images in `public/errors/`
([`scripts/error-pages.mjs`](scripts/error-pages.mjs)), and the UI shows the same ones when a page's object can't be
loaded. The installer's HTTPS proxy runs from this image with `nginx` as its entrypoint and includes
`/etc/nginx/glodrik/errors-http.conf` and `errors-server.conf` too, so it has the pages while the frontend is down.

The container's [reporter](reporter/glodrik_frontend_reporter.py) sends nginx and container metrics to the API
for the topology page. Run its tests with `python3 -m pytest reporter`.
