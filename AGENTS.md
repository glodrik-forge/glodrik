# AGENTS.md: working on Glodrik

Rules for anyone, human or agent, changing this repository. They apply everywhere. A folder with its own `AGENTS.md`
adds the rules of that part; read it before changing something there.

| Folder | What | Own rules |
|---|---|---|
| `api/` | The backend: FastAPI, PostgreSQL, Valkey | [`api/AGENTS.md`](api/AGENTS.md) |
| `worker/` | Runs jobs and syncs with ansible-runner in execution environments | [`worker/AGENTS.md`](worker/AGENTS.md) |
| `broker/` | The connection broker beside each job | [`broker/AGENTS.md`](broker/AGENTS.md) |
| `cli/` | The `glodrik` command-line client | [`cli/AGENTS.md`](cli/AGENTS.md) |
| `frontend/` | The web UI: React, PatternFly 6 | [`frontend/AGENTS.md`](frontend/AGENTS.md) |
| `gateway/` | The SSH gateway image | [`gateway/AGENTS.md`](gateway/AGENTS.md) |
| `management-ee/` | The worker's own execution environment | [`management-ee/AGENTS.md`](management-ee/AGENTS.md) |
| `debug/` | The troubleshooting image of `glodrikctl debug` | [`debug/AGENTS.md`](debug/AGENTS.md) |
| `install/` | Installing with podman or Docker, or on Kubernetes and OpenShift (Helm) | [`install/AGENTS.md`](install/AGENTS.md) |
| `tests/` | System and UI tests of everything together, and the upgrade test | [`tests/AGENTS.md`](tests/AGENTS.md) |
| `dev/` | `dev.py`: the local development services and app | this file |
| `changelogs/` | Release note fragments | this file |

## Working

- **One way for one thing.** Before adding code, find where the same thing is already done and reuse it. Two ways of
  doing the same thing are a bug: fix both.
- Do what the task asks: no unrelated refactoring, speculative features or new dependencies without a reason.
- Start with `git status`, and keep changes that are already in the working tree.
- Read the functions and line ranges that matter, not whole large files. The component READMEs describe behaviour
  and are long: search them.
- Never put secrets, real host names, internal addresses or e-mail addresses into code, tests, docs or commit
  messages. Examples and screenshots use made-up data.
- No purple, violet or lilac anywhere: not in the UI, charts, images or docs. Teal instead.
- Write texts for their reader. A README is for those who use or run that part, CONTRIBUTING.md for contributors.
  Don't explain the obvious, and don't add placeholder examples to forms.

## Every change

- New files start with the same copyright and license lines as the others (AGPL-3.0-or-later); `reuse lint`
  checks it.
- A change in behaviour comes with its tests and with the docs that describe it (the component's README, the
  install guide), in the same change.
- A change users notice gets a fragment in `changelogs/fragments/` (headings in `changelogs/config.yaml`).
  `CHANGELOG.md` is generated at release time: don't edit it.
- Python dependencies are pinned with hashes in `requirements*.txt`. Change `pyproject.toml` or the `.in` file and
  run the command (`pip-compile` or `uv`) at the top of the `.txt` file; don't edit the `.txt` by hand.
- GitHub Actions are pinned to a commit with the version in a comment; Renovate updates them and the other pins
  (`renovate.json`). Keep that form when adding one.
- Don't commit generated files: `.venv/`, `__pycache__/`, `node_modules/`, `frontend/dist/`, `.js` files next to
  `.ts` sources.

## Rolling updates

Hosts may run the previous release and this one for days (`api/src/glodrik_api/versions.py`). So:

- **Migrations keep the previous release working.** Add tables, nullable columns, columns with a server default,
  indexes, wider checks. Dropping or renaming what the previous release uses, changing its type, NOT NULL without a
  server default and narrower checks wait for the next release: expand now, contract one release later.
- **A change the previous release can't read waits for the level.** A new value in an existing column, a new
  meaning of a field: `versions.require(session, "<this release>", "<feature>")` refuses it until every host runs
  this release, and the UI shows why. Reading and showing need no level.
- **The job spec and the internal API stay readable for the previous release's worker.** New fields only when the
  level allows them; workers ignore fields they don't know.

## Checks

The linters CI runs on the whole repository, from `requirements-lint.txt`:

```sh
python3 -m venv /tmp/glodrik-lint && /tmp/glodrik-lint/bin/pip install --require-hashes -r requirements-lint.txt
PATH=/tmp/glodrik-lint/bin:$PATH
ruff check . && ruff format --check .
yamllint . && ANSIBLE_COLLECTIONS_PATH=install/ansible/collections ansible-lint && reuse lint && antsibull-changelog lint
actionlint && zizmor --offline .github                      # after changing .github/
git grep -lE '^#!.*[/ ](ba|da)?sh( |$)|^# shellcheck shell=' -- ':!install/ansible/collections' | xargs shellcheck
```

Ruff: 120 characters, Python 3.15, except `cli/` (3.12) and `worker/src/glodrik_worker/scripts/` (3.10), which run
on other machines' Python (`ruff.toml`).

`dev/dev.py up` starts PostgreSQL, Valkey and Keycloak as rootless podman containers; the API's tests and the system
tests need them. `dev/dev.py app` runs the whole app locally. See [`dev/README.md`](dev/README.md).

How much to check depends on the change:

| Change | Check |
|---|---|
| Docs only | Read the diff, links and wording; `reuse lint` |
| Tests only | Those tests and the linters |
| One component's code | Its tests and type check (its `AGENTS.md`) and the linters |
| Something several components share (job spec, events, queue) | Each component's tests and the system tests that cover it |
| UI | `frontend/AGENTS.md`, and the UI system tests for what a user clicks |
| Database models | A migration; `api/tests/test_schema.py` fails without one |

Run each required check once on the final state, and again only after a change that affects it. Report what actually
ran and passed; never claim a check that didn't run.
