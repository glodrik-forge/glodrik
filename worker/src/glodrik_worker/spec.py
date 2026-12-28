# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Job spec v1: the contract between the API and the worker.

The spec arrives as JSON. This module validates it and works out, for each
host, which credential and gateway apply. Rendering files is in jobdir.py.

Resolution follows Ansible's own group merge order, so a credential or
gateway set on groups wins the same way a group variable would:

    groups sorted by (depth, priority, name), later wins; the host itself wins last.

A host that gets no gateway that way gets the inventory's. Gateway groups never reach
the worker: the API names the member it picked for the job.
"""

from __future__ import annotations

import base64
import re
from dataclasses import dataclass, field, fields
from datetime import datetime
from importlib import resources
from typing import Any

from . import connection
from .mask import check_pattern

SPEC_VERSION = 1
# The templates of Glodrik's with their playbooks in built_in/<name>/ (the API's commands.py).
BUILT_IN = ("run_commands", "update_glodrik")

# Names end up in SSH config Host lines, file names and inventory keys.
NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
# Hosts: FQDNs as inventory sources report them. Groups: "-" as in NetBox's slugs; Ansible allows it.
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,252}$")
GROUP_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,254}$")
# Addresses go into the SSH config verbatim.
ADDRESS_RE = re.compile(r"^[A-Za-z0-9.:_-]{1,253}$")

# Connection settings Glodrik controls. Allowing them in user variables would
# bypass the generated SSH config or leak around the credential store.
RESERVED_VARS = frozenset(
    {
        "ansible_host",
        "ansible_ssh_host",
        "ansible_port",
        "ansible_ssh_port",
        "ansible_user",
        "ansible_ssh_user",
        "ansible_remote_user",
        "ansible_password",
        "ansible_ssh_pass",
        "ansible_ssh_password",
        "ansible_private_key_file",
        "ansible_ssh_private_key_file",
        "ansible_ssh_common_args",
        "ansible_ssh_args",
        "ansible_ssh_extra_args",
        "ansible_sftp_extra_args",
        "ansible_scp_extra_args",
        "ansible_ssh_executable",
        "ansible_connection",
        "ansible_become_password",
        "ansible_become_pass",
        "ansible_sudo_pass",
        # The WinRM plugins' own names for the login and the way to the host. The login comes from the credential,
        # with its client certificate and CAs; the way is the broker's relay.
        "ansible_psrp_host",
        "ansible_psrp_user",
        "ansible_psrp_ca_cert",
        "ansible_psrp_cert_trust_path",
        "ansible_psrp_certificate_key_password",
        "ansible_psrp_certificate_key_pem",
        "ansible_psrp_certificate_pem",
        "ansible_winrm_host",
        "ansible_winrm_user",
        "ansible_winrm_pass",
        "ansible_winrm_password",
        "ansible_winrm_ca_trust_path",
        "ansible_winrm_cert_key_pem",
        "ansible_winrm_cert_pem",
        "ansible_runas_pass",
        "ansible_group_priority",  # set through the group's "priority" field
    }
)

# The values such a setting may still have: a job's variables only local (it runs in the EE, which holds no
# credentials); an inventory's, with its groups and hosts, how the host is connected to (connection.py), and a group or
# inventory its hosts' port (a host has a field for it). Same as glodrik-api's schemas.py.
PORT_VARS = frozenset({"ansible_port", "ansible_ssh_port"})


def managed(v: dict[str, Any], of: str = "job") -> list[str]:
    """The variables in v that Glodrik sets itself, for a "job" (its extra variables), an "inventory" (or a group) or a
    "host"."""

    def allowed(k: str) -> bool:
        if k == "ansible_connection":
            value = str(connection.bare(v[k])).removeprefix("ansible.builtin.")
            return value == "local" or (of != "job" and value in connection.CONNECTIONS)
        return of == "inventory" and k in PORT_VARS

    names = {k for k in RESERVED_VARS & v.keys() if not allowed(k)}
    if of == "job":
        names |= {k for k in v if connection.PLUGIN_VAR.match(k) and k not in connection.EE_KEEPS}
    return sorted(names)


RESERVED_GATEWAY_PREFIX = "glodrik-gw-"


class SpecError(ValueError):
    pass


# Characters that make a delegate entry an Ansible host pattern rather than a host or group name.
PATTERN_CHARS = frozenset("*?[]~!&:")
IMPLICIT = {"all", "ungrouped", "localhost"}


@dataclass(frozen=True)
class Credential:
    name: str
    username: str
    ssh_private_key: str | None = None
    password: str | None = None
    become_password: str | None = None
    ssh_key_passphrase: str | None = None
    label: str | None = None  # its name in Glodrik, for messages (name is its id)
    client_certificate: str | None = None  # WinRM: the certificate and its key, PEM
    certificates: str | None = None  # WinRM: the CAs the hosts' certificates come from, PEM; not secret
    platform: str = "unix"
    connection: dict = field(default_factory=dict)  # connection.CREDENTIAL_KEYS

    def secrets(self) -> list[str]:
        return [
            s
            for s in (
                self.ssh_private_key,
                self.password,
                self.become_password,
                self.ssh_key_passphrase,
                self.client_certificate,
            )
            if s
        ]


@dataclass(frozen=True)
class Gateway:
    """A Glodrik gateway. The broker logs in with a per-job certificate."""

    name: str
    address: str
    port: int
    gateway: str | None  # reached through another gateway
    label: str | None = None  # its name, for messages (name is its id)


@dataclass
class Host:
    name: str
    address: str
    port: int | None  # None: its groups', its credential's or its connection's default
    vars: dict
    credential: str | None = None
    gateway: str | None = None
    # Where a credential or gateway from an inventory source comes from ("source <name>", "default of source
    # <name>"), for the variable preview; None: set on the host by hand.
    credential_from: str | None = None
    gateway_from: str | None = None


@dataclass
class Group:
    name: str
    hosts: list[str]
    children: list[str]
    vars: dict
    priority: int | None
    credential: str | None
    gateway: str | None
    credential_from: str | None = None
    gateway_from: str | None = None


@dataclass(frozen=True)
class Registry:
    """The registry login an execution environment's image is pulled with (images.py)."""

    host: str
    username: str
    password: str

    def auth(self) -> dict:
        """The login as an entry of a container auth file's "auths" (podman's --authfile, a Kubernetes pull
        secret)."""
        return {self.host: {"auth": base64.b64encode(f"{self.username}:{self.password}".encode()).decode()}}


@dataclass(frozen=True)
class Vault:
    """An Ansible Vault password with its vault ID ("default" without one): one --vault-id for Ansible."""

    id: str
    password: str


@dataclass(frozen=True)
class RunOptions:
    """ansible-playbook's options a job runs with (the API's models.RUN_OPTIONS); empty, false or 0: Ansible's
    default."""

    job_tags: str = ""
    skip_tags: str = ""
    check_mode: bool = False
    diff_mode: bool = False
    verbosity: int = 0
    forks: int = 0
    start_at_task: str = ""
    force_handlers: bool = False
    become: bool = False

    def args(self) -> list[str]:
        """Their ansible-playbook arguments."""
        return [
            *(["--tags", self.job_tags] if self.job_tags else []),
            *(["--skip-tags", self.skip_tags] if self.skip_tags else []),
            *(["--check"] if self.check_mode else []),
            *(["--diff"] if self.diff_mode else []),
            *([f"-{'v' * self.verbosity}"] if self.verbosity else []),
            *(["--forks", str(self.forks)] if self.forks else []),
            *(["--start-at-task", self.start_at_task] if self.start_at_task else []),
            *(["--force-handlers"] if self.force_handlers else []),
            *(["--become"] if self.become else []),
        ]


@dataclass(frozen=True)
class FactCache:
    """The fact cache of a template that has it on (the API's facts.py): Ansible's jsonfile cache, filled with the
    hosts' stored facts before the playbook and read back after it (facts.py). timeout: seconds after which Ansible
    leaves a host's facts out (0: never); facts: {host: facts}; gathered: {host: when they were gathered, epoch}."""

    timeout: int = 0
    facts: dict[str, dict] = field(default_factory=dict)
    gathered: dict[str, float] = field(default_factory=dict)


@dataclass
class JobSpec:
    """A playbook job. The project is a local directory (project_dir), a git project's commit
    (project_id and project_revision, see projects.py) or a test run's uploaded copy (upload_sha256)."""

    job_id: str
    ee_image: str
    project_dir: str | None
    playbook: str
    limit: str | None
    credentials: dict[str, Credential]
    gateways: dict[str, Gateway]
    hosts: dict[str, Host]
    groups: dict[str, Group]
    # The inventory's own variables, for "all" (inventory sources' group_vars/all).
    inventory_vars: dict = field(default_factory=dict)
    built_in: str | None = None  # a template of Glodrik's (BUILT_IN); project_dir is its directory then
    # For hosts that get no gateway from their host or groups.
    inventory_gateway: str | None = None
    inventory_gateway_from: str | None = None  # "source <name>" when a source's "all" variables set it
    delegate_hosts: list[str] = field(default_factory=list)
    extra_vars: dict = field(default_factory=dict)
    # Secret survey answers: extra variables too, and masked in the output like credentials' secrets.
    secret_vars: dict = field(default_factory=dict)
    # Other values the output never shows: the hosts' tokens for host requests, which are in their variables.
    masked: list[str] = field(default_factory=list)
    # Ansible Vault passwords; they and what they decrypt are masked in the output.
    vaults: list[Vault] = field(default_factory=list)
    # Application credentials: variables, and files whose path a variable names, in the playbook's environment;
    # masked in the output.
    environment: dict[str, str] = field(default_factory=dict)
    environment_public: list[str] = field(default_factory=list)  # those that aren't masked
    files: dict[str, str] = field(default_factory=dict)
    # How the image gets here: "missing", "always" or "never" (a spec
    # without one: never, as before execution environments were objects), with its registry's login.
    ee_pull: str = "never"
    ee_registry: Registry | None = None
    project_id: str | None = None
    project_revision: str | None = None
    project_submodules: list[Submodule] = field(default_factory=list)
    project_lfs: bool = False
    # Where to copy the project's clone from if this worker lacks the commit (see projects.pull).
    project_source: str | None = None
    # The sync's content commit (project_revision plus installed collections and roles), extracted instead.
    project_content_revision: str | None = None
    timeout: int = 0  # seconds from the start; 0: none
    options: RunOptions = field(default_factory=RunOptions)
    mask_patterns: list[str] = field(default_factory=list)  # the admins' own, besides mask.DETECTORS
    # A test run's working copy (the CLI's upload), fetched from the API instead of a project.
    upload_sha256: str | None = None
    upload_size: int | None = None
    # A test run's requirements files, installed before it runs (requirements.py), from the organization's servers.
    install_requirements: bool = False
    galaxy: list[GalaxyServer] = field(default_factory=list)
    # A test run's directories in its copy, first on Ansible's paths (jobdir.content_paths).
    roles_path: list[str] = field(default_factory=list)
    collections_path: list[str] = field(default_factory=list)
    # For hosts that get no credential from their host or groups: glodrik_credential in an inventory source's "all"
    # variables, the template's, the team's or the organization's default (default_credential_from says which).
    default_credential: str | None = None
    default_credential_from: str | None = None
    # "inventory": every host of the inventory and hosts added at run time, connected on demand; "strict":
    # only the hosts the plays match after the limit and the declared delegates.
    scope: str = "inventory"
    fact_cache: FactCache | None = None  # None: the template doesn't use it

    def secrets(self) -> list[str]:
        return (
            [s for c in self.credentials.values() for s in c.secrets()]
            + list(self.secret_vars.values())
            + self.masked
            + [v.password for v in self.vaults]
            + ([self.ee_registry.password] if self.ee_registry else [])
            + [v for k, v in self.environment.items() if k not in self.environment_public]
            + list(self.files.values())
            + [g.token for g in self.galaxy if g.token]
        )


@dataclass(frozen=True)
class Submodule:
    """A submodule as synced: its path in the repository, its commit, and its clone in the worker's clone
    of the repository (module, relative to its .git directory: modules/<name>[/modules/<name>...])."""

    path: str
    commit: str
    module: str


@dataclass(frozen=True)
class GalaxyServer:
    """A Galaxy or Automation Hub server from the organization's list, in order."""

    url: str
    auth_url: str | None = None
    token: str | None = None


@dataclass(frozen=True)
class Proxy:
    """The sync's HTTP(S) proxy, with the login of the project's proxy credential."""

    url: str
    username: str | None = None
    password: str | None = None


@dataclass(frozen=True)
class ScmCredential:
    """A source control credential: password or token for HTTPS, or an SSH key."""

    username: str | None = None
    password: str | None = None
    ssh_private_key: str | None = None
    ssh_key_passphrase: str | None = None

    def secrets(self) -> list[str]:
        return [s for s in (self.password, self.ssh_private_key, self.ssh_key_passphrase) if s]


@dataclass
class SyncSpec:
    """A project sync (kind "project_sync")."""

    job_id: str
    project_id: str
    url: str
    branch: str | None
    credential: ScmCredential | None
    track_submodules: bool = False
    lfs: bool = False
    proxy: Proxy | None = None
    ca_certificates: str | None = None
    skip_tls_verify: bool = False  # git doesn't check the server's certificate
    proxy_direct: bool = False  # no proxy at all, not even the one the worker host passes into containers
    timeout: int = 0  # seconds; 0: none
    mask_patterns: list[str] = field(default_factory=list)  # the admins' own, besides mask.DETECTORS
    install_requirements: bool = False
    galaxy: list[GalaxyServer] = field(default_factory=list)

    def secrets(self) -> list[str]:
        out = self.credential.secrets() if self.credential else []
        if self.proxy is not None and self.proxy.password:
            out.append(self.proxy.password)
        out += [g.token for g in self.galaxy if g.token]
        return out


@dataclass
class InventorySyncSpec:
    """An inventory source's sync (kind "inventory_sync"): ansible-inventory
    on path in the project's commit (or a local project's directory), in ee_image (None: GLODRIK_MANAGEMENT_EE),
    with the source credentials' variables and files, the proxy and the extra CAs."""

    job_id: str
    ee_image: str | None
    path: str
    project_dir: str | None = None
    # A source without a project: its plugin's configuration, {name, content}; the project is just that file.
    source_file: dict[str, str] | None = None
    project_id: str | None = None
    project_revision: str | None = None
    project_submodules: list[Submodule] = field(default_factory=list)
    project_lfs: bool = False
    project_source: str | None = None
    project_content_revision: str | None = None
    environment: dict[str, str] = field(default_factory=dict)  # variables
    environment_public: list[str] = field(default_factory=list)  # those that aren't masked
    files: dict[str, str] = field(default_factory=dict)  # variable -> the file's content
    proxy: Proxy | None = None
    ca_certificates: str | None = None
    timeout: int = 0
    mask_patterns: list[str] = field(default_factory=list)  # the admins' own, besides mask.DETECTORS
    ee_pull: str = "never"  # for ee_image; Glodrik's management EE is never pulled
    ee_registry: Registry | None = None
    # Ansible Vault passwords for the source's vaulted files: one --vault-id each.
    vaults: list[Vault] = field(default_factory=list)
    limit: str | None = None  # ansible-inventory --limit
    verbosity: int = 0  # -v to -vvvvv

    def secrets(self) -> list[str]:
        out = [v for k, v in self.environment.items() if k not in self.environment_public]
        out += [*self.files.values(), *(v.password for v in self.vaults)]
        if self.proxy is not None and self.proxy.password:
            out.append(self.proxy.password)
        if self.ee_registry is not None:
            out.append(self.ee_registry.password)
        return out


@dataclass
class LibraryImportSpec:
    """The Library's import of a collection or role version (kind "library_import"):
    the tarball the worker fetches from the API, checked in the management EE without network."""

    job_id: str
    namespace: str
    name: str
    version: str
    sha256: str
    content: str = "collection"  # or role
    timeout: int = 0
    mask_patterns: list[str] = field(default_factory=list)

    def secrets(self) -> list[str]:
        return []


@dataclass
class LibrarySyncSpec:
    """A remote source's sync (kind "library_sync"): what to copy from a Galaxy server (kind "galaxy"),
    collections and roles, or the roles in a git repository (kind "git", git_credential the source control
    credential; roles {name, path}; the versions its tags, git_mode "tags", all or git_tag, or a branch's commits,
    git_mode "branch", git_branch or the default branch; git_seen what the last sync found at each version), with
    its filters, what the Library has already ({"ns.name": [versions]}, have_roles the same of roles) and what this
    source brought ({"ns.name": {version: requires_ansible}}, synced_roles the same of roles) and the icons of the
    namespaces the sync may set ({namespace: SHA-256 or None})."""

    job_id: str
    url: str
    collections: list[dict]
    kind: str = "galaxy"
    git_credential: ScmCredential | None = None
    roles: list[dict] = field(default_factory=list)
    git_mode: str = "tags"
    git_tag: str | None = None
    git_branch: str | None = None
    git_seen: dict[str, dict] = field(default_factory=dict)
    token: str | None = None
    auth_url: str | None = None
    proxy: Proxy | None = None
    ca_certificates: str | None = None
    skip_tls_verify: bool = False
    proxy_direct: bool = False
    version_regex: str | None = None
    latest_count: int | None = None
    ansible_version: str | None = None
    prereleases: bool = False
    dependencies: bool = True
    have: dict[str, list[str]] = field(default_factory=dict)
    have_roles: dict[str, list[str]] = field(default_factory=dict)
    synced: dict[str, dict[str, str | None]] = field(default_factory=dict)
    synced_roles: dict[str, dict[str, str | None]] = field(default_factory=dict)
    avatars: dict[str, str | None] = field(default_factory=dict)
    timeout: int = 0
    mask_patterns: list[str] = field(default_factory=list)

    def secrets(self) -> list[str]:
        out = [self.token] if self.token else []
        if self.git_credential is not None:
            out += self.git_credential.secrets()
        if self.proxy is not None and self.proxy.password:
            out.append(self.proxy.password)
        return out


# --- parsing -----------------------------------------------------------------


def _name(value, what: str, pattern: re.Pattern = NAME_RE) -> str:
    if not isinstance(value, str) or not pattern.match(value):
        raise SpecError(f"invalid {what} name: {value!r}")
    return value


PLATFORMS = ("unix", "windows")
# user, DOMAIN\\user or user@DOMAIN; it goes into the SSH config in quotes.
WINDOWS_USER_RE = re.compile(r'^[^\x00-\x1f"/:;|=,+*?<>\[\]]{1,255}$')


def _username(c: dict, platform: str, where: str) -> str:
    if platform == "unix":
        return _name(_str(c, "username", where), f"{where} username")
    username = c.get("username") or ""
    if not username and c.get("client_certificate"):
        return ""  # Windows maps the certificate to the user
    return _name(username, f"{where} username", WINDOWS_USER_RE)


def _label(d: dict, key: str) -> str | None:
    """A label for people (where a credential comes from): text, shortened; anything else is left out."""
    value = d.get(key)
    return value[:300] if isinstance(value, str) else None


def _optional_str(d: dict, key: str, where: str) -> str | None:
    return None if d.get(key) is None else _str(d, key, where)


def _content_dirs(d: dict, key: str) -> list[str]:
    dirs = d.get(key) or []
    if not isinstance(dirs, list) or not all(
        isinstance(p, str) and p and not p.startswith("/") and ".." not in p.split("/") and ":" not in p for p in dirs
    ):
        raise SpecError(f"spec: {key} is a list of relative paths inside the project")
    return dirs


def _str(d: dict, key: str, where: str) -> str:
    value = d.get(key)
    if value is None:
        raise SpecError(f"{where}: {key} is required")
    if not isinstance(value, str) or not value:
        raise SpecError(f"{where}: {key} must be a non-empty string")
    return value


def _port(d: dict, where: str) -> int:
    port = d.get("port")
    if not isinstance(port, int) or isinstance(port, bool) or not 1 <= port <= 65535:
        raise SpecError(f"{where}: invalid port {port!r}")
    return port


def _address(d: dict, where: str) -> str:
    addr = _str(d, "address", where)
    if not ADDRESS_RE.match(addr):
        raise SpecError(f"{where}: invalid address {addr!r}")
    return addr


def _vars(d: dict, where: str, of: str) -> dict:
    v = d.get("vars", {})
    if not isinstance(v, dict):
        raise SpecError(f"{where}: vars must be a mapping")
    reserved = managed(v, of)
    if reserved:
        raise SpecError(f"{where}: variables managed by Glodrik can't be set: {', '.join(reserved)}")
    return v


# git URLs: https, http, ssh, or scp-like user@host:path. Never an option ("-...") or another transport.
URL_RE = re.compile(r"^(https?://|ssh://|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:)[^\s]+$")
REF_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]{0,254}$")
SHA256_RE = re.compile(r"^[0-9a-f]{64}$")
UUID_RE = re.compile(r"^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$")
REVISION_RE = re.compile(r"^[0-9a-f]{40}([0-9a-f]{24})?$")
PROXY_URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$")
HTTP_URL_RE = re.compile(r"^https?://[^\s]{1,300}$")


def parse_any(data: dict) -> JobSpec | SyncSpec | InventorySyncSpec | LibraryImportSpec | LibrarySyncSpec:
    if isinstance(data, dict) and data.get("kind") == "project_sync":
        return parse_sync(data)
    if isinstance(data, dict) and data.get("kind") == "library_import":
        return parse_library_import(data)
    if isinstance(data, dict) and data.get("kind") == "library_sync":
        return parse_library_sync(data)
    if isinstance(data, dict) and data.get("kind") == "inventory_sync":
        return parse_inventory_sync(data)
    return parse(data)


# Variables a source credential may set: as the API allows them (schemas.ENV_NAME_RE, RESERVED_ENV_RE).
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
RESERVED_ENV_RE = re.compile(
    r"^(ANSIBLE_.*|PYTHON.*|LD_.*|PATH|HOME|USER|SHELL|TMPDIR|PWD|LANG|LC_.*|SSL_CERT_.*|REQUESTS_CA_BUNDLE"
    r"|CURL_CA_BUNDLE|(HTTPS?|NO|ALL)_PROXY|(https?|no|all)_proxy"
    r"|GLODRIK_(?!(URL|TOKEN|USERNAME|PASSWORD|VALIDATE_CERTS|CA_FILE)$).*)$"
)


def parse_environment(data: dict) -> tuple[dict[str, str], dict[str, str]]:
    """Credentials' variables and files (variable -> content): an inventory source's, a template's application
    credentials'."""
    environment: dict[str, str] = {}
    files: dict[str, str] = {}
    for key, target in (("environment", environment), ("files", files)):
        entries = data.get(key) or {}
        if not isinstance(entries, dict) or len(entries) > 200:
            raise SpecError(f"spec: {key} must be a mapping of at most 200 entries")
        for name, value in entries.items():
            if not isinstance(name, str) or not ENV_NAME_RE.match(name) or RESERVED_ENV_RE.match(name):
                raise SpecError(f"spec: {key}: variable {name!r} can't be set")
            if name in environment or name in files:
                raise SpecError(f"spec: variable {name} is set twice")
            if not isinstance(value, str):
                raise SpecError(f"spec: {key}: {name} must be a string")
            target[name] = value
    return environment, files


def parse_public(data: dict, environment: dict[str, str]) -> list[str]:
    """The credentials' variables that are no secrets (a server's address, a user name): not masked."""
    public = data.get("environment_public") or []
    if not isinstance(public, list) or any(n not in environment for n in public):
        raise SpecError("spec: environment_public names variables of environment")
    return public


SOURCE_FILE_RE = re.compile(r"^[a-z0-9_]{1,60}\.yml$")


def parse_source_file(data: dict) -> dict[str, str]:
    f = data["source_file"]
    if (
        not isinstance(f, dict)
        or not isinstance(f.get("name"), str)
        or not SOURCE_FILE_RE.match(f["name"])
        or not isinstance(f.get("content"), str)
        or len(f["content"]) > 1024 * 1024
        or f["name"] != data.get("path")
    ):
        raise SpecError("spec: source_file is {name, content}, its name the path")
    return {"name": f["name"], "content": f["content"]}


def _proxy(px, where: str) -> Proxy | None:
    if px is None:
        return None
    if not isinstance(px, dict):
        raise SpecError(f"{where}: must be an object")
    proxy = Proxy(
        url=_str(px, "url", where),
        username=_optional_str(px, "username", where),
        password=_optional_str(px, "password", where),
    )
    if not PROXY_URL_RE.match(proxy.url):
        raise SpecError(f"{where}: invalid URL {proxy.url!r}")
    if (proxy.username is None) != (proxy.password is None) or (proxy.username and ":" in proxy.username):
        raise SpecError(f"{where}: a login needs a username (without ':') and a password")
    return proxy


def _cas(data: dict, where: str) -> str | None:
    cas = _optional_str(data, "ca_certificates", where)
    if cas is not None and (len(cas) > 262144 or "-----BEGIN CERTIFICATE-----" not in cas):
        raise SpecError(f"{where}: ca_certificates must be PEM certificates")
    return cas


def relative_path(value, what: str) -> str:
    """A path inside the project: relative, without '..' or empty parts."""
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or value.startswith("/")
        or "\\" in value
        or "\0" in value
        or any(x in ("", "..") for x in value.split("/"))
    ):
        raise SpecError(f"{what}: invalid path {value!r}")
    return value


def parse_inventory_sync(data: dict) -> InventorySyncSpec:
    if data.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported spec version {data.get('version')!r}, expected {SPEC_VERSION}")
    job_id = _name(data.get("job_id"), "job_id")
    environment, files = parse_environment(data)
    project_dir = _optional_str(data, "project_dir", "spec")
    project: dict = {}
    if data.get("source_file") is not None:
        if project_dir is not None or data.get("project_id") is not None:
            raise SpecError("spec: source_file is for a source without a project")
        project = dict(source_file=parse_source_file(data))
    elif project_dir is None:
        project_id = _optional_str(data, "project_id", "spec")
        revision = _optional_str(data, "project_revision", "spec")
        if project_id is None or not UUID_RE.match(project_id):
            raise SpecError("spec: project_dir or a valid project_id is required")
        if revision is None or not REVISION_RE.match(revision):
            raise SpecError(f"spec: invalid project_revision {revision!r}")
        project = dict(
            project_id=project_id,
            project_revision=revision,
            project_submodules=parse_submodules(data.get("project_submodules") or [], "project_submodules"),
            project_lfs=_bool(data, "project_lfs", "spec"),
            project_source=project_source(data.get("project_source")),
            project_content_revision=_revision(data.get("project_content_revision")),
        )
    return InventorySyncSpec(
        job_id=job_id,
        ee_image=_optional_str(data, "ee_image", "spec"),
        path=relative_path(data.get("path"), "spec: path"),
        project_dir=project_dir,
        environment=environment,
        environment_public=parse_public(data, environment),
        files=files,
        proxy=_proxy(data.get("proxy"), "spec: proxy"),
        ca_certificates=_cas(data, "spec"),
        timeout=_timeout(data),
        mask_patterns=_mask_patterns(data),
        vaults=parse_vaults(data.get("vaults") or []),
        limit=_source_limit(data),
        verbosity=_verbosity(data),
        **_pull(data),
        **project,
    )


def _source_limit(data: dict) -> str | None:
    value = _optional_str(data, "limit", "spec")
    if value is not None and any(ord(c) < 32 or ord(c) == 127 for c in value):
        raise SpecError("spec: limit must be a string of one line")
    return value


def _verbosity(data: dict) -> int:
    value = data.get("verbosity", 0)
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 5:
        raise SpecError("spec: verbosity must be a number from 0 to 5")
    return value


def parse_sync(data: dict) -> SyncSpec:
    if data.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported spec version {data.get('version')!r}, expected {SPEC_VERSION}")
    job_id = _name(data.get("job_id"), "job_id")
    p = data.get("project")
    if not isinstance(p, dict):
        raise SpecError("project is required")
    project_id = _str(p, "id", "project")
    if not UUID_RE.match(project_id):
        raise SpecError(f"project: invalid id {project_id!r}")
    url = _str(p, "url", "project")
    if not URL_RE.match(url):
        raise SpecError(f"project: unsupported git URL {url!r}")
    branch = _optional_str(p, "branch", "project")
    if branch is not None and not REF_RE.match(branch):
        raise SpecError(f"project: invalid branch {branch!r}")
    cred = _scm_credential(p.get("credential"), "project credential")
    proxy = _proxy(p.get("proxy"), "project proxy")
    cas = _cas(p, "project")
    galaxy = _galaxy(p.get("galaxy"), "project")
    return SyncSpec(
        job_id=job_id,
        project_id=project_id,
        url=url,
        branch=branch,
        credential=cred,
        track_submodules=_bool(p, "track_submodules", "project"),
        lfs=_bool(p, "lfs", "project"),
        proxy=proxy,
        ca_certificates=cas,
        skip_tls_verify=_bool(p, "skip_tls_verify", "project"),
        proxy_direct=_bool(p, "proxy_direct", "project") and proxy is None,
        timeout=_timeout(data),
        mask_patterns=_mask_patterns(data),
        install_requirements=_bool(p, "install_requirements", "project"),
        galaxy=galaxy,
    )


GALAXY_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
GALAXY_FQCN_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}(\.[a-z][a-z0-9_]{1,63})?$")
SEMVER_RE = re.compile(r"^[0-9]+\.[0-9]+\.[0-9]+([-+][0-9A-Za-z.+-]{1,100})?$")
RANGE_RE = re.compile(r"^[0-9A-Za-z.,<>=!*+ -]{1,100}$")
# A role's namespace, name (Galaxy's also have capitals and hyphens) and version (a tag).
ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ROLE_FQCN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[A-Za-z0-9][A-Za-z0-9_-]{0,63})?$")
ROLE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")
GIT_PATH_RE = re.compile(r"^(?!.*(^|/)\.\.?(/|$))[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")  # as the API's
GIT_BRANCH_RE = re.compile(r"^(?!.*\.\.)(?!/)(?!-)[A-Za-z0-9._/-]{1,255}(?<!/)(?<!\.lock)$")


def parse_library_import(data: dict) -> LibraryImportSpec:
    if data.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported spec version {data.get('version')!r}, expected {SPEC_VERSION}")
    c = data.get("collection")
    if not isinstance(c, dict):
        raise SpecError("collection is required")
    content = c.get("kind", "collection")
    if content not in ("collection", "role"):
        raise SpecError(f"collection: invalid kind {content!r}")
    role = content == "role"
    for key in ("namespace", "name"):
        _name(c.get(key), f"collection {key}", ROLE_NAME_RE if role else GALAXY_NAME_RE)
    version, sha = _str(c, "version", "collection"), _str(c, "sha256", "collection")
    if not (ROLE_VERSION_RE if role else SEMVER_RE).match(version):
        raise SpecError(f"collection: invalid version {version!r}")
    if not SHA256_RE.match(sha):
        raise SpecError("collection: invalid sha256")
    return LibraryImportSpec(
        job_id=_name(data.get("job_id"), "job_id"),
        namespace=c["namespace"],
        name=c["name"],
        version=version,
        sha256=sha,
        content=content,
        timeout=_timeout(data),
        mask_patterns=_mask_patterns(data),
    )


def _scm_credential(c, where: str) -> ScmCredential | None:
    """A source control credential: a project's, or a git remote source's."""
    if c is None:
        return None
    if not isinstance(c, dict) or c.get("kind") != "scm":
        raise SpecError(f"{where}: must be a source control credential")
    cred = ScmCredential(
        username=_optional_str(c, "username", where),
        password=_optional_str(c, "password", where),
        ssh_private_key=_optional_str(c, "ssh_private_key", where),
        ssh_key_passphrase=_optional_str(c, "ssh_key_passphrase", where),
    )
    if cred.ssh_private_key and "PRIVATE KEY" not in cred.ssh_private_key:
        raise SpecError(f"{where}: ssh_private_key is not a private key")
    return cred


def parse_library_sync(data: dict) -> LibrarySyncSpec:
    if data.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported spec version {data.get('version')!r}, expected {SPEC_VERSION}")
    src = data.get("source")
    if not isinstance(src, dict):
        raise SpecError("source is required")
    kind = src.get("kind", "galaxy")
    if kind not in ("galaxy", "git"):
        raise SpecError(f"source: invalid kind {kind!r}")
    url = _str(src, "url", "source")
    if not (URL_RE if kind == "git" else HTTP_URL_RE).match(url):
        raise SpecError(f"source: invalid URL {url!r}")
    auth_url = _optional_str(src, "auth_url", "source")
    if auth_url is not None and not HTTP_URL_RE.match(auth_url):
        raise SpecError(f"source: invalid auth_url {auth_url!r}")
    entries = src.get("collections") or []
    if not isinstance(entries, list) or len(entries) > 500:
        raise SpecError("source: collections must be a list of at most 500")
    collections = []
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not GALAXY_FQCN_RE.match(e["name"]):
            raise SpecError(f"source: invalid collection {e!r}")
        version = e.get("version")
        if version is not None and (not isinstance(version, str) or not RANGE_RE.match(version)):
            raise SpecError(f"source: invalid version range {version!r}")
        collections.append({"name": e["name"], "version": version})
    entries = src.get("roles") or []
    if not isinstance(entries, list) or len(entries) > 500:
        raise SpecError("source: roles must be a list of at most 500")
    roles = []
    for e in entries:
        if not isinstance(e, dict) or not isinstance(e.get("name"), str) or not ROLE_FQCN_RE.match(e["name"]):
            raise SpecError(f"source: invalid role {e!r}")
        version = e.get("version")
        if version is not None and (not isinstance(version, str) or not ROLE_VERSION_RE.match(version)):
            raise SpecError(f"source: invalid role version {version!r}")
        path = e.get("path")
        if path is not None and (not isinstance(path, str) or not GIT_PATH_RE.match(path)):
            raise SpecError(f"source: invalid role path {path!r}")
        roles.append({"name": e["name"], "version": version, "path": path})
    git_mode = src.get("git_mode") or "tags"
    if git_mode not in ("tags", "branch"):
        raise SpecError(f"source: invalid git_mode {git_mode!r}")
    git_tag = _optional_str(src, "git_tag", "source")
    if git_tag is not None and not ROLE_VERSION_RE.match(git_tag):
        raise SpecError(f"source: invalid git_tag {git_tag!r}")
    git_branch = _optional_str(src, "git_branch", "source")
    if git_branch is not None and not GIT_BRANCH_RE.match(git_branch):
        raise SpecError(f"source: invalid git_branch {git_branch!r}")
    git_seen = data.get("git_seen") or {}
    if not isinstance(git_seen, dict) or not all(
        isinstance(k, str) and isinstance(v, dict) and isinstance(v.get("roles"), list) for k, v in git_seen.items()
    ):
        raise SpecError("spec: git_seen must map versions to what a sync found")
    regex = _optional_str(src, "version_regex", "source")
    if regex is not None:
        try:
            re.compile(regex)
        except re.error as e:
            raise SpecError(f"source: invalid version_regex: {e}") from None
    latest = src.get("latest_count")
    if latest is not None and (not isinstance(latest, int) or isinstance(latest, bool) or not 1 <= latest <= 1000):
        raise SpecError("source: invalid latest_count")
    ansible = _optional_str(src, "ansible_version", "source")
    if ansible is not None and not re.match(r"^[0-9]+\.[0-9]+(\.[0-9]+)?$", ansible):
        raise SpecError("source: invalid ansible_version")
    have, have_roles = data.get("have") or {}, data.get("have_roles") or {}
    for known in (have, have_roles):
        if not isinstance(known, dict) or not all(
            isinstance(k, str) and isinstance(v, list) and all(isinstance(x, str) for x in v) for k, v in known.items()
        ):
            raise SpecError("spec: have and have_roles must map names to versions")
    synced, synced_roles = data.get("synced") or {}, data.get("synced_roles") or {}
    for known in (synced, synced_roles):
        if not isinstance(known, dict) or not all(
            isinstance(k, str)
            and isinstance(v, dict)
            and all(isinstance(x, str) and (r is None or isinstance(r, str)) for x, r in v.items())
            for k, v in known.items()
        ):
            raise SpecError("spec: synced and synced_roles must map names to versions and their requires_ansible")
    avatars = data.get("avatars") or {}
    if not isinstance(avatars, dict) or not all(
        isinstance(k, str) and (v is None or isinstance(v, str)) for k, v in avatars.items()
    ):
        raise SpecError("spec: avatars must map namespaces to SHA-256s")
    proxy = _proxy(src.get("proxy"), "source proxy")
    return LibrarySyncSpec(
        job_id=_name(data.get("job_id"), "job_id"),
        kind=kind,
        git_credential=_scm_credential(src.get("git_credential"), "source credential"),
        url=url,
        collections=collections,
        roles=roles,
        git_mode=git_mode,
        git_tag=git_tag,
        git_branch=git_branch,
        git_seen=git_seen,
        token=_optional_str(src, "token", "source"),
        auth_url=auth_url,
        proxy=proxy,
        ca_certificates=_cas(src, "source"),
        skip_tls_verify=_bool(src, "skip_tls_verify", "source"),
        proxy_direct=_bool(src, "proxy_direct", "source") and proxy is None,
        version_regex=regex,
        latest_count=latest,
        ansible_version=ansible,
        prereleases=_bool(src, "prereleases", "source"),
        dependencies=src.get("dependencies", True) is True,
        have=have,
        have_roles=have_roles,
        synced=synced,
        synced_roles=synced_roles,
        avatars=avatars,
        timeout=_timeout(data),
        mask_patterns=_mask_patterns(data),
    )


def _galaxy(servers, where: str) -> list[GalaxyServer]:
    """The organization's Galaxy and Automation Hub servers, in order."""
    servers = servers or []
    if not isinstance(servers, list) or len(servers) > 20:
        raise SpecError(f"{where}: galaxy must be a list of at most 20 servers")
    out = []
    for i, g in enumerate(servers):
        at = f"{where} galaxy[{i}]"
        if not isinstance(g, dict):
            raise SpecError(f"{at}: must be an object")
        server = GalaxyServer(
            url=_str(g, "url", at),
            auth_url=_optional_str(g, "auth_url", at),
            token=_optional_str(g, "token", at),
        )
        for u in (server.url, server.auth_url):
            if u is not None and not HTTP_URL_RE.match(u):
                raise SpecError(f"{at}: invalid URL {u!r}")
        out.append(server)
    return out


def _revision(value) -> str | None:
    if value is not None and (not isinstance(value, str) or not REVISION_RE.match(value)):
        raise SpecError(f"spec: invalid project_content_revision {value!r}")
    return value


def _mask_patterns(data: dict) -> list[str]:
    """The settings page's masking patterns: one that doesn't compile fails
    the job rather than leaving its output unmasked."""
    value = data.get("mask_patterns") or []
    if not isinstance(value, list) or not all(isinstance(x, str) for x in value):
        raise SpecError("spec: mask_patterns must be a list of patterns")
    for pattern in value:
        try:
            check_pattern(pattern)
        except ValueError as e:
            raise SpecError(f"spec: mask_patterns: {e}") from None
    return value


def _options(data) -> RunOptions:
    """A playbook job's RunOptions: strings of one line, flags, verbosity 0 to 5 and forks 0 to 1000."""
    if not isinstance(data, dict):
        raise SpecError("options: a map")
    if unknown := set(data) - {f.name for f in fields(RunOptions)}:
        raise SpecError(f"options: unknown {', '.join(sorted(unknown))}")
    values: dict = {}
    for name in ("job_tags", "skip_tags", "start_at_task"):
        v = data.get(name, "")
        if not isinstance(v, str) or any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise SpecError(f"options: {name} must be a string of one line")
        values[name] = v
    for name in ("check_mode", "diff_mode", "force_handlers", "become"):
        values[name] = _bool(data, name, "options")
    for name, top in (("verbosity", 5), ("forks", 1000)):
        v = data.get(name, 0)
        if not isinstance(v, int) or isinstance(v, bool) or not 0 <= v <= top:
            raise SpecError(f"options: {name} must be a number from 0 to {top}")
        values[name] = v
    return RunOptions(**values)


def _timeout(data: dict) -> int:
    value = data.get("timeout", 0)
    if not isinstance(value, int) or isinstance(value, bool) or not 0 <= value <= 604800:
        raise SpecError(f"spec: invalid timeout {value!r}")
    return value


SOURCE_RE = re.compile(r"^(/[^\s]*|ssh://([A-Za-z0-9._-]+@)?[A-Za-z0-9.-]+(:[0-9]{1,5})?(/[^\s]*)?)$")


def project_source(value) -> str | None:
    """A path, or ssh://[user@]host[:port][/path]; no '..'."""
    if value is None:
        return None
    if not isinstance(value, str) or len(value) > 1024 or not SOURCE_RE.match(value) or ".." in value.split("/"):
        raise SpecError(f"spec: invalid project_source {value!r}")
    return value


def _bool(d: dict, key: str, where: str) -> bool:
    value = d.get(key, False)
    if not isinstance(value, bool):
        raise SpecError(f"{where}: {key} must be true or false")
    return value


def submodule_path(value, what: str) -> str:
    """A relative path without '.', '..' or empty parts."""
    if (
        not isinstance(value, str)
        or not value
        or len(value) > 1024
        or value.startswith("/")
        or "\\" in value
        or "\0" in value
        or any(x in ("", ".", "..") for x in value.split("/"))
    ):
        raise SpecError(f"{what}: invalid path {value!r}")
    return value


def parse_submodules(value, where: str) -> list[Submodule]:
    if not isinstance(value, list):
        raise SpecError(f"{where}: must be a list")
    out = []
    for i, sm in enumerate(value):
        w = f"{where}[{i}]"
        if not isinstance(sm, dict):
            raise SpecError(f"{w}: must be an object")
        commit = sm.get("commit")
        if not isinstance(commit, str) or not REVISION_RE.match(commit):
            raise SpecError(f"{w}: invalid commit {commit!r}")
        module = submodule_path(sm.get("module"), w)
        if not module.startswith("modules/"):
            raise SpecError(f"{w}: invalid module {module!r}")
        out.append(Submodule(path=submodule_path(sm.get("path"), w), commit=commit, module=module))
    return out


def parse(data: dict) -> JobSpec:
    if not isinstance(data, dict):
        raise SpecError("spec must be a JSON object")
    if data.get("version") != SPEC_VERSION:
        raise SpecError(f"unsupported spec version {data.get('version')!r}, expected {SPEC_VERSION}")

    job_id = _name(data.get("job_id"), "job_id")

    credentials = {}
    for name, c in (data.get("credentials") or {}).items():
        where = f"credential {_name(name, 'credential')}"
        if c.get("kind") != "ssh":
            raise SpecError(f"{where}: unsupported kind {c.get('kind')!r}")
        platform = c.get("platform") or "unix"
        if platform not in PLATFORMS:
            raise SpecError(f"{where}: unsupported platform {platform!r}")
        try:
            settings = connection.from_credential(c.get("connection"), where)
        except ValueError as e:
            raise SpecError(str(e)) from None
        cred = Credential(
            name=name,
            username=_username(c, platform, where),
            ssh_private_key=_optional_str(c, "ssh_private_key", where),
            password=_optional_str(c, "password", where),
            become_password=_optional_str(c, "become_password", where),
            ssh_key_passphrase=_optional_str(c, "ssh_key_passphrase", where),
            label=_optional_str(c, "label", where),
            client_certificate=_optional_str(c, "client_certificate", where),
            certificates=_optional_str(c, "certificates", where),
            platform=platform,
            connection=settings,
        )
        if not (cred.ssh_private_key or cred.password or cred.client_certificate):
            raise SpecError(f"{where}: needs ssh_private_key, password or client_certificate")
        if cred.ssh_private_key and "PRIVATE KEY" not in cred.ssh_private_key:
            raise SpecError(f"{where}: ssh_private_key is not a private key")
        credentials[name] = cred

    def cred_ref(value, where: str) -> str | None:
        if value is not None and value not in credentials:
            raise SpecError(f"{where}: unknown credential {value!r}")
        return value

    gateways = {}
    for name, g in (data.get("gateways") or {}).items():
        where = f"gateway {_name(name, 'gateway')}"
        gateways[name] = Gateway(
            name=name,
            address=_address(g, where),
            port=_port(g, where),
            gateway=g.get("gateway"),
            label=g["label"][:127] if isinstance(g.get("label"), str) else None,
        )

    def gw_ref(value, where: str) -> str | None:
        if value is not None and value not in gateways:
            raise SpecError(f"{where}: unknown gateway {value!r}")
        return value

    for g in gateways.values():
        gw_ref(g.gateway, f"gateway {g.name}")
    _check_gateway_cycles(gateways)

    inv = data.get("inventory") or {}
    hosts = {}
    for name, h in (inv.get("hosts") or {}).items():
        where = f"host {_name(name, 'host', HOST_RE)}"
        if name.startswith(RESERVED_GATEWAY_PREFIX):
            raise SpecError(f"{where}: names starting with {RESERVED_GATEWAY_PREFIX!r} are reserved")
        hosts[name] = Host(
            name=name,
            address=_address(h, where),
            port=None if h.get("port") is None else _port(h, where),
            vars=_vars(h, where, "host"),
            credential=cred_ref(h.get("credential"), where),
            gateway=gw_ref(h.get("gateway"), where),
            credential_from=_label(h, "credential_from"),
            gateway_from=_label(h, "gateway_from"),
        )

    groups = {}
    for name, g in (inv.get("groups") or {}).items():
        where = f"group {_name(name, 'group', GROUP_RE)}"
        if name in ("all", "ungrouped"):
            raise SpecError(f"{where}: reserved group name")
        priority = g.get("priority")
        if priority is not None and (not isinstance(priority, int) or isinstance(priority, bool)):
            raise SpecError(f"{where}: priority must be an integer")
        for h in g.get("hosts", []):
            if h not in hosts:
                raise SpecError(f"{where}: unknown host {h!r}")
        groups[name] = Group(
            name=name,
            hosts=list(g.get("hosts", [])),
            children=list(g.get("children", [])),
            vars=_vars(g, where, "inventory"),
            priority=priority,
            credential=cred_ref(g.get("credential"), where),
            gateway=gw_ref(g.get("gateway"), where),
            credential_from=_label(g, "credential_from"),
            gateway_from=_label(g, "gateway_from"),
        )
    for g in groups.values():
        for child in g.children:
            if child not in groups:
                raise SpecError(f"group {g.name}: unknown child group {child!r}")
    _group_depths(groups)  # rejects cycles
    inventory_vars = _vars(inv, "inventory", "inventory")
    inventory_gateway = gw_ref(inv.get("gateway"), "inventory")
    inventory_gateway_from = _label(inv, "gateway_from")

    project_dir = _optional_str(data, "project_dir", "spec")
    # A template of Glodrik's (Run commands): its playbook comes with the worker, as a local project.
    built_in = _optional_str(data, "built_in", "spec")
    if built_in is not None:
        if built_in not in BUILT_IN or project_dir is not None:
            raise SpecError(f"spec: unknown built_in {built_in!r}, or with project_dir")
        project_dir = str(resources.files(__package__).joinpath("built_in", built_in))
    project_id = _optional_str(data, "project_id", "spec")
    project_revision = _optional_str(data, "project_revision", "spec")
    # A test run's working copy, uploaded with the CLI: fetched from the API (upload.py).
    upload = data.get("upload")
    if upload is not None:
        if (
            not isinstance(upload, dict)
            or not isinstance(upload.get("sha256"), str)
            or not SHA256_RE.match(upload["sha256"])
            or not isinstance(upload.get("size"), int)
            or project_dir is not None
        ):
            raise SpecError("spec: upload is {sha256, size}, and without project_dir")
    repo = project_dir is None and upload is None
    if repo:
        if project_id is None or not UUID_RE.match(project_id):
            raise SpecError("spec: project_dir or a valid project_id is required")
        if project_revision is None or not REVISION_RE.match(project_revision):
            raise SpecError(f"spec: invalid project_revision {project_revision!r}")
    playbook = _str(data, "playbook", "spec")
    if playbook.startswith("/") or ".." in playbook.split("/"):
        raise SpecError(f"playbook must be a relative path inside the project: {playbook!r}")

    default_credential = cred_ref(data.get("default_credential"), "default_credential")
    default_from = data.get("default_credential_from")
    if (default_from is None) != (default_credential is None) or default_from not in (None, *DEFAULT_FROM):
        raise SpecError(f"default_credential_from: one of {list(DEFAULT_FROM)} with default_credential")

    scope = data.get("scope", "inventory")
    if scope not in SCOPES:
        raise SpecError(f"scope: one of {list(SCOPES)}, not {scope!r}")

    # Ansible host patterns (scope.delegate_pattern); a plain name must be a host or group of the inventory.
    delegate_hosts = list(data.get("delegate_hosts") or [])
    for h in delegate_hosts:
        if not isinstance(h, str) or not h or "," in h or any(c.isspace() for c in h) or h.startswith("-"):
            raise SpecError(f"delegate_hosts: not a host pattern: {h!r}")
        if not (set(h) & PATTERN_CHARS) and h not in hosts.keys() | groups.keys() | IMPLICIT:
            raise SpecError(f"delegate_hosts: unknown host or group {h!r}")

    extra_vars = data.get("extra_vars") or {}
    if managed(extra_vars):
        raise SpecError("extra_vars can't set variables managed by Glodrik")
    secret_vars = data.get("secret_vars") or {}
    if not isinstance(secret_vars, dict) or not all(isinstance(v, str) for v in secret_vars.values()):
        raise SpecError("secret_vars: a map of strings")
    if managed(secret_vars):
        raise SpecError("secret_vars can't set variables managed by Glodrik")
    masked = data.get("masked") or []
    if not isinstance(masked, list) or not all(isinstance(v, str) and v for v in masked):
        raise SpecError("masked: a list of strings")
    vaults = parse_vaults(data.get("vaults") or [])
    environment, files = parse_environment(data)

    return JobSpec(
        job_id=job_id,
        ee_image=_str(data, "ee_image", "spec"),
        project_dir=project_dir,
        built_in=built_in,
        playbook=playbook,
        limit=_optional_str(data, "limit", "spec"),
        credentials=credentials,
        gateways=gateways,
        hosts=hosts,
        groups=groups,
        inventory_vars=inventory_vars,
        inventory_gateway=inventory_gateway,
        inventory_gateway_from=inventory_gateway_from,
        delegate_hosts=delegate_hosts,
        extra_vars=extra_vars,
        secret_vars=secret_vars,
        masked=masked,
        vaults=vaults,
        environment=environment,
        environment_public=parse_public(data, environment),
        files=files,
        **_pull(data),
        project_id=project_id if repo else None,
        project_revision=project_revision if repo else None,
        project_submodules=parse_submodules(data.get("project_submodules") or [], "project_submodules") if repo else [],
        project_lfs=_bool(data, "project_lfs", "spec") if repo else False,
        project_source=project_source(data.get("project_source")) if repo else None,
        project_content_revision=_revision(data.get("project_content_revision")) if repo else None,
        upload_sha256=upload["sha256"] if upload else None,
        upload_size=upload["size"] if upload else None,
        install_requirements=_bool(data, "install_requirements", "spec") if upload else False,
        galaxy=_galaxy(data.get("galaxy"), "spec") if upload else [],
        roles_path=_content_dirs(data, "roles_path") if upload else [],
        collections_path=_content_dirs(data, "collections_path") if upload else [],
        timeout=_timeout(data),
        options=_options(data.get("options", {})),
        mask_patterns=_mask_patterns(data),
        default_credential=default_credential,
        default_credential_from=default_from,
        scope=scope,
        fact_cache=_fact_cache(data.get("fact_cache"), hosts),
    )


def _fact_cache(data, hosts: dict) -> FactCache | None:
    """The spec's fact_cache: {timeout, facts: {host: {facts, gathered_at}}}, for hosts of the inventory."""
    if data is None:
        return None
    if not isinstance(data, dict):
        raise SpecError("spec: fact_cache must be an object")
    timeout = data.get("timeout", 0)
    if isinstance(timeout, bool) or not isinstance(timeout, int) or timeout < 0:
        raise SpecError("spec: fact_cache timeout must be a whole number of seconds")
    stored = data.get("facts") or {}
    if not isinstance(stored, dict):
        raise SpecError("spec: fact_cache facts must map hosts to their facts")
    facts, gathered = {}, {}
    for name, entry in stored.items():
        if name not in hosts:
            raise SpecError(f"spec: fact_cache: {name!r} isn't a host of the inventory")
        if not isinstance(entry, dict) or not isinstance(entry.get("facts"), dict):
            raise SpecError(f"spec: fact_cache: {name}: facts must be an object")
        try:
            gathered[name] = datetime.fromisoformat(str(entry.get("gathered_at"))).timestamp()
        except ValueError:
            raise SpecError(f"spec: fact_cache: {name}: gathered_at must be a time") from None
        facts[name] = entry["facts"]
    return FactCache(timeout=timeout, facts=facts, gathered=gathered)


SCOPES = ("inventory", "strict")
PULL_POLICIES = ("missing", "always", "never")
HOST_RE = re.compile(r"^[A-Za-z0-9.-]+(:[0-9]{1,5})?$")


def _pull(data: dict) -> dict:
    """ee_pull and ee_registry: how the image gets to the worker."""
    pull = data.get("ee_pull") or "never"
    if pull not in PULL_POLICIES:
        raise SpecError(f"ee_pull: one of {list(PULL_POLICIES)}, not {pull!r}")
    reg = data.get("ee_registry")
    if reg is None:
        return {"ee_pull": pull, "ee_registry": None}
    if (
        not isinstance(reg, dict)
        or not isinstance(reg.get("host"), str)
        or not HOST_RE.match(reg["host"])
        or not isinstance(reg.get("username"), str)
        or not reg["username"]
        or not isinstance(reg.get("password"), str)
        or not reg["password"]
    ):
        raise SpecError("ee_registry: {host, username, password}")
    return {"ee_pull": pull, "ee_registry": Registry(reg["host"], reg["username"], reg["password"])}


VAULT_ID_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")


def parse_vaults(value) -> list[Vault]:
    if not isinstance(value, list):
        raise SpecError("vaults: a list of {id, password}")
    out: list[Vault] = []
    for v in value:
        if (
            not isinstance(v, dict)
            or not isinstance(v.get("id"), str)
            or not VAULT_ID_RE.match(v["id"])
            or not isinstance(v.get("password"), str)
            or not v["password"]
        ):
            raise SpecError("vaults: each is {id, password}, the id letters, digits, '.', '_' and '-'")
        if any(o.id == v["id"] for o in out):
            raise SpecError(f"vaults: vault ID {v['id']} twice")
        out.append(Vault(v["id"], v["password"]))
    return out


# Where a job's default credential comes from.
DEFAULT_FROM = ("inventory", "template", "team", "organization")


def _check_gateway_cycles(gateways: dict[str, Gateway]) -> None:
    for start in gateways:
        seen: set[str] = set()
        cur: str | None = start
        while cur is not None:
            if cur in seen:
                raise SpecError(f"gateway chain loops at {cur!r}")
            seen.add(cur)
            cur = gateways[cur].gateway


def _group_depths(groups: dict[str, Group]) -> dict[str, int]:
    """Depth below 'all' as Ansible counts it: top-level groups are 1, the deepest path wins."""
    parents: dict[str, list[str]] = {g: [] for g in groups}
    for g in groups.values():
        for child in g.children:
            parents[child].append(g.name)

    depths: dict[str, int] = {}

    def depth(name: str, path: tuple[str, ...]) -> int:
        if name in path:
            raise SpecError(f"group cycle: {' -> '.join(path + (name,))}")
        if name not in depths:
            depths[name] = 1 + max((depth(p, path + (name,)) for p in parents[name]), default=0)
        return depths[name]

    for name in groups:
        depth(name, ())
    return depths


# --- resolution --------------------------------------------------------------


def host_groups(spec: JobSpec, host: str) -> list[Group]:
    """All groups a host belongs to, directly or through child groups, in Ansible merge order."""
    direct = {g.name for g in spec.groups.values() if host in g.hosts}
    parents: dict[str, list[str]] = {g: [] for g in spec.groups}
    for g in spec.groups.values():
        for child in g.children:
            parents[child].append(g.name)
    member, todo = set(), list(direct)
    while todo:
        name = todo.pop()
        if name not in member:
            member.add(name)
            todo.extend(parents[name])
    depths = _group_depths(spec.groups)
    groups = [spec.groups[name] for name in member]
    # Ansible's own order (Group.priority defaults to 1); 0 and negative priorities sort before the default.
    return sorted(groups, key=lambda g: (depths[g.name], 1 if g.priority is None else g.priority, g.name))


def group_ancestors(spec: JobSpec) -> dict[str, list[str]]:
    """Each group's parents, their parents and so on: the groups a host in it is in as well."""
    parents: dict[str, list[str]] = {g: [] for g in spec.groups}
    for g in spec.groups.values():
        for child in g.children:
            parents[child].append(g.name)
    out = {}
    for name in spec.groups:
        seen, todo = set(), list(parents[name])
        while todo:
            p = todo.pop()
            if p not in seen:
                seen.add(p)
                todo.extend(parents[p])
        out[name] = sorted(seen)
    return out


def group_order(spec: JobSpec) -> dict[str, tuple[int, int, str]]:
    """Each group's place in Ansible's merge order (later wins): depth, priority (1 if unset), name."""
    depths = _group_depths(spec.groups)
    return {g.name: (depths[g.name], 1 if g.priority is None else g.priority, g.name) for g in spec.groups.values()}


def resolve(spec: JobSpec, host: str) -> tuple[Credential | None, Gateway | None]:
    """The credential and gateway that apply to a host: its own, else its groups' (the last in Ansible's
    merge order wins), else the job's default credential (the template's or a default) and the inventory's
    gateway."""
    cred = gw = None
    for g in host_groups(spec, host):
        cred = g.credential or cred
        gw = g.gateway or gw
    h = spec.hosts[host]
    cred = h.credential or cred or spec.default_credential
    gw = h.gateway or gw or spec.inventory_gateway
    return (spec.credentials[cred] if cred else None, spec.gateways[gw] if gw else None)


def connection_settings(spec: JobSpec, host: str) -> dict[str, Any]:
    """How a host is connected to (connection.py): its credential's settings, then the variables of the inventory, its
    groups in Ansible's merge order and its own."""
    h = spec.hosts[host]
    return connection.merge(
        credential_settings(resolve(spec, host)[0]),
        connection.from_vars(spec.inventory_vars),
        *[connection.from_vars(g.vars) for g in host_groups(spec, host)],
        connection.from_vars(h.vars),
        {"port": h.port} if h.port is not None else {},
    )


def credential_settings(cred: Credential | None) -> dict[str, Any]:
    """A credential's settings with its platform's defaults."""
    if cred is None:
        return {}
    if cred.platform != "windows":
        return cred.connection
    auth = {"auth": "certificate"} if cred.client_certificate and not cred.password else {}
    return {"connection": "psrp", "shell_type": "cmd", **auth, **cred.connection}


def gateway_chain(spec: JobSpec, gw: Gateway | None) -> list[Gateway]:
    """The gateway and every gateway it is reached through, innermost first."""
    chain = []
    while gw is not None:
        chain.append(gw)
        gw = spec.gateways[gw.gateway] if gw.gateway else None
    return chain
