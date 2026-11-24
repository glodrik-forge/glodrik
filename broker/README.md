# glodrik-broker

Runs next to a job's execution environment (EE), which joins the broker's network namespace, and holds the job's SSH credentials. For every host in the job's scope, it keeps one authenticated OpenSSH master connection. Ansible in the EE only reuses those connections, so the EE never gets an SSH key or password.

See Credentials and gateways (docs: design/credentials-and-jump-hosts.md) for the design. The worker starts and removes the broker; it's not run by hand.

## Input and output

The worker mounts `/broker` with:

| Path | Contents |
|---|---|
| `broker.json` | `{"ssh_config": "...", "hosts": {"<host>": {"password_file": "..."}}}` |
| `ssh/config` | One entry per host in scope and per gateway |
| `ssh/keys/`, `pw/` | Keys and passwords of the hosts in scope |
| `ssh/gateway`, `ssh/gateway-cert.pub` | The job's gateway key and certificate |

The broker writes to `/cp`, which the EE mounts read-only:

| Path | Contents |
|---|---|
| `m/<host>` | Control socket of the host's master |
| `err/<host>` | Why the last connection attempt failed |
| `hosts` | The hosts in scope |
| `status.json` | `{"ready": bool, "hosts": {"<host>": "up" \| "connecting" \| "failed"}}` |

## Behaviour

- **`ready`** turns true once every host has been tried. Failed hosts don't block the job; Ansible reports them as unreachable with the broker's reason.
- **Reconnects:** a master that exits, or that a client stops with `ssh -O stop` (as Ansible's `reset_connection` does), is reopened. Failed hosts are retried with backoff up to 30 s.
- **Passwords** go to `ssh` through `SSH_ASKPASS` (`glodrik-askpass`), with no `sshpass` and no pty.
- **UID:** the broker runs as 65532, Hummingbird's container user. An OpenSSH master only accepts clients with its own kernel UID, so the worker maps the broker's 65532 and the EE's 1000 to the same host user with `--userns=keep-id` per container.

## Tests

```
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/pytest
```

The unit tests use a fake `ssh`. The acceptance tests in `glodrik-deploy` run the broker against the lab.

## Image

Based on `quay.io/hummingbird/python:3.15-builder`, with `openssh-clients` (OpenSSH 10.6) and `util-linux-core` for `setsid`. A slimmer image is possible later.
