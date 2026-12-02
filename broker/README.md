# glodrik-broker

Runs next to a job's execution environment (EE), which joins the broker's network namespace, and holds the job's SSH credentials. It opens one authenticated OpenSSH master connection per host when the EE first needs it (connections on demand). Ansible in the EE only reuses those connections, so the EE never gets an SSH key or password.

See Credentials and gateways (docs: design/credentials-and-jump-hosts.md, Scope) for the design. The worker starts and removes the broker; it's not run by hand.

## Input and output

The worker mounts `/broker` with:

| Path | Contents |
|---|---|
| `broker.json` | `{"ssh_config": "...", "scope": "inventory" \| "strict", "hosts": {"<host>": {"password_file": "..."}}, "prewarm": [...], "runtime": {...}}` |
| `ssh/config` | One entry per inventory host in scope and per gateway |
| `ssh/keys/`, `pw/` | Keys, passwords and become passwords of the hosts in scope, their groups and the job's default |
| `ssh/gateway`, `ssh/gateway-cert.pub` | The job's gateway key and certificate |

`hosts` are the inventory hosts the job may reach (every inventory host, or with strict scope the planned ones); `prewarm` opens at once; `runtime` (not with strict scope) holds the groups with their place in Ansible's merge order, ancestors, credential and gateway, and the credentials' ssh options, for hosts the playbook adds with `add_host`.

The broker writes to `/cp`, which the EE mounts read-only:

| Path | Contents |
|---|---|
| `broker.sock` | Requests from the EE's ssh wrapper: one JSON line `{"host", "address", "port", "groups"}`, answered `{"ok": true}` once the master is up or `{"error": "..."}` |
| `m/<host>` | Control socket of the host's master |
| `err/<host>` | Why the last connection attempt failed |
| `hosts` | The inventory hosts in scope |
| `status.json` | `{"ready": bool, "hosts": {"<host>": "up" \| "connecting" \| "failed"}}` |
| `/broker/log/connections.jsonl` (its own directory, not the EE's) | One line per connection attempt: `{"gateway": "<id>" or null, "result": "ok" \| "auth_failed" \| "unreachable" \| "failed", "seconds": …}`; no host names or reasons. The worker reads it as it grows for its figures (`glodrik.broker.connections`, `glodrik.broker.connect.duration`). A host's gateway comes from `broker.json` (`hosts.<name>.gateway`) or, for a host added at run time, its groups'. |

## Behaviour

- **`ready`** turns true once the request socket listens. The planned hosts' masters open meanwhile; the EE's wrapper waits for each host's master anyway.
- **Hosts added at run time** get the credential and gateway of the last of their groups (and the groups' ancestors) in Ansible's order that has one, else the job's default and no gateway. Behind a gateway, a host needs a certificate naming its address: the broker writes `certreq/<n>.json` (`{"host", "destination"}`), the worker has the API sign the job's gateway key for it and puts it at `ssh/runtime/<n>-cert.pub` (or `certreq/<n>.error`), and the host's login offers that certificate first. Without one after 60 s, the host fails.
- **Become passwords:** Glodrik's `sudo` and `su` become plugins in the EE send the same request with `"become": true` and get the become password of the host's credential (`pw/<credential>.become`) with the answer, once the host is connected; never for hosts outside the scope.
- **At most 20 logins at once** (`GLODRIK_BROKER_MAX_CONNECTING`).
- **Reconnects:** a master that exits, or that a client stops with `ssh -O stop` (as Ansible's `reset_connection` does), is reopened. A failed host is answered with its reason and tried again on a later request, after a backoff of up to 30 s.
- **Passwords** go to `ssh` through `SSH_ASKPASS` (`glodrik-askpass`), with no `sshpass` and no pty.
- **UID:** the broker runs as 65532, Hummingbird's container user. An OpenSSH master only accepts clients with its own kernel UID, so the worker maps the broker's 65532 and the EE's 1000 to the same host user with `--userns=keep-id` per container. The same goes for the request socket.

## Tests

```
python3 -m venv .venv && .venv/bin/pip install pytest
.venv/bin/pytest
```

The unit tests use a fake `ssh`. The acceptance tests in `glodrik-deploy` run the broker against the lab.

## Image

Based on `quay.io/hummingbird/python:3.15-builder`, with `openssh-clients` (OpenSSH 10.6) and `util-linux-core` for `setsid`. A slimmer image is possible later.
