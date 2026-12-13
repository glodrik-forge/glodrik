# AGENTS.md: the connection broker

Adds to the [repository's rules](../AGENTS.md). What the broker does, its files and sockets are in
[`README.md`](README.md).

## Rules

- Python 3.15, typed (mypy on `src/`), in its own small image (`Containerfile`). Standard library only, except the WinRM
  relay (`winrm.py`): `pypsrp` with its CredSSP and Kerberos dependencies, pinned with hashes in `requirements.txt`.
- It holds a job's target credentials and opens SSH and WinRM connections for the EE; the EE never gets a key or
  password.
  Nothing a job's playbook controls may reach a command line, a config file or a log unescaped or unmasked.
- The broker and the worker work together: a change in how connections are set up changes `worker/` too
  (`runner.py`, `jobdir.py`), with both components' tests.

## Checks

```sh
.venv/bin/pytest                                  # unit tests with a fake ssh
mypy                                              # mypy from requirements-lint.txt, config in pyproject.toml
podman build -t localhost/glodrik-broker:test -f broker/Containerfile .   # from the repository's root
```

The real `ssh` runs only in the system tests (`../tests/AGENTS.md`): run them after changing how connections open.
