# AGENTS.md: system and upgrade tests

Adds to the [repository's rules](../AGENTS.md). How to run them, their settings and what each file covers are in
[`system/README.md`](system/README.md).

The upgrade test (`upgrade/`, [`upgrade/README.md`](upgrade/README.md)) installs the last release, makes data and
upgrades to this checkout. Something new that an upgrade must keep (a kind of secret, a setting stored apart) gets
its object in its `prepare` and its check in `check`; it uses the last release's API, so new fields wait until they
are released.

## Rules

- `system/` tests everything together: API, queue, worker, broker, EE and UI, against localhost and test servers the
  tests start themselves. Nothing outside them is contacted. Tests that need real hosts behind a gateway don't belong
  here.
- Python 3.15, pytest, Playwright for the UI tests (`test_ui.py`, `test_ui_admin.py`). They build the images they run from this repository.
- Anything a user can click or type in the UI gets a step in a UI test file. Each signs in once at its start, and
  its tests build on each other in one browser page: a selection with `-k` must include `sign_in`. Their fixtures
  are in `conftest.py`, their steps (`row`, `choose`, `sign_in`, ...) in `ui_helpers.py`. A new step goes in the file
  of its area; a new area goes in the shorter of the two files.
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

They take a while and need rootless podman: run the files that cover the change while working. CI runs them in six
jobs side by side (`.github/workflows/system.yml`), about the same time each: `test_projects.py` in two by its
tests' names, the two UI files, and the other files in two groups. New tests in `test_projects.py` and new files go
to the second job of their pair; move some to the first when that job gets much longer than the others. CI builds or loads all images before the tests
(`.github/scripts/images.sh`, GitHub's cache) and sets `GLODRIK_TEST_IMAGES_BUILT`: a new image the tests need gets
its place there too.
