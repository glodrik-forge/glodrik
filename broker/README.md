# :electric_plug: Glodrik connection broker

Runs next to a job's execution environment (EE), which joins the broker's network namespace, and holds the job's machine credentials. For SSH it opens one authenticated OpenSSH master connection per host when the EE first needs it (connections on demand). Windows hosts over WinRM go through a relay that logs in for the EE. Ansible in the EE only uses those connections, so the EE never gets a key or password.

The [worker](../worker/README.md) starts and removes a broker for each job that needs one.

## :open_file_folder: Files and sockets

The worker mounts `/broker` with:

| Path | Contents |
|---|---|
| `broker.json` | `{"ssh_config": "...", "scope": "inventory" \| "strict", "hosts": {"<host>": {"password_file": "..."}}, "prewarm": [...], "winrm_port": 5985, "check_winrm": true, "runtime": {...}}` |
| `ssh/config` | One entry per inventory host in scope and per gateway |
| `ssh/keys/`, `pw/` | Keys (the worker removes their passphrases), passwords and become passwords of the hosts in scope, their groups and the job's default |
| `ssh/gateway`, `ssh/gateway-cert.pub` | The job's gateway key and certificate |

`hosts` are the inventory hosts the job may reach (every inventory host, or with strict scope the planned ones), those over WinRM with `winrm` (address, settings, login), those whose settings can't be used with `error`; `prewarm` opens at once; `runtime` (not with strict scope) holds the groups with their place in Ansible's merge order, ancestors, credential and gateway, and the credentials' ssh options, for hosts the playbook adds with `add_host`.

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
- **Become passwords:** Glodrik's `sudo`, `su` and, for Windows, `glodrik_runas` become plugins in the EE send the same request with `"become": true` and get the become password of the host's credential (`pw/<credential>.become`) with the answer, once the host is connected; never for hosts outside the scope.
- **WinRM** (`winrm.py`): Ansible's `psrp` and `winrm` connections in the EE talk plain HTTP with a placeholder login to the relay on `127.0.0.1:5985` at `/<host>/wsman`, in the network namespace they share. The relay logs in to the host over HTTP or HTTPS (Basic, client certificate, NTLM, Kerberos, Negotiate, CredSSP), encrypts the messages as the login does and passes them on. Behind a gateway it connects through a Unix socket that `ssh -N -L` forwards to the host. For Kerberos the domain controllers a credential names go into a `krb5.conf` of the broker's own, behind a gateway as Unix sockets leading to their port 88; DNS finds the others. Errors are answered as SOAP faults, the one form whose text both connections show. After a refused login the same answer is given for 10 s without another attempt, so retries don't lock the account.
- **`check_winrm`** (test runs): the broker also logs in once to each planned Windows host, through the relay, and reports it in `status.json` and `err/`. No connection stays open.
- **At most 20 logins at once** (`GLODRIK_BROKER_MAX_CONNECTING`).
- **Reconnects:** a master that exits, or that a client stops with `ssh -O stop` (as Ansible's `reset_connection` does), is reopened. A failed host is answered with its reason and tried again on a later request, after a backoff of up to 30 s.
- **Passwords** go to `ssh` through `SSH_ASKPASS` (`glodrik-askpass`), with no `sshpass` and no pty.
- **UID:** the broker runs as 65532, Hummingbird's container user. An OpenSSH master only accepts clients with its own kernel UID, so the worker maps the broker's 65532 and the EE's 1000 to the same host user with `--userns=keep-id` per container. The same goes for the request socket.

## :test_tube: Tests

```
python3 -m venv .venv && .venv/bin/pip install -r requirements-dev.txt
.venv/bin/pytest
```

The unit tests use a fake `ssh` and a fake WinRM listener; the system tests (`../tests/system`) run the real `ssh`. WinRM against a real Windows host is tested by hand.

## :package: Container image

Based on `quay.io/hummingbird/python:3.15-builder`, with `openssh-clients` (OpenSSH 10.6), `util-linux-core` for `setsid`, `krb5-libs`, and the Python packages of `requirements.txt`; `gssapi` and `krb5` have no wheels and are compiled in a stage of their own.
