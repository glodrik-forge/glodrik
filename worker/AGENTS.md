# AGENTS.md: the worker

Adds to the [repository's rules](../AGENTS.md). How jobs, syncs and inventory sources run is in
[`README.md`](README.md): search it, it's long.

## Rules

- Python 3.15, typed (mypy on `src/`). `src/glodrik_worker/scripts/` runs with the Python of an execution
  environment, so it stays compatible with Python 3.10 and uses only the standard library and what ansible-core
  brings (`ansible`, `yaml`).
- **Security is the point of this component.** Keep these true:
  - Every secret of a job's credentials is masked (`mask.py`) before an event, an error or output leaves the worker.
    New data that can carry secrets goes through the masking too.
  - Credentials reach the connection broker, not the EE. Connection variables (`RESERVED_VARS` in `spec.py`) can't be
    set from host, group or extra vars.
  - A project sync runs only Glodrik's own playbook (`playbooks/sync.yml`); nothing from the repository runs, except
    inventory scripts and plugins in an inventory sync, as documented.
  - Containers get only the mounts, network and user they need; read `runner.py` before changing one.
- Glodrik's own playbooks in `playbooks/` stay clean under ansible-lint's production profile.
- The job spec is the contract with the API (`spec.py` here, `api/src/glodrik_api/jobspec.py` there). Change both
  sides and both components' tests together, and the "Job spec v1" section of `README.md`.

## Checks

```sh
.venv/bin/pytest                                  # needs ansible and rsync on PATH for some tests
mypy --python-executable .venv/bin/python         # mypy from requirements-lint.txt
```

Set up `.venv` as `README.md` says. Changes to how jobs run (runner, broker, masking, projects, inventory) also need
the system tests (`../tests/AGENTS.md`), which run real containers.
