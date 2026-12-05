# Development services

`dev/dev.py` runs PostgreSQL, Valkey and Keycloak (for single sign-on) as rootless podman containers, and the
backend, the worker and the UI's dev server as processes from this repository.

```sh
dev/dev.py up          # start the containers; creates secrets on the first run
dev/dev.py app         # then the backend, the worker and the UI's dev server in the background (--stop: stop them)
dev/dev.py status      # containers and app processes
dev/dev.py env         # print the settings as export lines
dev/dev.py down        # stop the app and the containers; --data also removes the database volume and secrets
```

`app` needs `api/.venv` and `worker/.venv` (`pip install -e '.[test]'`) and `frontend/node_modules` (`npm ci`). It
runs the migrations and creates the admin `admin`, builds the management EE from `management-ee/`, then opens
the UI at http://127.0.0.1:5173. Sign in as `admin` with `GLODRIK_ADMIN_PASSWORD` from the env file, or through
Keycloak as `kim`, `lee` or `noa` with `GLODRIK_DEMO_PASSWORD`.

Ports are published on 127.0.0.1 only (PostgreSQL 55432, Valkey 56379, Keycloak 8180), so job EEs can't reach
them. Secrets, the env file and the app's logs are in `~/.local/state/glodrik-dev`. By hand, each in its own
terminal:

```sh
set -a; . ~/.local/state/glodrik-dev/env; set +a
(cd api && .venv/bin/alembic upgrade head && .venv/bin/python -m glodrik_api ensure-admin admin \
    && .venv/bin/python -m glodrik_api)                                         # :8000
(cd worker && .venv/bin/python -m glodrik_worker serve)
(cd frontend && npm run dev)                                                     # http://127.0.0.1:5173
```

The `glodrik.report` collection the API serves comes from a checkout of
[its repository](https://github.com/glodrik-forge/ansible-collection-glodrik.report) next to this one, if there is
one (to work on it), else from the version `api/Containerfile` pins, fetched into the state directory once.

## Screenshots

`dev/showcase.py` replaces all data of the dev setup with two weeks of a made-up company's work: teams, users,
projects, inventories, templates with surveys, schedules, about 300 jobs with output, syncs, notifications and an
audit log, all in the past. Then it starts the app. Run it again before screenshots, as the schedules go on in dev,
and after changes that the screenshots should show.

```sh
dev/showcase.py            # asks before dropping the database; --yes doesn't, --days and --seed vary it
```

The system tests (`tests/system`) use the same services.
