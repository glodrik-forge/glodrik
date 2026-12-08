# AGENTS.md: the API

Adds to the [repository's rules](../AGENTS.md). What the API does, its settings, data model and endpoints are in
[`README.md`](README.md): search it, it's long.

## Rules

- Python 3.15, FastAPI, SQLAlchemy, Alembic, PostgreSQL and Valkey. Typed: mypy runs on `src/`.
- **Permissions:** every endpoint checks them with `access.py`'s capabilities (`view`, `use`, `run`, `test`, `edit`,
  `admin`). A new kind of object gets its grants there, not a check of its own.
- **Audit log:** changes of the objects in `audit.py`'s `SPECS` are recorded on their own, in the same transaction. A
  new model users change goes into `SPECS`; what isn't a change of a row (signing in, a group member) uses
  `audit.record()`.
- **Secrets** are stored encrypted with `crypto.py` and are write-only: never returned, logged or put into an audit
  entry. Tokens are shown once and stored as SHA-256.
- **Models change only with a migration** in `migrations/versions/`, numbered after the last one. Applied migrations
  never change. `tests/test_schema.py` fails when models and migrations differ.
- The job spec is the contract with the worker (`jobspec.py` here, `worker/src/glodrik_worker/spec.py` there).
  Change both sides and both components' tests together.
- Endpoints and settings are documented in `README.md`'s tables; a new one gets its row.

## Checks

```sh
../dev/dev.py up                                  # PostgreSQL, Valkey and Keycloak
set -a; . ~/.local/state/glodrik-dev/env; set +a
.venv/bin/pytest -n auto --dist loadfile          # a throwaway database per session, one session per CPU
mypy --python-executable .venv/bin/python         # mypy from requirements-lint.txt
```

Set up `.venv` as `README.md` says. Run single test files while working (`.venv/bin/pytest tests/test_jobs.py`), the
whole suite once at the end, side by side as above (CI runs it so). Tests in different files may share a session:
one that registers workers or reads organization-wide lists cleans up after itself or uses an organization of its
own. Changes that reach the worker or the UI also need the system tests (`../tests/AGENTS.md`).
