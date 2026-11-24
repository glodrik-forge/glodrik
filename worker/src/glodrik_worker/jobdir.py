"""Render a job into two directories: one for the EE, one for the broker.

EE directory, mounted at /runner in the EE (ansible-runner's private data dir):

    project/              copy of the project, or a git project's commit (projects.py)
    inventory/hosts.json  groups, variables, become passwords of hosts in scope
    ssh/config            ssh may only reuse the broker's masters
    bin/glodrik-no-master  explains why a host can't be reached
    env/envvars, env/extravars

It contains no SSH key and no SSH password.

Broker directory, mounted at /broker in the broker only:

    broker.json           hosts in scope, password file per host
    ssh/config            one Host entry per host in scope and per gateway
    ssh/keys/<cred>       private keys, mode 0600
    ssh/gateway, ssh/gateway-cert.pub   the job's gateway key and certificate
    pw/<cred>             SSH passwords, mode 0600

Shared directory, written by the broker and mounted read-only at /cp in the EE:
m/<host> control sockets, err/<host>, hosts, status.json.

All credential handling is in this module and broker.py.
"""

from __future__ import annotations

import json
import os
import shutil
from collections.abc import Callable
from pathlib import Path

from .spec import RESERVED_GATEWAY_PREFIX, Gateway, JobSpec, gateway_chain, resolve

EE_ROOT = "/runner"
BROKER_ROOT = "/broker"
SHARED_ROOT = "/cp"


def gateway_alias(gw: Gateway) -> str:
    return RESERVED_GATEWAY_PREFIX + gw.name


def _write(path: Path, content: str, mode: int = 0o600) -> None:
    fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, mode)
    with os.fdopen(fd, "w") as f:
        f.write(content)


# --- EE ----------------------------------------------------------------------

EE_SSH_CONFIG = f"""# ssh in the EE can only reuse the broker's master connections. Without a
# master, the ProxyCommand explains why and fails.
Host *
  ControlMaster no
  ControlPath {SHARED_ROOT}/m/%n
  ProxyCommand {EE_ROOT}/bin/glodrik-no-master %n
  BatchMode yes
  PubkeyAuthentication no
  PasswordAuthentication no
  KbdInteractiveAuthentication no
  IdentityAgent none
  UserKnownHostsFile /dev/null
  GlobalKnownHostsFile /dev/null
"""

NO_MASTER = f"""#!/bin/sh
# ProxyCommand for hosts without a broker connection.
h=$1
if [ -s "{SHARED_ROOT}/err/$h" ]; then
  printf 'glodrik: no connection to %s: %s\\n' "$h" "$(cat "{SHARED_ROOT}/err/$h")" >&2
elif grep -qxF -- "$h" {SHARED_ROOT}/hosts 2>/dev/null; then
  printf 'glodrik: connection to %s is not up yet\\n' "$h" >&2
else
  printf "glodrik: %s is not in this job's scope\\n" "$h" >&2
fi
exit 255
"""

EE_ENVVARS = {
    # Ansible's own ControlPersist and ControlPath must not apply: ssh only
    # reuses the broker's masters. Without ControlPersist Ansible adds no
    # ControlPath of its own.
    "ANSIBLE_SSH_ARGS": f"-o ControlMaster=no -o ControlPath={SHARED_ROOT}/m/%n",
    # reset_connection stops a master; the broker reopens it and these
    # retries (0s, 1s, 3s backoff) wait for it.
    "ANSIBLE_SSH_RETRIES": "3",
}


def inventory(spec: JobSpec, scope: set[str] | None = None) -> dict:
    """The EE's inventory. Become passwords only for hosts in scope; never SSH secrets."""
    hosts = {}
    for name in sorted(spec.hosts):
        hvars = dict(spec.hosts[name].vars)
        if scope is not None and name in scope:
            cred, _ = resolve(spec, name)
            if cred is not None and cred.become_password:
                hvars["ansible_become_password"] = cred.become_password
        hosts[name] = hvars

    groups = {}
    for name in sorted(spec.groups):
        g = spec.groups[name]
        gvars = dict(g.vars)
        if g.priority is not None:
            gvars["ansible_group_priority"] = g.priority
        groups[name] = {
            "hosts": {h: None for h in g.hosts},
            "children": {c: None for c in g.children},
            "vars": gvars,
        }

    return {
        "all": {
            "vars": {**spec.inventory_vars, "ansible_ssh_common_args": f"-F {EE_ROOT}/ssh/config"},
            "hosts": hosts,
            "children": groups,
        }
    }


def render_ee(spec: JobSpec, eedir: Path, fill_project: Callable[[Path], None] | None = None) -> None:
    """EE directory without any secrets. The inventory is rewritten by write_scoped_inventory.

    fill_project(dest) provides a git project's commit; a local project is copied."""
    eedir.mkdir(mode=0o700)
    for sub in ("inventory", "ssh", "env", "bin"):
        (eedir / sub).mkdir(mode=0o700)
    if spec.project_dir is not None:
        shutil.copytree(spec.project_dir, eedir / "project", symlinks=True)
    elif fill_project is not None:
        fill_project(eedir / "project")
    else:
        raise ValueError("a git project needs fill_project")
    if not (eedir / "project" / spec.playbook).is_file():
        where = f"commit {spec.project_revision[:12]}" if spec.project_revision else "the project"
        raise FileNotFoundError(f"playbook {spec.playbook} isn't in {where}")
    _write(eedir / "inventory" / "hosts.json", json.dumps(inventory(spec), indent=2))
    _write(eedir / "ssh" / "config", EE_SSH_CONFIG)
    _write(eedir / "bin" / "glodrik-no-master", NO_MASTER, 0o700)
    _write(eedir / "env" / "extravars", json.dumps(spec.extra_vars))
    _write(eedir / "env" / "envvars", json.dumps({**EE_ENVVARS, **content_paths(eedir / "project")}))


# Collections and roles a sync installed from the project's requirements files (the content commit, docs:
# design/projects.md), first, then the default places, where the EE has its own.
CONTENT_DIR = ".glodrik"
DEFAULT_COLLECTIONS = "~/.ansible/collections:/usr/share/ansible/collections"
DEFAULT_ROLES = "~/.ansible/roles:/usr/share/ansible/roles:/etc/ansible/roles"


def content_paths(project: Path) -> dict[str, str]:
    env = {}
    if (project / CONTENT_DIR / "collections").is_dir():
        env["ANSIBLE_COLLECTIONS_PATH"] = f"{EE_ROOT}/project/{CONTENT_DIR}/collections:{DEFAULT_COLLECTIONS}"
    if (project / CONTENT_DIR / "roles").is_dir():
        env["ANSIBLE_ROLES_PATH"] = f"{EE_ROOT}/project/{CONTENT_DIR}/roles:{DEFAULT_ROLES}"
    return env


def write_scoped_inventory(spec: JobSpec, eedir: Path, scope: set[str]) -> None:
    path = eedir / "inventory" / "hosts.json"
    path.unlink()
    _write(path, json.dumps(inventory(spec, scope), indent=2))


# --- broker ------------------------------------------------------------------


def _key_path(cred_name: str) -> str:
    return f"{BROKER_ROOT}/ssh/keys/{cred_name}"


def gateways_in_use(spec: JobSpec, scope: set[str]) -> list[Gateway]:
    seen: dict[str, Gateway] = {}
    for host in sorted(scope):
        _, gw = resolve(spec, host)
        for g in gateway_chain(spec, gw):
            seen[g.name] = g
    return [seen[n] for n in sorted(seen)]


def gateway_destinations(spec: JobSpec, scope: set[str]) -> list[str]:
    """host:port pairs the job's gateway certificate must allow."""
    dests = set()
    for host in scope:
        h = spec.hosts[host]
        _, gw = resolve(spec, host)
        if gw is not None:
            dests.add(f"{h.address}:{h.port}")
    for g in gateways_in_use(spec, scope):
        if g.gateway:  # an inner gateway is a destination of the outer one
            dests.add(f"{g.address}:{g.port}")
    return sorted(dests)


def broker_ssh_config(spec: JobSpec, scope: set[str]) -> str:
    lines: list[str] = []

    def proxy(gw: Gateway | None) -> None:
        if gw is not None:
            # setsid: the proxy must not share a session with anything that
            # could hang up on it (see the credential proof findings).
            lines.append(f"  ProxyCommand setsid ssh -F {BROKER_ROOT}/ssh/config "
                         f"-W '[%h]:%p' {gateway_alias(gw)}")

    for name in sorted(scope):
        h = spec.hosts[name]
        cred, gw = resolve(spec, name)
        lines += [f"Host {name}", f"  HostName {h.address}", f"  Port {h.port}"]
        if cred is not None:
            lines.append(f"  User {cred.username}")
            if cred.ssh_private_key:
                lines.append(f"  IdentityFile {_key_path(cred.name)}")
            if cred.password:
                lines.append("  PreferredAuthentications publickey,password,keyboard-interactive"
                             if cred.ssh_private_key else
                             "  PreferredAuthentications password,keyboard-interactive")
            else:
                lines += ["  PasswordAuthentication no", "  KbdInteractiveAuthentication no"]
        proxy(gw)
        lines.append("")

    for gw in gateways_in_use(spec, scope):
        lines += [
            f"Host {gateway_alias(gw)}",
            f"  HostName {gw.address}",
            f"  Port {gw.port}",
            "  User glodrik",
            f"  IdentityFile {BROKER_ROOT}/ssh/gateway",
            f"  CertificateFile {BROKER_ROOT}/ssh/gateway-cert.pub",
            # Never send a target's password to a gateway.
            "  PasswordAuthentication no",
            "  KbdInteractiveAuthentication no",
        ]
        proxy(spec.gateways[gw.gateway] if gw.gateway else None)
        lines.append("")

    # Defaults come last: for each option, ssh uses the first value it finds.
    # Host keys aren't checked, as in AAP: hosts get reinstalled and CI hosts
    # come and go. An empty known_hosts means a changed key never makes ssh
    # turn off password logins.
    lines += [
        "Host *",
        "  UserKnownHostsFile /dev/null",
        "  GlobalKnownHostsFile /dev/null",
        "  StrictHostKeyChecking no",
        "  IdentitiesOnly yes",
        "  IdentityAgent none",
        "  ForwardAgent no",
        "  BatchMode no",
        "  ConnectTimeout 10",
        "",
    ]
    return "\n".join(lines)


def render_broker(spec: JobSpec, brokerdir: Path, scope: set[str]) -> Path:
    """Broker directory with credentials for hosts in scope only.

    Returns the path of the gateway public key, which still has to be signed.
    """
    brokerdir.mkdir(mode=0o700)
    for sub in ("ssh", "ssh/keys", "pw", "log"):
        (brokerdir / sub).mkdir(mode=0o700)

    hosts: dict[str, dict] = {}
    written: set[str] = set()
    for name in sorted(scope):
        cred, _ = resolve(spec, name)
        entry: dict = {}
        if cred is not None:
            if cred.ssh_private_key and cred.name not in written:
                key = cred.ssh_private_key
                _write(brokerdir / "ssh" / "keys" / cred.name, key if key.endswith("\n") else key + "\n")
            if cred.password:
                if cred.name not in written:
                    _write(brokerdir / "pw" / cred.name, cred.password)
                entry["password_file"] = f"{BROKER_ROOT}/pw/{cred.name}"
            written.add(cred.name)
        hosts[name] = entry

    _write(brokerdir / "ssh" / "config", broker_ssh_config(spec, scope))
    _write(brokerdir / "broker.json", json.dumps({
        "ssh_config": f"{BROKER_ROOT}/ssh/config",
        "hosts": hosts,
    }, indent=2))
    return brokerdir / "ssh" / "gateway.pub"
