# :test_tube: Glodrik system tests

The backend, the queue, the worker, the connection broker, the EE and the UI together, without real hosts: the
playbooks run against localhost, and nothing is contacted beyond the test servers the tests start themselves.

## :computer: Run the tests

Use Python 3.15. Run these commands from the repository root.

```sh
dev/dev.py up                                   # PostgreSQL, Valkey and Keycloak as rootless containers
(cd api && python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]')
(cd worker && python3.15 -m venv .venv && .venv/bin/pip install -e '.[test]')
python3.15 -m venv tests/.venv && tests/.venv/bin/pip install -r tests/system/requirements.txt
tests/.venv/bin/playwright install chromium     # for the UI tests
tests/.venv/bin/pytest tests/system
```

They need podman (rootless) and `ssh-keygen`. The tests start the backend and a worker as processes from `api/`
and `worker/`, with a throwaway database and their own Valkey prefix on the dev services, and sign in as `admin`
with `GLODRIK_ADMIN_PASSWORD` from the dev env file (`~/.local/state/glodrik-dev/env`). They build what they run
from this repository: the management EE (`management-ee/`), the connection broker (`broker/`), the frontend's
image (`frontend/`), a test git server (`gitserver/`), an SSH server for copying clones (`rsyncsource/`) and a
controller with an ansible-core before 2.19 (`older-ansible/`). The tests' own ansible-core (`requirements.txt`)
plays a controller elsewhere in `test_external_runs.py`.

| Variable | Meaning |
|---|---|
| `GLODRIK_EE` | The image jobs run in. Default: the management EE built from `management-ee/` |
| `GLODRIK_PULL_EE` | An EE image in a registry, for the pull policy "always" (`test_environments.py`); without it that test is skipped |
| `GLODRIK_TEST_IMAGES` | Set: the backend and the worker run in their images, built from `api/` and `worker/Containerfile`, as in CI; the worker with its own podman, the images built here loaded into it. Else as processes from their `.venv` |
| `GLODRIK_TEST_IMAGES_BUILT` | Set: the images (management EE, broker, backend, worker, frontend) are built from this checkout already, as CI does before the tests; none is built, a missing one stops the run |

Each UI test file signs in once at its start: a selection with `-k` must include `sign_in`.

## :clipboard: What the tests cover

| File | Covers |
|---|---|
| `test_job_flow.py` | Launching through the backend, the queue and the worker: status and stored events of successful and failed jobs, a job that can't run, application credentials, masking patterns |
| `test_projects.py` | Git projects against the test git server: SSH and HTTPS, CAs, proxies, submodules, LFS, requirements files, timeouts and cancelling, webhooks, workers copying clones, cleanup |
| `test_environments.py` | Execution environments: inspection, the images a worker reports, the pull policies |
| `test_vault.py` | Vault credentials: decrypted for the job, what they decrypt to masked |
| `test_sources.py` | Syncing inventory from sources |
| `test_external_runs.py` | The `glodrik.report` collection reporting runs from elsewhere |
| `test_cli.py` | The CLI downloaded from the backend: tokens, test runs, their requirements files, Ctrl-C |
| `test_library.py` | The Library with the real ansible-galaxy: publishing, the import job, installing collections and roles (with a role's dependency, through the v1 API and signed downloads), a tampered tarball |
| `test_telemetry.py` | OpenTelemetry export and the metrics store |
| `test_ui.py` | The UI in Chromium through the frontend's nginx, first half: signing in, folders, templates, launching and live output, jobs, projects, the Library, inventories, users and access |
| `test_ui_admin.py` | The UI's second half: organizations and teams, surveys, schedules, notifications, tokens, credentials, Galaxy servers, topology, execution environments, search, the overview, signing out, single sign-on, what nginx forwards, and the error pages |

Tests that need real hosts behind a gateway (lab VMs) aren't part of this repository.
