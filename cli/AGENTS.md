# AGENTS.md: the CLI

Adds to the [repository's rules](../AGENTS.md). Commands and usage are in [`README.md`](README.md).

## Rules

- The CLI runs on users' machines: **Python 3.12 or newer**, standard library only (PyYAML is used if it's
  installed). The API also serves it as a single file (`glodrik.pyz`), so it can't gain dependencies. No
  syntax or library function newer than 3.12: ruff checks the syntax for `cli/`, CI runs the tests on 3.12 and 3.15.
- It talks to the API's public endpoints with a personal API token. A new command uses `client.py`, never a private
  endpoint, and the API's permissions decide what it may do.
- Tokens never go into output, logs or files other than the user's config.
- A new command or flag gets its section in `README.md`.

## Checks

```sh
PYTHONPATH=src python3.12 -m pytest tests
mypy                                              # mypy from requirements-lint.txt, config in pyproject.toml
```

Against a running Glodrik: `../tests/system/test_cli.py` (`../tests/AGENTS.md`).
