# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Render a job into two directories: one for the EE, one for the broker.

EE directory, mounted at /runner in the EE (ansible-runner's private data dir):

    project/              copy of the project, or a git project's commit (projects.py)
    inventory/hosts.json  groups, variables, become passwords of hosts in scope
    ssh/config            ssh may only reuse the broker's masters
    bin/glodrik-ssh       Ansible's ssh: asks the broker for the host's master first
    bin/glodrik-no-master  explains why a host can't be reached
    plugins/become/       Glodrik's sudo, su and runas: the become password from the broker
    env/envvars, env/extravars
    env/cmdline           ansible-playbook's arguments: each vault's --vault-id, the job's options (--tags, --check, …)
    artifacts/<job>/fact_cache/  the fact cache, if the template uses it (facts.py)
    vault/<n>             Ansible Vault passwords, mode 0600 (vault.py)
    secrets/file-<VAR>    application credentials' files, mode 0600; env/envvars has their variables

It contains no SSH key, no SSH password and no become password. Vault passwords are there: Ansible itself
decrypts with them, inside the EE. So are the application credentials' variables and files: the playbook's
API calls (NetBox, Satellite, IPA, ...) need them.

Broker directory, mounted at /broker in the broker only:

    broker.json           hosts in scope, password file per host, which to open at once, and how hosts
                          added at run time get their credential
    ssh/config            one Host entry per host in scope and per gateway
    ssh/keys/<cred>       private keys, mode 0600, without their passphrase (unlock_key)
    pw/<cred>.become      become passwords, mode 0600, for the become plugins
    ssh/gateway, ssh/gateway-cert.pub   the job's gateway key and certificate
    pw/<cred>             passwords, mode 0600
    pw/<cred>.certificate_file, .ca_file   WinRM client certificates with their keys, and CAs

Shared directory, written by the broker and mounted read-only at /cp in the EE:
broker.sock for the EE's requests, m/<host> control sockets, err/<host>, hosts, status.json.

Connections on demand: Ansible's ssh executable in the
EE is glodrik-ssh. It works out the host as ssh does (ssh -G), asks the broker for its master and waits for
it, then runs ssh, which reuses the master. Hosts added at run time pass their groups along (a templated
ssh argument the wrapper removes), so the broker can give them their groups' credential.

All credential handling is in this module and broker.py.
"""

from __future__ import annotations

import configparser
import json
import os
import shlex
import shutil
import subprocess
from collections.abc import Callable, Sequence
from pathlib import Path, PurePosixPath

from . import connection
from . import facts as facts_mod
from .spec import (
    NAME_RE,
    RESERVED_GATEWAY_PREFIX,
    Credential,
    Gateway,
    JobSpec,
    Vault,
    connection_settings,
    credential_settings,
    gateway_chain,
    group_ancestors,
    group_order,
    host_groups,
    resolve,
)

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

# Ansible's ssh executable in the EE. Python, as every EE has it for Ansible.
SSH_WRAPPER = f"""#!/usr/bin/env python3
# Glodrik: ask the connection broker for the host's master connection, wait for it, then run ssh, which only
# reuses masters. --glodrik-groups= is ours and removed.
import json, os, shutil, socket, subprocess, sys

SSH = "/usr/bin/ssh" if os.path.exists("/usr/bin/ssh") else shutil.which("ssh") or "ssh"
args, groups = [], None
for a in sys.argv[1:]:
    if a.startswith("--glodrik-groups="):
        groups = [g for g in a.split("=", 1)[1].split(",") if g]
    else:
        args.append(a)
conf = {{}}
for line in subprocess.run([SSH, "-G", *args], capture_output=True, text=True).stdout.splitlines():
    key, _, value = line.partition(" ")
    conf.setdefault(key, value)
host = conf.get("host")
if host and not os.path.exists("{SHARED_ROOT}/m/" + host) and os.path.exists("{SHARED_ROOT}/broker.sock"):
    req = {{"host": host, "address": conf.get("hostname", host), "port": int(conf.get("port") or 22), "groups": groups}}
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(600)
            s.connect("{SHARED_ROOT}/broker.sock")
            s.sendall(json.dumps(req).encode() + b"\\n")
            answer = json.loads(s.makefile().readline() or "{{}}")
    except (OSError, ValueError) as e:
        answer = {{"error": "the connection broker didn't answer: %s" % e}}
    if not answer.get("ok"):
        print("glodrik: no connection to %s: %s" % (host, answer.get("error", "unknown")), file=sys.stderr)
        sys.exit(255)
os.execv(SSH, [SSH, *args])
"""

# Glodrik's become plugins: Ansible's sudo and
# su, which ask the broker for the host's become password when the task has none of its own. Short names in
# a configured plugin path win over the built-in ones for become_method sudo and su. Their options are
# Ansible's (read from Ansible's own plugin at load time, so any ansible-core works) plus the host's name,
# address, port and groups, as the ssh wrapper sends them.
BECOME_PLUGIN = f"""# Glodrik's {{name}} become plugin: Ansible's, with the become password from Glodrik's connection broker.
from __future__ import annotations

import importlib.util
import json
import os
import socket

import yaml

import ansible.plugins.become

# Ansible loads this file as ansible.plugins.become.{{name}}, in place of its own: load that from its file.
_spec = importlib.util.spec_from_file_location(
    "glodrik_builtin_become_{{name}}", os.path.join(os.path.dirname(ansible.plugins.become.__file__), "{{name}}.py"))
_builtin = importlib.util.module_from_spec(_spec)
_spec.loader.exec_module(_builtin)
_Base = _builtin.BecomeModule

_doc = yaml.safe_load(_builtin.DOCUMENTATION)
_doc["options"].update({{{{
    "glodrik_host": {{{{"description": "The host's inventory name.", "vars": [{{{{"name": "inventory_hostname"}}}}]}}}},
    "glodrik_address": {{{{"description": "Its ansible_host, for hosts added at run time.", "vars": [{{{{"name": "ansible_host"}}}}]}}}},
    "glodrik_port": {{{{"description": "Its port.", "type": "int", "vars": [{{{{"name": "ansible_port"}}}}]}}}},
    "glodrik_groups": {{{{"description": "Its groups.", "type": "list", "vars": [{{{{"name": "group_names"}}}}]}}}},
}}}})
DOCUMENTATION = yaml.safe_dump(_doc)


def _become_password(host, address, port, groups):
    # ssh names the host (and its master) by ansible_host if set, like the wrapper's request.
    name = address or host
    req = {{{{"host": name, "address": name, "port": port or 22, "groups": groups or [], "become": True}}}}
    try:
        with socket.socket(socket.AF_UNIX) as s:
            s.settimeout(600)
            s.connect("{SHARED_ROOT}/broker.sock")
            s.sendall(json.dumps(req).encode() + b"\\n")
            answer = json.loads(s.makefile().readline() or "{{{{}}}}")
    except (OSError, ValueError):
        return None
    return answer.get("become_password") if answer.get("ok") else None


class BecomeModule(_Base):
    name = "{{name}}"

    def build_become_command(self, cmd, shell):
        if cmd and not self.get_option("become_pass"):
            password = _become_password(self.get_option("glodrik_host"), self.get_option("glodrik_address"),
                                        self.get_option("glodrik_port"), self.get_option("glodrik_groups"))
            if password:
                self.set_option("become_pass", password)
        return super().build_become_command(cmd, shell)
"""  # noqa: E501
BECOME_METHODS = ("sudo", "su")

# The same for Windows' runas. A name of its own: Ansible's Windows code insists on its own runas class, which a plugin
# in its place couldn't extend. Ansible asks for the password at several places, so it's answered where they all ask.
RUNAS = "glodrik_runas"
RUNAS_PLUGIN = BECOME_PLUGIN[: BECOME_PLUGIN.index("# Ansible loads this file")].format(name="runas") + (
    """
import ansible.plugins.become.runas as _builtin
_Base = _builtin.BecomeModule
"""
    + BECOME_PLUGIN[BECOME_PLUGIN.index("\n_doc =") : BECOME_PLUGIN.index("\nclass BecomeModule")].format(name="runas")
    + """
class BecomeModule(_Base):
    name = "runas"

    def get_option(self, option, *args, **kwargs):
        value = super().get_option(option, *args, **kwargs)
        if option == "become_pass" and not value:
            value = _become_password(*(super(BecomeModule, self).get_option(o) for o in (
                "glodrik_host", "glodrik_address", "glodrik_port", "glodrik_groups")))
        return value
"""
)

EE_ENVVARS = {
    # Ansible's own ControlPersist and ControlPath must not apply: ssh only
    # reuses the broker's masters. Without ControlPersist Ansible adds no
    # ControlPath of its own.
    "ANSIBLE_SSH_ARGS": f"-o ControlMaster=no -o ControlPath={SHARED_ROOT}/m/%n",
    # reset_connection stops a master; the broker reopens it and these
    # retries (0s, 1s, 3s backoff) wait for it.
    "ANSIBLE_SSH_RETRIES": "3",
    "ANSIBLE_BECOME_PLUGINS": f"{EE_ROOT}/plugins/become",
}


def uses_winrm(spec: JobSpec) -> bool:
    """Whether the job can meet a WinRM host, so the broker has to run its relay."""
    return (
        any(connection.is_winrm(credential_settings(c)) for c in spec.credentials.values())
        or any(
            connection.is_winrm(connection.from_vars(v))
            for v in (spec.inventory_vars, *(g.vars for g in spec.groups.values()))
        )
        or any(connection.is_winrm(connection.from_vars(h.vars)) for h in spec.hosts.values())
    )


def _windows_vars(variables: dict) -> dict:
    """Windows only has runas: Glodrik's, unless the variables name a method of their own."""
    method = str(variables.get("ansible_become_method", "runas")).removeprefix("ansible.builtin.")
    return {"ansible_become_method": RUNAS} if method == "runas" else {}


def _added_host_vars(variables: dict, cred: Credential | None) -> dict:
    """What a group (or the inventory) needs for hosts the playbook adds: the connection its credential stands for."""
    own, from_cred = connection.from_vars(variables), credential_settings(cred)
    out = {}
    if connection.is_windows(from_cred):
        if "connection" not in own:
            out["ansible_connection"] = from_cred["connection"]
        if "shell_type" not in own and from_cred["connection"] == "ssh":
            out["ansible_shell_type"] = from_cred["shell_type"]
    if connection.is_windows({**from_cred, **own}):
        out |= _windows_vars(variables)
    return out


def _host_vars(spec: JobSpec, name: str) -> dict:
    """A host's variables in the EE. With any Windows in the inventory, each host says how it's connected to."""
    own, settings = spec.hosts[name].vars, connection_settings(spec, name)
    out = connection.without_connection(own)
    if connection.invalid({k: v for k, v in settings.items() if k == "connection"}):
        return out
    method = settings.get("connection")
    if method is not None:
        out["ansible_connection"] = method
    else:
        out["ansible_connection"] = "ssh"
    if connection.is_winrm(settings):
        out |= connection.relay_vars(f"{name}/wsman")
        if method == "psrp" and settings.get("auth") == "credssp" and connection.is_http(settings):
            out["ansible_psrp_max_envelope_size"] = connection.CREDSSP_HTTP_ENVELOPE
    elif "shell_type" in settings:
        out["ansible_shell_type"] = settings["shell_type"]
    if connection.is_windows(settings):
        merged = connection.merge(spec.inventory_vars, *[g.vars for g in host_groups(spec, name)], own)
        out |= _windows_vars(merged)
    return out


def inventory(spec: JobSpec) -> dict:
    """The EE's inventory, without secrets: become passwords come from the broker through Glodrik's become
    plugins. Every host's ssh is Glodrik's wrapper, told the host's groups (for hosts added at run time); WinRM hosts'
    plugins talk to the broker's relay."""
    winrm = uses_winrm(spec)
    windows = winrm or any(c.platform == "windows" for c in spec.credentials.values())
    hosts = {name: _host_vars(spec, name) if windows else dict(spec.hosts[name].vars) for name in sorted(spec.hosts)}

    groups = {}
    for name in sorted(spec.groups):
        g = spec.groups[name]
        gvars = dict(g.vars)
        if windows:
            cred = spec.credentials[g.credential] if g.credential else None
            gvars = connection.without_connection(gvars) | _added_host_vars(g.vars, cred)
        if g.priority is not None:
            gvars["ansible_group_priority"] = g.priority
        groups[name] = {
            "hosts": {h: None for h in g.hosts},
            "children": {c: None for c in g.children},
            "vars": gvars,
        }

    common = dict(spec.inventory_vars)
    if windows:
        default = spec.credentials[spec.default_credential] if spec.default_credential else None
        common = connection.without_connection(common) | _added_host_vars(common, default)
    if winrm and spec.scope == "inventory":
        common |= connection.relay_vars(connection.RUNTIME_PATH)
    return {
        "all": {
            "vars": {
                **common,
                "ansible_ssh_common_args": f"-F {EE_ROOT}/ssh/config",
                "ansible_ssh_executable": f"{EE_ROOT}/bin/glodrik-ssh",
                "ansible_ssh_extra_args": "--glodrik-groups={{ group_names | join(',') }}",
            },
            "hosts": hosts,
            "children": groups,
        }
    }


def render_ee(spec: JobSpec, eedir: Path, fill_project: Callable[[Path], None] | None = None) -> None:
    """EE directory without SSH keys, SSH passwords or become passwords.

    fill_project(dest) provides a git project's commit; a local project is copied."""
    eedir.mkdir(mode=0o700)
    for sub in ("inventory", "ssh", "env", "bin", "plugins", "plugins/become"):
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
    _write(eedir / "bin" / "glodrik-ssh", SSH_WRAPPER, 0o700)
    for method in BECOME_METHODS:
        _write(eedir / "plugins" / "become" / f"{method}.py", BECOME_PLUGIN.format(name=method))
    _write(eedir / "plugins" / "become" / f"{RUNAS}.py", RUNAS_PLUGIN)
    _write(eedir / "env" / "extravars", json.dumps({**spec.extra_vars, **spec.secret_vars}))
    # Application credentials' files, and their variables (Glodrik's own can't be among them: spec.RESERVED_ENV_RE).
    if spec.files:
        (eedir / "secrets").mkdir(mode=0o700)
        for name, content in spec.files.items():
            _write(eedir / "secrets" / f"file-{name}", content)
    app_env = {**spec.environment, **{name: f"{EE_ROOT}/secrets/file-{name}" for name in spec.files}}
    cache_env = {}
    if spec.fact_cache is not None:
        facts_mod.write(eedir, spec.job_id, spec.fact_cache)
        cache_env = facts_mod.env(spec.fact_cache)
    _write(
        eedir / "env" / "envvars",
        json.dumps(
            {
                **app_env,
                **EE_ENVVARS,
                **cache_env,
                **content_paths(eedir / "project", spec.roles_path, spec.collections_path),
                **INSTALLER_ENV.get(spec.built_in or "", {}),
                **callbacks_env(eedir / "project"),
            }
        ),
    )
    write_vaults(eedir, spec.vaults)
    if args := [*vault_args(spec.vaults), *spec.options.args()]:
        _write(eedir / "env" / "cmdline", shlex.join(args))  # ansible-runner splits it as a shell would


def write_vaults(eedir: Path, vaults: list[Vault]) -> None:
    """The vault passwords as files in the EE directory, mode 0600: a playbook job's and an inventory sync's."""
    if vaults:
        (eedir / "vault").mkdir(mode=0o700)
        for i, v in enumerate(vaults):
            _write(eedir / "vault" / str(i), v.password)


def vault_args(vaults: list[Vault]) -> list[str]:
    """--vault-id for each vault password, as files in the EE (write_vaults; their ids are names, no quoting)."""
    return [a for i, v in enumerate(vaults) for a in ("--vault-id", f"{v.id}@{EE_ROOT}/vault/{i}")]


# Glodrik's own callback for runs elsewhere (the glodrik.report collection) must
# never report a job Glodrik runs itself: a project's ansible.cfg may turn it on for its users' own runs.
# GLODRIK_JOB tells the plugin it's inside a job (it then stays quiet), and callbacks_env takes it out of the
# callbacks the project's ansible.cfg enables, so an EE without the collection doesn't warn about it either.
REPORT_CALLBACK = "glodrik.report."
IN_A_JOB = {"GLODRIK_JOB": "1"}
NO_CALLBACKS = "ansible.builtin.minimal"


def callbacks_env(project: Path) -> dict[str, str]:
    """The marker, and ANSIBLE_CALLBACKS_ENABLED without Glodrik's report callback if the project's ansible.cfg
    (the one ansible-playbook reads: it runs in the project's directory) enables it; the environment wins over
    ansible.cfg, so the project's other callbacks stay as they are."""
    env = dict(IN_A_JOB)
    cfg = configparser.ConfigParser(interpolation=None, strict=False, inline_comment_prefixes=(";", "#"))
    try:
        cfg.read(project / "ansible.cfg", encoding="utf-8")
    except configparser.Error, OSError, UnicodeDecodeError:
        return env
    for key in ("callbacks_enabled", "callback_whitelist"):  # the latter: its name before ansible-core 2.15
        raw = cfg.get("defaults", key, fallback=None)
        if raw is None:
            continue
        names = [n.strip() for n in raw.replace("\n", ",").split(",") if n.strip()]
        kept = [n for n in names if not n.startswith(REPORT_CALLBACK)]
        if kept != names:
            # An empty list fails in ansible-core ("A non-empty plugin name is required"); a stdout callback
            # other than the one in use (ansible-runner's) is skipped without a word, so it stands in for none.
            env["ANSIBLE_CALLBACKS_ENABLED"] = ",".join(kept) or NO_CALLBACKS
        break
    return env


# Collections and roles a sync installed from the project's requirements files (the content commit),
# first, then the default places, where the EE has its own.
CONTENT_DIR = ".glodrik"
DEFAULT_COLLECTIONS = "~/.ansible/collections:/usr/share/ansible/collections"
DEFAULT_ROLES = "~/.ansible/roles:/usr/share/ansible/roles:/etc/ansible/roles"


# An update of Glodrik runs the installer in the EE (the API's updates.py) with what its ansible.cfg sets there: the
# collections it is tested with, and pipelining, without which its tasks as the unprivileged user need temporary files.
INSTALLER = "/usr/share/glodrik/installer"
INSTALLER_ENV = {
    "update_glodrik": {
        "ANSIBLE_COLLECTIONS_PATH": f"{INSTALLER}/collections:/usr/share/ansible/collections",
        "ANSIBLE_PIPELINING": "True",
    }
}


def content_paths(project: Path, roles: Sequence[str] = (), collections: Sequence[str] = ()) -> dict[str, str]:
    """Ansible's paths: the project's directories a test run names, what its requirements files installed, then the
    default places. None without the first two: Ansible's defaults and the project's ansible.cfg count."""
    env = {}
    root = PurePosixPath(EE_ROOT, "project")
    for kind, name, own, default in (
        ("collections", "ANSIBLE_COLLECTIONS_PATH", collections, DEFAULT_COLLECTIONS),
        ("roles", "ANSIBLE_ROLES_PATH", roles, DEFAULT_ROLES),
    ):
        installed = [f"{CONTENT_DIR}/{kind}"] if (project / CONTENT_DIR / kind).is_dir() else []
        if dirs := [*own, *installed]:
            env[name] = ":".join([*(str(root / d) for d in dirs), default])
    return env


# --- broker ------------------------------------------------------------------


def _key_path(cred_name: str) -> str:
    return f"{BROKER_ROOT}/ssh/keys/{cred_name}"


def gateways_in_use(spec: JobSpec, scope: set[str]) -> list[Gateway]:
    """The gateways the hosts in scope go through, and with the inventory scope also those of every group
    (hosts added at run time go through their groups' gateways), with the gateways they're reached through."""
    starts = [resolve(spec, host)[1] for host in sorted(scope)]
    if spec.scope == "inventory":
        starts += [spec.gateways[g.gateway] for g in spec.groups.values() if g.gateway]
    seen: dict[str, Gateway] = {}
    for gw in starts:
        for g in gateway_chain(spec, gw):
            seen[g.name] = g
    return [seen[n] for n in sorted(seen)]


def gateway_destinations(spec: JobSpec, scope: set[str]) -> list[str]:
    """host:port pairs the job's gateway certificate must allow."""
    dests: set[str] = set()

    def controllers(settings: dict) -> None:  # Kerberos asks them for tickets the same way
        dests.update(f"{dc}:{connection.KDC_PORT}" for dc in settings.get("domain_controllers", []))

    for host in scope:
        h = spec.hosts[host]
        _, gw = resolve(spec, host)
        if gw is not None:
            settings = connection_settings(spec, host)
            dests.add(f"{h.address}:{connection.port(settings)}")
            controllers(settings)
    if spec.scope == "inventory" and any(g.gateway for g in spec.groups.values()):
        for name in runtime_credentials(spec):
            controllers(credential_settings(spec.credentials[name]))
    for g in gateways_in_use(spec, scope):
        if g.gateway:  # an inner gateway is a destination of the outer one
            dests.add(f"{g.address}:{g.port}")
    return sorted(dests)


def _user_option(cred: Credential) -> str:
    if NAME_RE.match(cred.username):
        return f"User {cred.username}"
    user = cred.username.replace("\\", "\\\\")  # DOMAIN\\user: a backslash escapes in ssh's quotes
    return f'User "{user}"'


def _login_options(cred: Credential) -> list[str]:
    """ssh options for logging in with a credential (its password goes through askpass)."""
    out = [_user_option(cred)]
    if cred.ssh_private_key:
        out.append(f"IdentityFile {_key_path(cred.name)}")
    if cred.password:
        out.append(
            "PreferredAuthentications publickey,password,keyboard-interactive"
            if cred.ssh_private_key
            else "PreferredAuthentications password,keyboard-interactive"
        )
    else:
        out += ["PasswordAuthentication no", "KbdInteractiveAuthentication no"]
    return out


def broker_ssh_config(spec: JobSpec, scope: set[str]) -> str:
    lines: list[str] = []

    def proxy(gw: Gateway | None) -> None:
        if gw is not None:
            # setsid: the proxy must not share a session with anything that
            # could hang up on it (see the credential proof findings).
            lines.append(f"  ProxyCommand setsid ssh -F {BROKER_ROOT}/ssh/config -W '[%h]:%p' {gateway_alias(gw)}")

    for name in sorted(scope):
        h = spec.hosts[name]
        cred, gw = resolve(spec, name)
        settings = connection_settings(spec, name)
        if connection.is_winrm(settings):
            continue
        lines += [f"Host {name}", f"  HostName {h.address}", f"  Port {connection.port(settings)}"]
        if cred is not None:
            lines += [f"  {opt}" for opt in _login_options(cred)]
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


def winrm_login(cred: Credential) -> dict:
    """What the broker's relay logs in with (its password: the entry's password_file)."""
    files = {"certificate_file": cred.client_certificate, "ca_file": cred.certificates}
    return {
        "username": cred.username,
        **{key: f"{BROKER_ROOT}/pw/{cred.name}.{key}" for key, content in files.items() if content},
    }


def runtime_credentials(spec: JobSpec) -> list[str]:
    """Those a host added at run time may get: its groups' or the job's default."""
    return sorted({c for c in (spec.default_credential, *(g.credential for g in spec.groups.values())) if c})


def runtime_config(spec: JobSpec) -> dict:
    """How the broker resolves a host added at run time: the groups (each with its place in Ansible's merge
    order, its ancestors, credential and gateway), and the credentials they and the job's default use."""
    order, ancestors = group_order(spec), group_ancestors(spec)
    winrm = uses_winrm(spec)
    groups = {
        name: {
            "order": list(order[name]),
            "ancestors": ancestors[name],
            "credential": g.credential,
            "gateway": g.gateway,
            **({"connection": connection.from_vars(g.vars)} if winrm else {}),
        }
        for name, g in spec.groups.items()
    }
    creds = {}
    for name in runtime_credentials(spec):
        c = spec.credentials[name]
        creds[name] = {
            "options": [o.replace(" ", "=", 1) for o in _login_options(c) if not o.startswith('User "')],
            # ssh refuses such a user (DOMAIN\\user) on its command line, not in a file.
            **({} if NAME_RE.match(c.username) else {"ssh_config": f"{BROKER_ROOT}/ssh/login-{name}"}),
            **({"password_file": f"{BROKER_ROOT}/pw/{name}"} if c.password else {}),
            **({"become_file": f"{BROKER_ROOT}/pw/{name}.become"} if c.become_password else {}),
            **({"winrm": winrm_login(c), "connection": credential_settings(c)} if winrm else {}),
        }
    gateways = {g.name: gateway_alias(g) for g in spec.gateways.values()}
    return {
        "groups": groups,
        "credentials": creds,
        "default_credential": spec.default_credential,
        **({"connection": connection.from_vars(spec.inventory_vars)} if winrm else {}),
        "reserved_prefixes": [RESERVED_GATEWAY_PREFIX],
        "gateways": gateways,
        # A host behind a gateway needs a certificate naming its address: the broker asks the worker for
        # it here (certreq/<n>.json), the worker has the API sign it (runtime/<n>-cert.pub).
        "cert_requests": f"{BROKER_ROOT}/certreq",
        "certificates": f"{BROKER_ROOT}/ssh/runtime",
    }


def unlock_key(key: Path, passphrase: str) -> bool:
    """Removes the key file's passphrase, as ssh in the broker has nobody to ask for it. False if it's the wrong
    one. ssh-keygen gets it through askpass: its arguments would show in the machine's process list."""
    askpass = key.with_name(".askpass")
    _write(askpass, "#!/bin/sh\nprintf '%s\\n' \"$GLODRIK_KEY_PASSPHRASE\"\n", 0o700)
    try:
        done = subprocess.run(
            ["ssh-keygen", "-q", "-p", "-N", "", "-f", str(key)],
            env={
                **os.environ,
                "SSH_ASKPASS": str(askpass),
                "SSH_ASKPASS_REQUIRE": "force",
                "GLODRIK_KEY_PASSPHRASE": passphrase,
            },
            stdin=subprocess.DEVNULL,
            capture_output=True,
        )
    finally:
        askpass.unlink()
    return done.returncode == 0


def render_broker(
    spec: JobSpec,
    brokerdir: Path,
    scope: set[str],
    prewarm: set[str] | None = None,
    warnings: list[str] | None = None,
) -> Path:
    """Broker directory with credentials for hosts in scope only, and with the inventory scope those hosts
    added at run time may get (their groups' and the job's default). prewarm: opened at once (default: all).
    A key its passphrase doesn't unlock is left out, with a warning: only the hosts that need it fail.

    Returns the path of the gateway public key, which still has to be signed.
    """
    brokerdir.mkdir(mode=0o700)
    for sub in ("ssh", "ssh/keys", "ssh/runtime", "pw", "log", "certreq"):
        (brokerdir / sub).mkdir(mode=0o700)

    written: set[str] = set()

    def store(cred: Credential) -> None:
        if cred.name in written:
            return
        if cred.ssh_private_key:
            key = cred.ssh_private_key
            path = brokerdir / "ssh" / "keys" / cred.name
            _write(path, key if key.endswith("\n") else key + "\n")
            if cred.ssh_key_passphrase and not unlock_key(path, cred.ssh_key_passphrase):
                path.unlink()
                if warnings is not None:
                    warnings.append(
                        f"Credential {cred.label or cred.name}: the key passphrase doesn't unlock its SSH key, "
                        "so the key isn't used."
                    )
        if cred.password:
            _write(brokerdir / "pw" / cred.name, cred.password)
        if cred.become_password:
            _write(brokerdir / "pw" / f"{cred.name}.become", cred.become_password)
        for kind, content in (("certificate_file", cred.client_certificate), ("ca_file", cred.certificates)):
            if content:
                _write(brokerdir / "pw" / f"{cred.name}.{kind}", content)
        written.add(cred.name)

    hosts: dict[str, dict] = {}
    for name in sorted(scope):
        cred, gw = resolve(spec, name)
        entry: dict = {"gateway": gw.name} if gw is not None else {}  # its id: the broker's figures name it
        if cred is not None:
            store(cred)
            if cred.password:
                entry["password_file"] = f"{BROKER_ROOT}/pw/{cred.name}"
            if cred.become_password:
                entry["become_file"] = f"{BROKER_ROOT}/pw/{cred.name}.become"
        settings = connection_settings(spec, name)
        if why := connection.invalid(settings):
            entry["error"] = why
        elif connection.is_winrm(settings):
            entry["winrm"] = {
                "address": spec.hosts[name].address,
                "connection": settings,
                **(winrm_login(cred) if cred is not None else {}),
            }
            if gw is not None:
                entry["gateway_alias"] = gateway_alias(gw)
        hosts[name] = entry

    runtime = None
    if spec.scope == "inventory":
        runtime = runtime_config(spec)
        for name, login in runtime["credentials"].items():
            store(spec.credentials[name])
            if "ssh_config" in login:
                _write(
                    brokerdir / "ssh" / f"login-{name}",
                    f"{_user_option(spec.credentials[name])}\nInclude {BROKER_ROOT}/ssh/config\n",
                )

    _write(brokerdir / "ssh" / "config", broker_ssh_config(spec, scope))
    _write(
        brokerdir / "broker.json",
        json.dumps(
            {
                "ssh_config": f"{BROKER_ROOT}/ssh/config",
                "scope": spec.scope,
                "hosts": hosts,
                "prewarm": sorted(scope if prewarm is None else prewarm & scope),
                "runtime": runtime,
                **({"winrm_port": connection.RELAY_PORT} if uses_winrm(spec) else {}),
                **({"check_winrm": True} if uses_winrm(spec) and spec.upload_sha256 is not None else {}),
            },
            indent=2,
        ),
    )
    return brokerdir / "ssh" / "gateway.pub"
