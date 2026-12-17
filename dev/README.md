# :computer: Local Glodrik development

Use this setup to work on the API, worker, or web interface. It runs PostgreSQL, Valkey, and Keycloak in rootless
Podman containers, and runs Glodrik's own development processes on the host.

## :wrench: Set up and start

Install rootless Podman, Python 3.15, and Node.js 26. Run these commands from the repository root:

```sh
(cd api && python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]')
(cd worker && python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]')
(cd frontend && npm ci)
dev/dev.py up
dev/dev.py app
```

`up` starts the supporting services and creates development secrets on the first run. `up --sso authentik`
starts authentik instead of Keycloak, `up --sso keycloak` switches back, and `up --no-sso` leaves both out, as CI
does for jobs that don't sign in through one. Later runs of `up` keep the last choice. `app` applies migrations,
ensures the administrator account exists, builds the management execution environment, reinstalls the API or
worker package if its installed version isn't its `pyproject.toml`'s (the API gives work only to workers of its own
version), and starts the app.

Open <http://127.0.0.1:5173/> and sign in as `admin` with `GLODRIK_ADMIN_PASSWORD` in
`~/.local/state/glodrik-dev/env`. To test single sign-on, use Keycloak with `kim`, `lee`, or `noa` and
`GLODRIK_DEMO_PASSWORD`.

With authentik, sign in as `eva.lang` (Glodrik administrator), `max.haas`, `ida.wolf`, or `ben.roth` with
`GLODRIK_DEMO_PASSWORD`. They're in authentik groups named like the groups of `dev/showcase.py`'s Acme
organization, which maps its groups to them, so run the showcase first for Acme. authentik's admin interface is
<http://127.0.0.1:9180/> as `akadmin` with `GLODRIK_AUTHENTIK_ADMIN_PASSWORD`. Like a default authentik, it marks
e-mail addresses as unverified, so Glodrik doesn't take them over.

## :gear: Manage the local stack

| Command | What it does |
| --- | --- |
| `dev/dev.py status` | Shows the containers and development processes. |
| `dev/dev.py app --stop` | Stops the API, worker, and UI. |
| `dev/dev.py down` | Stops the app and removes the development containers. |
| `dev/dev.py env` | Prints environment settings for running a component by hand. Output includes credentials. |

`dev/dev.py down --data` also removes the development volumes and secrets. State and logs live under
`~/.local/state/glodrik-dev` by default. The supporting services listen on loopback only: PostgreSQL on
55432, Valkey on 56379, Keycloak on 8180, and authentik on 9180.

For individual services, see the [API](../api/README.md), [worker](../worker/README.md), and
[frontend](../frontend/README.md) guides. The API serves a sibling checkout of
[the reporting collection](https://github.com/glodrik-forge/ansible-collection-glodrik.report) if present, or
the version pinned in [`api/Containerfile`](../api/Containerfile).

## :test_tube: Test data

`dev/showcase.py` fills the dev instance with a fictional organization's teams, projects, Linux and Windows
inventories, surveys, Library, and job history. The Library's collections and roles are in
`dev/showcase_library.py`. **It replaces all data in the dev instance.** It asks for confirmation by default. Run
`dev/showcase.py --help` for the available options.

## :package: Try changes on an installation

To try a checkout on a machine installed with the [installer](../install/ansible/README.md), build the images there
as the user that runs Glodrik, from the repository root, and run the playbook without pulling:

```sh
dev/images.sh                    # or only some: dev/images.sh api frontend
ansible-playbook -i inventory.yml playbook.yml -e glodrik_pull=false -e glodrik_gateway_pull=false
```

The images get the names the installer uses (`ghcr.io/glodrik-forge/glodrik-<name>:latest`, or
`REGISTRY=harbor.example.com/glodrik-forge` for another `glodrik_image_ghcr_registry`). If the worker runs, the broker and
management EE also go into its own podman. The playbook restarts what changed and updates the database. Build
`gateway` on the gateway's machine.

For automated checks across components, see the [system test guide](../tests/system/README.md).
