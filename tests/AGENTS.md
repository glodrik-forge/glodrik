# AGENTS.md: system tests

Adds to the [repository's rules](../AGENTS.md). How to run them, their settings and what each file covers are in
[`system/README.md`](system/README.md).

## Rules

- `system/` tests everything together: API, queue, worker, broker, EE and UI, against localhost and test servers the
  tests start themselves. Nothing outside them is contacted. Tests that need real hosts behind a gateway don't belong
  here.
- Python 3.15, pytest, Playwright for `test_ui.py`. They build the images they run from this repository.
- Anything a user can click or type in the UI gets a step in `test_ui.py`. `test_ui.py` signs in once at its start: a
  selection with `-k` must include `sign_in`.
- A test checks behaviour a user or another component relies on, not implementation details. Each file covers one
  area (table in `system/README.md`); a new area gets its row.
- Test data is made up. No secrets: keys and passwords are generated during the run.

## Checks

From the repository's root, after the setup in `system/README.md`:

```sh
dev/dev.py up
tests/.venv/bin/pytest tests/system/test_projects.py      # the files the change touches
tests/.venv/bin/pytest tests/system                       # all, once at the end of a change that needs it
```

They take a while and need rootless podman: run the files that cover the change while working. CI runs them in three
jobs side by side (`.github/workflows/system.yml`): `test_projects.py`, `test_ui.py` and the rest; a new file goes
with the rest unless that job gets much longer than the others. CI builds or loads all images before the tests
(`.github/scripts/images.sh`, GitHub's cache) and sets `GLODRIK_TEST_IMAGES_BUILT`: a new image the tests need gets
its place there too.
