# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Request and response schemas.

The validation rules match glodrik-worker's job spec checks, so anything the
API accepts makes a valid spec. There's no shared package (see the
architecture); the worker validates the spec again anyway.

References: hosts, groups and templates point at credentials, gateways,
inventories and projects by id. Within an inventory, groups list their hosts
and child groups by name, as in an Ansible inventory.
"""

from __future__ import annotations

import posixpath
import re
import uuid
from datetime import date, datetime
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal

from pydantic import AfterValidator, BaseModel, BeforeValidator, ConfigDict, Field, field_validator

from . import host_requests

NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$")
# Hosts: FQDNs as inventory sources report them. Groups: "-" as in NetBox's slugs; Ansible allows it.
# Same as glodrik-worker's spec.py.
HOST_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]{0,252}$")
GROUP_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_-]{0,254}$")
ADDRESS_RE = re.compile(r"^[A-Za-z0-9.:_-]{1,253}$")

# Connection settings Glodrik controls; same list as glodrik-worker's spec.py.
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
        "ansible_group_priority",
    }
)
# The values such a setting may still have: a job's variables only local (the host runs in the execution environment,
# which holds no credentials), an inventory's, with its groups and hosts, how the host is connected to; and a group or
# inventory its hosts' port (a host has a field for it). Same as glodrik-worker's spec.py and connection.py.
CONNECTIONS = ("ssh", "local", "psrp", "winrm")
PORT_VARS = frozenset({"ansible_port", "ansible_ssh_port"})
PLUGIN_VAR = re.compile(r"^ansible_(psrp|winrm)_")
EE_KEEPS = frozenset(
    {
        "ansible_psrp_configuration_name",
        "ansible_psrp_no_profile",
        "ansible_psrp_operation_timeout",
        "ansible_psrp_read_timeout",
        "ansible_psrp_max_envelope_size",
        "ansible_winrm_connection_timeout",
        "ansible_winrm_operation_timeout_sec",
        "ansible_winrm_read_timeout_sec",
    }
)
VarsOf = Literal["job", "inventory", "host"]
RESERVED_HOST_PREFIX = "glodrik-gw-"


def bare(value: Any) -> Any:
    """A value ansible-inventory marks as no template ({"__ansible_unsafe": …}: ansible-core since 2.19 does that with
    what plugins report) without the mark. Variables keep it: jobs' inventories must not template them either."""
    return value["__ansible_unsafe"] if isinstance(value, dict) and set(value) == {"__ansible_unsafe"} else value


def allowed_values(of: VarsOf) -> dict[str, list[str]]:
    return {"ansible_connection": ["local"] if of == "job" else list(CONNECTIONS)}


def reserved_names(of: VarsOf) -> frozenset[str]:
    return RESERVED_VARS - PORT_VARS if of == "inventory" else RESERVED_VARS


def managed(v: dict[str, Any], of: VarsOf = "job") -> list[str]:
    """The variables in v that Glodrik sets itself, for a "job" (extra variables), an "inventory" (or a group) or a
    "host": RESERVED_VARS, except the allowed values."""
    allowed = allowed_values(of)
    names = {
        k
        for k in reserved_names(of) & v.keys()
        if str(bare(v[k])).removeprefix("ansible.builtin.") not in allowed.get(k, ())
    }
    if of == "job":
        names |= {k for k in v if PLUGIN_VAR.match(k) and k not in EE_KEEPS}
    return sorted(names)


def allowed_hint(names: list[str], of: VarsOf = "job") -> str:
    """What follows a list of the names with allowed values: "; ansible_connection only as local"."""
    return "".join(f"; {k} only as {', '.join(allowed_values(of)[k])}" for k in names if k in allowed_values(of))


def templated(v: dict[str, Any]) -> list[str]:
    """Connection variables whose value is a template: the connection is made before Ansible could fill it in."""
    return sorted(
        k
        for k, value in v.items()
        if (k in PORT_VARS or (PLUGIN_VAR.match(k) and k not in EE_KEEPS))
        and any(mark in str(bare(value)) for mark in ("{{", "{%"))
    )


def _match(pattern: re.Pattern, what: str):
    def check(v: str) -> str:
        if not pattern.match(v):
            raise ValueError(f"invalid {what}: {v!r}")
        return v

    return check


def _host_name(v: str) -> str:
    _match(HOST_RE, "name")(v)
    if v.startswith(RESERVED_HOST_PREFIX):
        raise ValueError(f"names starting with {RESERVED_HOST_PREFIX!r} are reserved")
    return v


def _group_name(v: str) -> str:
    _match(GROUP_RE, "group name")(v)
    if v in ("all", "ungrouped"):
        raise ValueError(f"{v!r} is a reserved group name")
    return v


# Characters that make a delegate entry an Ansible host pattern rather than a host or group name.
PATTERN_CHARS = frozenset("*?[]~!&:")


def _host_pattern(v: str) -> str:
    """One Ansible host pattern for delegate_hosts: a host or group name, a wildcard, ~regex, or with
    ! / & as in a play's hosts. No commas (the entries are joined with them) and no whitespace."""
    if not v or len(v) > 255 or "," in v or v.startswith("-") or any(c.isspace() or ord(c) < 32 for c in v):
        raise ValueError(f"invalid host pattern: {v!r}")
    if v.startswith("~"):
        try:
            re.compile(v[1:])
        except re.error as e:
            raise ValueError(f"invalid regular expression in {v!r}: {e}") from None
    return v


def plain_names(patterns: list[str]) -> set[str]:
    """The entries without pattern characters: they must name a host or group of the inventory."""
    return {p for p in patterns if not (set(p) & PATTERN_CHARS)}


def _limit(v: str) -> str:
    """A job's limit: never empty, "all" for every host (an empty one running everywhere surprises people)."""
    v = v.strip()
    if not v:
        raise ValueError('limit must not be empty: "all" for every host')
    if len(v) > 10_000 or any(ord(c) < 32 for c in v):
        raise ValueError("invalid limit")
    return v


# A machine credential and a gateway by name, which inventory sources' variables may set; same names as
# inventories.CONNECTION_VARS. Hosts, groups and inventories made by hand have fields for them.
SOURCED_CONNECTION_VARS = ("glodrik_credential", "glodrik_gateway")


def _vars(of: VarsOf):
    def check(v: dict[str, Any]) -> dict[str, Any]:
        if of != "job" and (named := [k for k in SOURCED_CONNECTION_VARS if k in v]):
            raise ValueError(f"{', '.join(named)}: only for inventory sources; set the credential and gateway fields")
        if reserved := managed(v, of):
            raise ValueError(
                f"variables managed by Glodrik can't be set: {', '.join(reserved)}{allowed_hint(reserved, of)}"
            )
        if names := templated(v):
            raise ValueError(f"templates can't be used for connections: {', '.join(names)}")
        return v

    return check


def _free_name(v: str) -> str:
    """Object names: free text as people write them ("[AAP] Controller: Configure [@main] - localhost"), without
    the spaces around it and without control characters."""
    v = v.strip()
    if not v:
        raise ValueError("name must not be empty")
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("name must not contain control characters")
    return v


def _display_name(v: str) -> str:
    """Names in the templates tree and of organizations, teams and groups: free names without "/" (paths)."""
    v = _free_name(v)
    if "/" in v:
        raise ValueError('name must not contain "/"')
    return v


def _playbook(v: str) -> str:
    if not v or v.startswith("/") or ".." in v.split("/"):
        raise ValueError("playbook must be a relative path inside the project")
    return v


def _source_path(v: str) -> str:
    """An inventory source's path: "./inventory/" is stored as "inventory"; "/" and "." are the whole project, "/"."""
    if v and not v.strip("/"):
        return "/"
    if not v or len(v) > 1024 or v.startswith("/") or "\\" in v or "\0" in v or ".." in v.split("/"):
        raise ValueError('path must be relative to the project ("/" is the whole project)')
    v = posixpath.normpath(v)
    return "/" if v == "." else v


def _tags(v: str) -> str:
    """Ansible's --tags and --skip-tags: names separated by commas, stored as "a,b" (empty: none)."""
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("tags must not contain control characters")
    return ",".join(t for t in (t.strip() for t in v.split(",")) if t)


def _task_name(v: str) -> str:
    """--start-at-task: a task's name as Ansible prints it, one line (empty: from the first task)."""
    v = v.strip()
    if any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("task name must not contain control characters")
    return v


def _content_dir(v: str) -> str:
    """A directory in a working copy, for Ansible's roles or collections path."""
    path = PurePosixPath(v)
    if path.is_absolute() or ".." in path.parts:
        raise ValueError("a relative path in the working copy")
    if ":" in v or any(ord(c) < 32 or ord(c) == 127 for c in v):
        raise ValueError("a path without colons and control characters")
    return str(path)


Name = Annotated[str, Field(min_length=1, max_length=127), AfterValidator(_free_name)]
ContentDir = Annotated[str, Field(min_length=1, max_length=1024), AfterValidator(_content_dir)]
HostName = Annotated[str, AfterValidator(_host_name)]
HostPattern = Annotated[str, AfterValidator(_host_pattern)]
SurveySource = Annotated[str, Field(max_length=100_000)]
GroupName = Annotated[str, AfterValidator(_group_name)]
Address = Annotated[str, AfterValidator(_match(ADDRESS_RE, "address"))]
Port = Annotated[int, Field(ge=1, le=65535)]
Vars = Annotated[dict[str, Any], AfterValidator(_vars("job"))]
InventoryVars = Annotated[dict[str, Any], AfterValidator(_vars("inventory"))]  # a group's too
HostVars = Annotated[dict[str, Any], AfterValidator(_vars("host"))]
Limit = Annotated[str, AfterValidator(_limit)]
Tags = Annotated[str, Field(max_length=1024), AfterValidator(_tags)]
TaskName = Annotated[str, Field(max_length=1024), AfterValidator(_task_name)]
Verbosity = Annotated[int, Field(ge=0, le=5)]  # -v to -vvvvv
Forks = Annotated[int, Field(ge=0, le=1000)]  # 0: the project's ansible.cfg, else Ansible's 5
Playbook = Annotated[str, AfterValidator(_playbook)]
SourcePath = Annotated[str, AfterValidator(_source_path)]
Description = Annotated[str, Field(max_length=500)]
DisplayName = Annotated[str, Field(min_length=1, max_length=127), AfterValidator(_display_name)]
Secret = Annotated[str, Field(min_length=1, max_length=65536)]


class Out(BaseModel):
    model_config = ConfigDict(from_attributes=True)


class Patch(BaseModel):
    """Updates: only the fields sent are changed. null clears an optional field."""

    model_config = ConfigDict(extra="forbid")


class In(BaseModel):
    model_config = ConfigDict(extra="forbid")


class ReservedVarsOut(Out):
    names: list[str]  # can't be set
    allowed: dict[str, list[str]]  # except as one of these values


# --- users ---------------------------------------------------------------------

# Lowercase, so "René" and "rene" can't be two users; sign-in lowercases too.
USERNAME_RE = r"^[a-z0-9][a-z0-9._@-]{0,62}$"  # @: e-mail addresses as usernames, as providers often have
MIN_PASSWORD = 12


def _lower(v: Any) -> Any:
    return v.strip().lower() if isinstance(v, str) else v


Username = Annotated[str, BeforeValidator(_lower), Field(pattern=USERNAME_RE)]
Password = Annotated[str, Field(min_length=MIN_PASSWORD, max_length=1024)]
Email = Annotated[str, Field(pattern=r"^$|^[^@\s]+@[^@\s]+$", max_length=254)]
PersonName = Annotated[str, Field(max_length=127)]


class UserIn(In):
    username: Username
    name: PersonName = ""
    email: Email = ""
    is_admin: bool = False
    password: Password


class UserPatch(Patch):
    name: PersonName | None = None
    email: Email | None = None
    is_admin: bool | None = None
    disabled: bool | None = None
    password: Password | None = None  # sets a new password and ends the user's sessions


class UserOut(Out):
    id: uuid.UUID
    username: str
    name: str
    email: str
    is_admin: bool
    disabled: bool
    sso: bool = False  # signs in through the OpenID Connect provider; no password of its own
    created_at: datetime
    last_login_at: datetime | None
    organizations: list[str] = []  # the names of those they're a member of (the users list only)


class MeOut(UserOut):
    """The signed-in user, with how the UI shows dates (GLODRIK_DATE_FORMAT, later the user's own choice)."""

    date_format: str


class LoginIn(In):
    username: Annotated[str, BeforeValidator(_lower), Field(max_length=63)]
    password: Annotated[str, Field(max_length=1024)]


class OidcInfo(BaseModel):
    """For the login page: whether signing in through the provider is offered, and its button's name."""

    enabled: bool
    name: str | None = None


class OidcExchange(In):
    code: Annotated[str, Field(min_length=1, max_length=200)]


class LoginOut(BaseModel):
    token: str
    user: UserOut


class PasswordChange(In):
    current_password: Annotated[str, Field(max_length=1024)]
    new_password: Password


VAULTS_MAX = 10  # vault credentials of a template, test run, inventory source, team or organization


# --- organizations, teams, owners ------------------------------------------------


class OrganizationIn(In):
    name: DisplayName
    description: str = ""


class OrganizationPatch(Patch):
    name: DisplayName | None = None
    description: str | None = None
    # Galaxy and Automation Hub servers in order: credentials of kind galaxy, and
    # "library" for the organization's own Library.
    galaxy_credential_ids: list[uuid.UUID | Literal["library"]] | None = Field(default=None, max_length=20)
    # The machine credential for hosts that get none from host, groups, template or team (null: none).
    default_credential_id: uuid.UUID | None = None
    # Vault credentials for every job of the organization, each vault ID once.
    default_vault_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=VAULTS_MAX)
    # What templates run in that have no execution environment of their own or their team's (null: the built-in one).
    default_execution_environment_id: uuid.UUID | None = None


# What the signed-in user may do with an object: view, use, run, edit, admin (access.py).
Access = list[str]


class OrganizationOut(Out):
    id: uuid.UUID
    name: str
    description: str
    galaxy_credential_ids: list[uuid.UUID | Literal["library"]] = []
    default_credential_id: uuid.UUID | None = None
    default_vault_credential_ids: list[uuid.UUID] = []
    default_execution_environment_id: uuid.UUID | None = None
    created_at: datetime
    access: Access = []


class PlaceSummary(BaseModel):
    """What an organization or a team holds, as far as the user sees it (their Details' counts)."""

    templates: int
    folders: int
    projects: int
    inventories: int
    credentials: int
    environments: int
    notifiers: int
    teams: int | None = None  # an organization's
    groups: int | None = None


class TeamIn(In):
    organization_id: uuid.UUID
    name: DisplayName
    description: str = ""


class TeamPatch(Patch):
    """A team can't move to another organization: its objects' references would cross the boundary."""

    name: DisplayName | None = None
    description: str | None = None
    # The machine credential for the team's templates' hosts that get none from host, groups or template.
    default_credential_id: uuid.UUID | None = None
    # Vault credentials for the team's jobs, before the organization's of the same vault ID.
    default_vault_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=VAULTS_MAX)
    # What the team's templates without an execution environment of their own run in (null: the organization's).
    default_execution_environment_id: uuid.UUID | None = None


class TeamOut(Out):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str
    default_credential_id: uuid.UUID | None = None
    default_vault_credential_ids: list[uuid.UUID] = []
    default_execution_environment_id: uuid.UUID | None = None
    system: bool = False  # Glodrik's own, for system administrators only (updates.py)
    created_at: datetime
    access: Access = []


class OwnerIn(BaseModel):
    """The owner of a new object: team_id, or organization_id alone for the whole organization."""

    organization_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None


class OwnerPatch(BaseModel):
    """Moves the object to another team of its organization; null gives it to the organization."""

    team_id: uuid.UUID | None = None


class OwnerOut(Out):
    organization_id: uuid.UUID
    team_id: uuid.UUID | None  # None: owned by the organization
    shared_team_ids: list[uuid.UUID] = []  # the teams it's shared with: their objects may use it
    access: Access = []


# --- the Library -----------------------------------------

# Galaxy's rule for namespace and collection names: lowercase letters, digits and _, starting with a letter.
GALAXY_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")
GalaxyName = Annotated[str, AfterValidator(_match(GALAXY_NAME_RE, "name (lowercase letters, digits and _)"))]


class NamespaceLink(BaseModel):
    name: Annotated[str, Field(min_length=1, max_length=63)]
    url: Annotated[str, Field(max_length=2000, pattern=r"^https?://\S+$")]


NamespaceLinks = Annotated[list[NamespaceLink], Field(max_length=10)]


class NamespaceIn(OwnerIn, In):
    name: GalaxyName
    description: Description = ""
    links: NamespaceLinks = []


class NamespacePatch(OwnerPatch, Patch):
    """The name can't change: installs and requirements files name it."""

    description: Description | None = None
    links: NamespaceLinks | None = None


class NamespaceOut(OwnerOut):
    """collection_count, role_count and latest_at (its newest imported version) for the list."""

    id: uuid.UUID
    name: str
    description: str
    links: list[NamespaceLink]
    created_at: datetime
    synced: bool = False  # filled by remote sources' syncs, not by publishing
    avatar_sha256: str | None = None  # its icon's (GET /namespaces/{id}/avatar?v=...); None: none
    avatar_source: str | None = None  # upload or sync
    collection_count: int = 0
    role_count: int = 0
    latest_at: datetime | None = None


class CollectionOut(OwnerOut):
    """A collection or role (kind) of the Library, with its namespace's owner and access; latest_version None:
    nothing imported."""

    id: uuid.UUID
    kind: Literal["collection", "role"] = "collection"
    namespace_id: uuid.UUID
    namespace: str
    name: str
    latest_version: str | None
    description: str
    tags: list[str]
    deprecated: bool
    synced: bool = False
    namespace_avatar: str | None = None  # the namespace's icon's SHA-256
    version_count: int = 0
    created_at: datetime
    updated_at: datetime


class CollectionRoleOut(CollectionOut):
    """A role in a collection's latest version: name and description are the role's, the rest the
    collection's."""

    collection_id: uuid.UUID
    collection: str


class CollectionVersionOut(Out):
    id: uuid.UUID
    collection_id: uuid.UUID
    version: str
    state: str  # importing, ok, failed
    source: str  # publish, upload, sync
    sha256: str
    size: int
    requires_ansible: str | None
    import_job_id: uuid.UUID | None
    import_error: str | None
    published_by: str | None
    remote_source_id: uuid.UUID | None
    remote_source_name: str | None
    created_at: datetime
    imported_at: datetime | None


class CollectionDetailOut(CollectionOut):
    versions: list[CollectionVersionOut] = []


class DependencyOut(BaseModel):
    name: str  # namespace.name
    version: str  # the range, as the manifest has it; a role's version or "*"
    collection_id: uuid.UUID | None = None  # in this organization's Library, and visible
    satisfied: bool = False  # by a version there


class CollectionVersionDetailOut(CollectionVersionOut):
    """A version's page: the manifest's collection_info, the README, contents (without their documentation:
    GET …/docs/{content_type}/{name}), its dependencies."""

    manifest: dict
    readme: str
    contents: list[dict]
    dependencies: list[DependencyOut] = []


class CollectionPatch(Patch):
    deprecated: bool | None = None


class UsedByOut(BaseModel):
    """A project whose last sync installed a version of the collection (its catalog)."""

    project_id: uuid.UUID
    project_name: str
    version: str | None
    synced_at: datetime | None


class DependentOut(BaseModel):
    collection_id: uuid.UUID
    name: str
    version: str  # the dependent's latest version
    requires: str  # its range


VERSION_RANGE_RE = re.compile(r"^(\*|[<>=!]{0,2}\s*[0-9][0-9A-Za-z.+-]*)(\s*,\s*[<>=!]{0,2}\s*[0-9][0-9A-Za-z.+-]*)*$")
GALAXY_FQCN_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}(\.[a-z][a-z0-9_]{1,63})?$")


def _regex(v: str | None) -> str | None:
    if v is not None:
        try:
            re.compile(v)
        except re.error as e:
            raise ValueError(f"invalid regular expression: {e}") from None
    return v


class RemoteCollection(BaseModel):
    """What to sync, as in a requirements.yml: a collection (namespace.name) or a whole namespace, and a range."""

    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, AfterValidator(_match(GALAXY_FQCN_RE, "collection (namespace or namespace.name)"))]
    version: Annotated[str, AfterValidator(_match(VERSION_RANGE_RE, "version range"))] | None = None


RemoteCollections = Annotated[list[RemoteCollection], Field(max_length=500)]
ROLE_FQCN_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}(\.[A-Za-z0-9][A-Za-z0-9_-]{0,63})?$")
ROLE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")


GIT_PATH_RE = re.compile(r"^(?!.*(^|/)\.\.?(/|$))[A-Za-z0-9._-]+(/[A-Za-z0-9._-]+)*$")
GIT_BRANCH_RE = re.compile(r"^(?!.*\.\.)(?!/)(?!-)[A-Za-z0-9._/-]{1,255}(?<!/)(?<!\.lock)$")


class RemoteRole(BaseModel):
    """A role to sync (namespace.name) or a whole namespace's, and a version: one tag, or all (the filters). A git
    source's has no version but may have a path: the role's directory, or the directory of a namespace's roles."""

    model_config = ConfigDict(extra="forbid")
    name: Annotated[str, AfterValidator(_match(ROLE_FQCN_RE, "role (namespace or namespace.name)"))]
    version: Annotated[str, AfterValidator(_match(ROLE_VERSION_RE, "version"))] | None = None
    path: (
        Annotated[str, Field(max_length=255), AfterValidator(_match(GIT_PATH_RE, "path in the repository"))] | None
    ) = None


RemoteRoles = Annotated[list[RemoteRole], Field(max_length=500)]
VersionRegex = Annotated[str, Field(min_length=1, max_length=255), AfterValidator(_regex)]
AnsibleVersion = Annotated[str, Field(pattern=r"^[0-9]+\.[0-9]+(\.[0-9]+)?$")]
GALAXY_URL_RE = re.compile(r"^https?://[^\s]+$")
# A Galaxy server's URL, a git repository's (GIT_URL_RE), or "" for a git source with a project: the route checks
# which by the source's kind.
RemoteUrl = Annotated[str, Field(max_length=2048)]
RemoteKind = Literal["galaxy", "git"]
GitMode = Literal["tags", "branch"]
GitTag = Annotated[str, AfterValidator(_match(ROLE_VERSION_RE, "tag"))]
GitBranch = Annotated[str, AfterValidator(_match(GIT_BRANCH_RE, "branch"))]


class RemoteSourceIn(OwnerIn, In):
    """kind galaxy: a Galaxy server's url, or a galaxy credential (its server; then no url); git: a repository
    with roles, through a git project (project_id) or its own url and source control credential, its versions the
    tags (git_mode tags, all the filters pick or git_tag) or a branch's commits (git_mode branch, git_branch or the
    default branch). The kind can't change."""

    name: DisplayName
    description: Description = ""
    kind: RemoteKind = "galaxy"
    project_id: uuid.UUID | None = None
    url: RemoteUrl = ""
    credential_id: uuid.UUID | None = None
    proxy_credential_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # the worker zone its syncs run in; None: the main zone
    ca_credential_id: uuid.UUID | None = None
    skip_tls_verify: bool = False
    proxy_direct: bool = False
    collections: RemoteCollections = []
    roles: RemoteRoles = []
    git_mode: GitMode = "tags"
    git_tag: GitTag | None = None
    git_branch: GitBranch | None = None
    version_regex: VersionRegex | None = None
    latest_count: Annotated[int, Field(ge=1, le=1000)] | None = None
    ansible_version: AnsibleVersion | None = None
    prereleases: bool = False
    dependencies: bool = True
    timeout_seconds: Annotated[int, Field(ge=0, le=86400)] = 3600


class RemoteSourcePatch(OwnerPatch, Patch):
    name: DisplayName | None = None
    description: Description | None = None
    project_id: uuid.UUID | None = None
    url: RemoteUrl | None = None
    credential_id: uuid.UUID | None = None
    proxy_credential_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # the worker zone its syncs run in; None: the main zone
    ca_credential_id: uuid.UUID | None = None
    skip_tls_verify: bool | None = None
    proxy_direct: bool | None = None
    collections: RemoteCollections | None = None
    roles: RemoteRoles | None = None
    git_mode: GitMode | None = None
    git_tag: GitTag | None = None
    git_branch: GitBranch | None = None
    version_regex: VersionRegex | None = None
    latest_count: Annotated[int, Field(ge=1, le=1000)] | None = None
    ansible_version: AnsibleVersion | None = None
    prereleases: bool | None = None
    dependencies: bool | None = None
    timeout_seconds: Annotated[int, Field(ge=0, le=86400)] | None = None


class SyncedVersions(BaseModel):
    """A running sync's imported versions, as the worker reports them (library_jobs.file_synced)."""

    versions: list[dict] = Field(max_length=100)


class RemoteSourceOut(OwnerOut):
    id: uuid.UUID
    name: str
    description: str
    kind: str
    project_id: uuid.UUID | None
    url: str
    server_url: str  # where its syncs go: the project's or the Galaxy credential's, else url
    credential_id: uuid.UUID | None
    proxy_credential_id: uuid.UUID | None
    zone_id: uuid.UUID | None = None
    ca_credential_id: uuid.UUID | None
    skip_tls_verify: bool
    proxy_direct: bool
    collections: list[RemoteCollection]
    roles: list[RemoteRole] = []
    git_mode: str = "tags"
    git_tag: str | None = None
    git_branch: str | None = None
    version_regex: str | None
    latest_count: int | None
    ansible_version: str | None
    prereleases: bool
    dependencies: bool
    timeout_seconds: int
    sync_job_id: uuid.UUID | None
    sync_status: str | None
    sync_error: str | None
    synced_at: datetime | None
    sync_started_at: datetime | None = None  # the list's: when the latest sync started (while it waits: was asked)
    created_at: datetime


# --- groups and grants ------------------------------------------------------------

ROLE_PATTERN = "^(viewer|use|operator|tester|editor|admin|removal)$"
Removes = Annotated[list[Annotated[str, Field(pattern="^(view|use|run|test|edit)$")]], Field(max_length=5)]
SCOPE_PATTERN = (
    "^(organization|team|folder|template|credential|gateway|inventory|project|execution_environment|namespace)$"
)


DirectoryGroups = Annotated[list[Annotated[str, Field(min_length=1, max_length=255)]], Field(max_length=50)]


class UserGroupIn(In):
    organization_id: uuid.UUID
    name: DisplayName
    description: str = ""
    directory_groups: DirectoryGroups = []  # the provider's groups whose members are in it


class UserGroupPatch(Patch):
    name: DisplayName | None = None
    description: str | None = None
    directory_groups: DirectoryGroups | None = None


class UserGroupOut(Out):
    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str
    directory_groups: list[str] = []
    created_at: datetime
    access: Access = []
    member_count: int | None = None  # in the list


class MemberIn(In):
    username: Annotated[str, BeforeValidator(_lower), Field(max_length=63)]


class MemberOut(BaseModel):
    user_id: uuid.UUID
    username: str
    name: str
    source: str  # "local" (added by hand) or "oidc" (from the provider's groups at sign-in)


class OrgMemberGroup(BaseModel):
    id: uuid.UUID
    name: str
    source: str  # as MemberOut's


class OrgMemberOut(BaseModel):
    """A member of an organization: in one of its groups, or with a role of their own in it."""

    user_id: uuid.UUID
    username: str
    name: str
    disabled: bool
    last_login_at: datetime | None  # for organization admins only
    groups: list[OrgMemberGroup]
    roles: list[GrantOut]  # their own, not their groups'


class GrantIn(In):
    """A role for a user (user_id or username) or a group on a scope, or sharing it with a team (grantee_team_id,
    role "use"); role "removal" takes the capabilities in removes away from the user or group instead."""

    role: str = Field(pattern=ROLE_PATTERN)
    removes: Removes | None = None
    scope_type: str = Field(pattern=SCOPE_PATTERN)
    scope_id: uuid.UUID
    user_id: uuid.UUID | None = None
    username: Annotated[str | None, BeforeValidator(_lower), Field(max_length=63)] = None
    group_id: uuid.UUID | None = None
    grantee_team_id: uuid.UUID | None = None


class GrantItem(In):
    """One grant of a batch: a user (user_id or username), a group or a team, and the role."""

    role: str = Field(pattern=ROLE_PATTERN)
    removes: Removes | None = None
    user_id: uuid.UUID | None = None
    username: Annotated[str | None, BeforeValidator(_lower), Field(max_length=63)] = None
    group_id: uuid.UUID | None = None
    grantee_team_id: uuid.UUID | None = None


class GrantsIn(In):
    scope_type: str = Field(pattern=SCOPE_PATTERN)
    scope_id: uuid.UUID
    grants: list[GrantItem] = Field(min_length=1, max_length=100)


class UserBrief(Out):
    """A user as others see them: for picking whom to grant a role."""

    id: uuid.UUID
    username: str
    name: str


class GrantPatch(Patch):
    role: str | None = Field(default=None, pattern=ROLE_PATTERN)
    removes: Removes | None = None  # empty clears a role's restrictions


class GrantOut(BaseModel):
    id: uuid.UUID
    organization_id: uuid.UUID
    role: str
    removes: list[str] | None = None  # the capabilities taken away
    scope_type: str
    scope_id: uuid.UUID
    user_id: uuid.UUID | None
    username: str | None
    group_id: uuid.UUID | None
    group_name: str | None
    grantee_team_id: uuid.UUID | None = None  # shared with this team
    grantee_team_name: str | None = None
    inherited: bool = False  # from a scope above the one asked for
    user_display_name: str | None = None  # the user's full name, if set
    group_member_count: int | None = None
    scope_name: str | None = None  # the name of the scope the grant is on (organization, team, folder, ...)


# --- credentials ---------------------------------------------------------------


# ssh: machine credentials for hosts and groups. scm: source control, for git projects; the
# username is optional there (an SSH URL usually names the user), and there's no become password.
# A proxy without a login in it (that goes in a proxy credential): scheme, host, optional port.
PROXY_URL_RE = re.compile(r"^https?://[A-Za-z0-9.-]+(:[0-9]{1,5})?/?$")
Certificates = Annotated[str, Field(max_length=262144)]
# A credential's URL: checked per kind in the routes (a proxy's has no login and no path).
CredentialUrl = Annotated[str, Field(max_length=300, pattern=r"^(https?|smtps?|smtp\+insecure)://[^\s]+$")]

CREDENTIAL_KINDS = "^(ssh|scm|proxy|ca|galaxy|netbox|foreman|aws|checkmk|environment|smtp|entra|vault|registry)$"
# An environment credential's entries: variable names as the shell takes them. Names that would change how
# Ansible, Python or the shell behave are refused (ANSIBLE_*, PYTHON*, LD_*, PATH, HOME, …): a credential
# could otherwise turn off the sync's safety settings. The variables netbox credentials set are refused too.
# Of Glodrik's own, those of the glodrik.platform collection are allowed: a job may configure Glodrik with it.
ENV_NAME_RE = re.compile(r"^[A-Za-z_][A-Za-z0-9_]{0,127}$")
RESERVED_ENV_RE = re.compile(
    r"^(ANSIBLE_.*|PYTHON.*|LD_.*|PATH|HOME|USER|SHELL|TMPDIR|PWD|LANG|LC_.*|SSL_CERT_.*|REQUESTS_CA_BUNDLE"
    r"|CURL_CA_BUNDLE|(HTTPS?|NO|ALL)_PROXY|(https?|no|all)_proxy|NETBOX_API|NETBOX_TOKEN"
    r"|GLODRIK_(?!(URL|TOKEN|USERNAME|PASSWORD|VALIDATE_CERTS|CA_FILE)$).*)$"
)
ENV_ENTRIES_MAX = 50
# Machine credentials need a name-like username (checked per kind in the routes); source control and proxy
# logins may be e-mail addresses or DOMAIN\\user.
LOGIN_RE = re.compile(r"^[^\s:]{1,63}$")
# Windows: user, DOMAIN\\user or user@DOMAIN, spaces included. Same as glodrik-worker's spec.py.
WINDOWS_USER_RE = re.compile(r'^[^\x00-\x1f"/:;|=,+*?<>\[\]]{1,255}$')
OptionalName = Annotated[
    str,
    AfterValidator(lambda v: v if v == "" or LOGIN_RE.match(v) else _match(WINDOWS_USER_RE, "username")(v)),
]


def _env_name(v: str) -> str:
    _match(ENV_NAME_RE, "name")(v)
    if RESERVED_ENV_RE.match(v):
        raise ValueError(f"{v} is set by Glodrik and can't be part of a credential")
    return v


class EnvironmentEntryIn(In):
    """value: a variable's value, or a file's content (the variable names the file's path). Left out on a
    change, the stored value of the entry of that name stays."""

    name: Annotated[str, AfterValidator(_env_name)]
    file: bool = False
    value: Secret | None = None


Environment = Annotated[list[EnvironmentEntryIn], Field(max_length=ENV_ENTRIES_MAX)]


class EnvironmentEntryOut(BaseModel):
    name: str
    file: bool


class ConnectionSettings(In):
    """How a machine credential's hosts are connected to; what's left out comes from their variables (which win), else
    the default. type: psrp and winrm are Ansible's connections over WinRM. port: for every platform; the others for
    Windows only, shell_type (the host's OpenSSH DefaultShell) for its SSH."""

    type: Literal["psrp", "winrm", "ssh"] | None = None
    port: Port | None = None
    protocol: Literal["https", "http"] | None = None
    auth: Literal["negotiate", "kerberos", "ntlm", "credssp", "basic", "certificate"] | None = None
    cert_validation: bool | None = None
    message_encryption: Literal["auto", "always", "never"] | None = None
    shell_type: Literal["cmd", "powershell"] | None = None
    # Kerberos: asked for tickets, also through the hosts' gateways; DNS finds them if left out.
    domain_controllers: list[Address] | None = Field(default=None, max_length=10)


Platform = Literal["unix", "windows"]


Askable = Literal["password", "become_password", "ssh_key_passphrase"]  # models.ASKABLE


class CredentialIn(OwnerIn, In):
    name: Name
    kind: str = Field(default="ssh", pattern=CREDENTIAL_KINDS)
    username: OptionalName = ""
    url: CredentialUrl | None = None  # proxy, galaxy
    auth_url: CredentialUrl | None = None  # galaxy: Automation Hub's SSO token URL
    certificates: Certificates | None = None  # ca: PEM; smtp: the server's CA, besides the system's; Windows: hosts' CA
    platform: Platform | None = None  # ssh: unix if left out
    connection: ConnectionSettings | None = None  # ssh
    environment: Environment | None = None  # environment
    ssh_private_key: Secret | None = None
    password: Secret | None = None
    become_password: Secret | None = None
    ssh_key_passphrase: Secret | None = None
    client_certificate: Secret | None = None  # Windows: PEM, the certificate and its private key
    # Machine credentials: secrets each launch enters instead of storing them.
    ask_at_launch: list[Askable] = Field(default=[], max_length=3)


class CredentialPatch(OwnerPatch, Patch):
    name: Name | None = None
    username: OptionalName | None = None
    url: CredentialUrl | None = None
    auth_url: CredentialUrl | None = None
    certificates: Certificates | None = None
    platform: Platform | None = None
    connection: ConnectionSettings | None = None  # replaces all its settings
    environment: Environment | None = None  # replaces the entries
    ssh_private_key: Secret | None = None
    password: Secret | None = None
    become_password: Secret | None = None
    ssh_key_passphrase: Secret | None = None
    client_certificate: Secret | None = None
    ask_at_launch: list[Askable] | None = Field(default=None, max_length=3)  # a stored secret named here goes


class CredentialOut(OwnerOut):
    id: uuid.UUID
    name: str
    kind: str
    username: str
    url: str | None
    auth_url: str | None
    certificates: str | None
    platform: str | None
    connection: ConnectionSettings | None
    environment: list[EnvironmentEntryOut] | None
    has_ssh_private_key: bool
    has_password: bool
    has_become_password: bool
    has_ssh_key_passphrase: bool
    has_client_certificate: bool
    ask_at_launch: list[str]
    created_at: datetime
    updated_at: datetime
    use_count: int | None = None  # in the list: how many places it's set (GET /credentials/{id}/usage), seen or not


class CredentialUse(BaseModel):
    """Where a credential is set: kind (organization, team, project, template, inventory_source, host, group,
    execution_environment, notifier), as what (role: "default machine credential", "proxy", ...)."""

    kind: str
    id: uuid.UUID
    name: str
    role: str
    inventory_id: uuid.UUID | None = None  # a host's, group's or inventory source's


class CredentialUsage(BaseModel):
    uses: list[CredentialUse]
    hidden: int = 0  # places the user can't see


# --- gateways ------------------------------------------------------------------


GatewayMembers = Annotated[list[uuid.UUID], Field(max_length=100)]


class GatewayIn(OwnerIn, In):
    """kind gateway: an address and port, maybe reached through another (via_id); kind group: its gateways
    (member_ids), each job going through one it reaches."""

    name: Name
    kind: Literal["gateway", "group"] = "gateway"
    address: Address | None = None
    port: Port | None = None
    via_id: uuid.UUID | None = None
    member_ids: GatewayMembers = []


class GatewayPatch(OwnerPatch, Patch):
    name: Name | None = None
    address: Address | None = None
    port: Port | None = None
    via_id: uuid.UUID | None = None
    member_ids: GatewayMembers | None = None


class GatewayOut(OwnerOut):
    id: uuid.UUID
    name: str
    kind: str
    address: str | None
    port: int | None
    via_id: uuid.UUID | None
    member_ids: list[uuid.UUID] = []


# --- execution environments ------------------------------------------------------

# An image reference as podman takes it: [registry[:port]/]path[:tag][@sha256:digest], no scheme, no spaces.
IMAGE_RE = re.compile(
    r"^[a-z0-9]([a-z0-9._-]*[a-z0-9])?(:[0-9]{1,5})?(/[a-z0-9]([a-z0-9._/-]*[a-z0-9])?)*"
    r"(:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(@sha256:[0-9a-f]{64})?$"
)
Image = Annotated[str, Field(max_length=1024), AfterValidator(_match(IMAGE_RE, "image"))]
PULL_PATTERN = "^(missing|always|never)$"


class ExecutionEnvironmentIn(OwnerIn, In):
    name: Name
    description: Description = ""
    image: Image
    pull: str = Field(default="missing", pattern=PULL_PATTERN)
    registry_credential_id: uuid.UUID | None = None


class ExecutionEnvironmentPatch(OwnerPatch, Patch):
    name: Name | None = None
    description: Description | None = None
    image: Image | None = None
    pull: str | None = Field(default=None, pattern=PULL_PATTERN)
    registry_credential_id: uuid.UUID | None = None


class Collection(BaseModel):
    name: str
    version: str | None = None


class Inspection(BaseModel):
    """What a worker found in the image: its digest, versions, collections (by name, the first on Ansible's
    path), tools (ansible-runner, ssh, setsid, sshpass, git: there or not) and the OS."""

    digest: str | None = None
    python: str | None = None
    ansible_core: str | None = None
    ansible_runner: str | None = None
    collections: list[Collection] = []
    tools: dict[str, bool] = {}
    os: str | None = None


class ExecutionEnvironmentOut(OwnerOut):
    """missing: what jobs need and the image lacks (ansible-core, ansible-runner, ssh), from the latest inspection."""

    id: uuid.UUID
    name: str
    description: str
    image: str
    pull: str
    built_in: bool
    registry_credential_id: uuid.UUID | None
    inspection: Inspection | None
    inspection_status: str | None
    inspection_error: str | None
    inspection_worker: str | None
    inspected_at: datetime | None
    missing: list[str] = []
    use_count: int | None = None  # in the list: how many templates and inventory sources use it, seen or not
    created_at: datetime
    updated_at: datetime


class EnvironmentWorker(BaseModel):
    """A worker that runs playbooks, and whether it has the image (and which digest)."""

    name: str
    state: str
    has_image: bool
    digest: str | None


class ProjectUse(BaseModel):
    id: uuid.UUID
    name: str
    kind: str  # template, inventory_source or remote_source
    path: str  # a template's playbook, an inventory source's path in the project, a remote source's role
    inventory_id: uuid.UUID | None = None  # an inventory source's


class ProjectUsage(BaseModel):
    uses: list[ProjectUse]
    hidden: int = 0  # templates, inventory sources and remote sources the user can't see


class InventoryUse(BaseModel):
    """A template using an inventory, with its playbook."""

    id: uuid.UUID
    name: str
    playbook: str


class InventoryUsage(BaseModel):
    uses: list[InventoryUse]
    hidden: int = 0  # templates the user can't see


class EnvironmentUse(BaseModel):
    id: uuid.UUID
    name: str
    kind: str  # template or inventory_source; organization or team: as their default
    inventory_id: uuid.UUID | None = None  # an inventory source's


class EnvironmentUsage(BaseModel):
    uses: list[EnvironmentUse]
    hidden: int = 0  # places the user can't see


class InspectionIn(In):
    """A worker's inspection: ok with what it found, or failed with why (pulling or running the image)."""

    status: str = Field(pattern="^(ok|failed)$")
    inspection: Inspection | None = None
    error: Annotated[str, Field(max_length=10000)] | None = None


class WorkerImage(BaseModel):
    image: Annotated[str, Field(max_length=1024)]
    digest: Annotated[str, Field(max_length=100)] | None = None


class GatewayCheckIn(BaseModel):
    """A worker's check of a gateway: its sshd answered (ok), or why not, and how long it took."""

    gateway_id: uuid.UUID
    ok: bool
    error: Annotated[str, Field(max_length=255)] | None = None
    seconds: Annotated[float, Field(ge=0)] | None = None


class GatewayTarget(Out):
    """A gateway a worker checks: one it connects to directly (not reached through another)."""

    id: uuid.UUID
    address: str
    port: int


# --- inventories ---------------------------------------------------------------


class InventoryIn(OwnerIn, In):
    name: Name
    description: str = ""
    vars: InventoryVars = {}  # the hand-made layer for "all"
    gateway_id: uuid.UUID | None = None  # for hosts that get none from themselves or their groups
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)


class InventoryPatch(OwnerPatch, Patch):
    name: Name | None = None
    description: str | None = None
    vars: InventoryVars | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)


class SourceSummary(BaseModel):
    """An inventory's source as the inventories list shows it; sync_started_at: when its latest sync started
    (while it waits: was requested)."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    name: str
    sync_status: str | None
    sync_error: str | None
    sync_job_id: uuid.UUID | None
    synced_at: datetime | None
    sync_started_at: datetime | None = None


class SourceVars(BaseModel):
    """A source's group_vars/all: its layer of the inventory's variables, in source order (position)."""

    id: uuid.UUID
    name: str
    position: int
    vars: dict[str, Any]


class InventoryOut(OwnerOut):
    """manual_host_count: the hosts made by hand (also those sources report too); sources: in their order;
    vars: its own variables for "all", vars_in_effect: merged with its sources' (GET of one inventory)."""

    id: uuid.UUID
    name: str
    description: str
    host_count: int = 0
    group_count: int = 0
    manual_host_count: int = 0
    disabled_host_count: int = 0  # left out of jobs: switched off, or disabled by a source
    sources: list[SourceSummary] = []
    vars: dict[str, Any] = {}  # its own, hand-made
    gateway_id: uuid.UUID | None = None  # set by hand
    zone_id: uuid.UUID | None = None  # set by hand
    # glodrik_credential and glodrik_gateway in a source's "all" variables, for hosts that get none otherwise.
    sourced_credential: SourcedRef | None = None
    sourced_gateway: SourcedRef | None = None
    sourced_zone: SourcedRef | None = None
    vars_in_effect: dict[str, Any] | None = None  # with the sources' layers; only for one inventory
    source_vars: list[SourceVars] | None = None  # the sources' layers that set any, in order; only for one inventory


class HostIn(In):
    name: HostName
    address: Address
    port: Port | None = None  # its groups', its credential's, or its connection's default (SSH: 22)
    vars: HostVars = {}
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)
    enabled: bool = True


class HostPatch(Patch):
    name: HostName | None = None
    address: Address | None = None
    port: Port | None = None
    vars: HostVars | None = None
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)
    enabled: bool | None = None


class HostsEnabledIn(In):
    """Switch these hosts of the inventory on or off by hand."""

    ids: list[uuid.UUID] = Field(min_length=1, max_length=10000)
    enabled: bool


class SourceRef(BaseModel):
    id: uuid.UUID
    name: str


class SourcedRef(BaseModel):
    """A credential or gateway an inventory source sets (glodrik_credential, glodrik_gateway): it beats the one set
    by hand, which stays for when the source no longer sets it."""

    id: uuid.UUID
    source: SourceRef


class HostOut(Out):
    """Address, port and vars as in effect, from all layers. manual: made
    by hand; sources: the sources reporting it, in order. While a source reports it, only credential_id,
    gateway_id and enabled can change. enabled: switched on by hand; disabled_by: the sources whose enabled
    variable disables it. Jobs leave it out unless it's enabled and no source disables it."""

    id: uuid.UUID
    name: str
    address: str
    port: int | None  # None: its groups' or credential's, or its connection's default
    vars: dict[str, Any]
    credential_id: uuid.UUID | None  # set by hand
    gateway_id: uuid.UUID | None
    zone_id: uuid.UUID | None
    sourced_credential: SourcedRef | None = None
    sourced_gateway: SourcedRef | None = None
    sourced_zone: SourcedRef | None = None
    manual: bool = True
    sources: list[SourceRef] = []
    enabled: bool = True
    disabled_by: list[SourceRef] = []
    host_request_token: bool = False  # it has a token for host requests (shown once when made, or handed by a job)


class GroupIn(In):
    name: GroupName
    hosts: list[HostName] = []
    children: list[GroupName] = []
    vars: InventoryVars = {}
    priority: int | None = None
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)


class GroupPatch(Patch):
    name: GroupName | None = None
    hosts: list[HostName] | None = None
    children: list[GroupName] | None = None
    vars: InventoryVars | None = None
    priority: int | None = None
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # a worker zone (admins make them under Topology)


class GroupOut(Out):
    """hosts and children: from every claim. sourced_hosts and sourced_children: those a source put there,
    which can't be removed by hand. vars and priority as for hosts."""

    id: uuid.UUID
    name: str
    hosts: list[str]
    children: list[str]
    vars: dict[str, Any]
    priority: int | None
    credential_id: uuid.UUID | None  # set by hand
    gateway_id: uuid.UUID | None
    zone_id: uuid.UUID | None
    sourced_credential: SourcedRef | None = None
    sourced_gateway: SourcedRef | None = None
    sourced_zone: SourcedRef | None = None
    manual: bool = True
    sources: list[SourceRef] = []
    sourced_hosts: list[str] = []
    sourced_children: list[str] = []


# --- inventory sources ---------------------------------------------------------

SourceKind = Literal["project", "netbox", "foreman", "aws", "checkmk"]


# A host variable, or a dotted path into one (status.power_state), that says whether a host is enabled.
EnabledVar = Annotated[str, Field(max_length=255, pattern=r"^([A-Za-z_][A-Za-z0-9_]*(\.[A-Za-z0-9_-]+)*)?$")]
EnabledValue = Annotated[str, Field(max_length=255)]


# Same rules as glodrik-worker's spec.py: https, http, ssh or scp-like user@host:path, never an option.
GIT_URL_RE = re.compile(r"^(https?://|ssh://|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:)[^\s]+$")
GIT_REF_RE = re.compile(r"^[A-Za-z0-9._][A-Za-z0-9._/-]{0,254}$")
GitUrl = Annotated[str, Field(max_length=2048), AfterValidator(_match(GIT_URL_RE, "git URL"))]
GitRef = Annotated[str, AfterValidator(_match(GIT_REF_RE, "branch, tag or commit"))]


def _source_limit(v: str) -> str:
    """ansible-inventory's --limit: empty for none."""
    v = v.strip()
    if len(v) > 10_000 or any(ord(c) < 32 for c in v):
        raise ValueError("invalid limit")
    return v


SourceLimit = Annotated[str, AfterValidator(_source_limit)]


class InventorySourceIn(In):
    name: Name
    description: Description = ""
    # Without a project: the plugin of the kind, with its options and a credential of the kind (source_types.py).
    kind: SourceKind = "project"
    options: Vars = {}
    project_id: uuid.UUID | None = None
    path: SourcePath | None = None  # a file, a directory, a plugin configuration, or "/" for the whole project
    branch: GitRef | None = None  # of a git project that allows a branch per template; None: the project's
    limit: SourceLimit = ""  # the hosts it holds, as an Ansible pattern; "": all
    verbosity: Verbosity = 0
    execution_environment_id: uuid.UUID | None = None  # None: Glodrik's management EE
    credential_ids: list[uuid.UUID] = Field(default=[], max_length=20)
    # For the project's vaulted files ansible-inventory reads (group_vars beside the path, say).
    vault_credential_ids: list[uuid.UUID] = Field(default=[], max_length=VAULTS_MAX)
    proxy_credential_id: uuid.UUID | None = None
    ca_credential_id: uuid.UUID | None = None
    sync_after_project: bool = False
    keep_if_unread: bool = False
    update_on_launch: bool = False
    update_cache_seconds: int = Field(default=0, ge=0, le=86400 * 7)
    timeout_seconds: int = Field(default=300, ge=0, le=86400)
    enabled_var: EnabledVar = ""
    enabled_value: EnabledValue = ""
    # For the hosts it reports that get none from themselves or their groups; glodrik_credential and glodrik_gateway
    # in its variables win.
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # the worker zone its syncs run in; None: the main zone


class InventorySourcePatch(Patch):
    name: Name | None = None
    description: Description | None = None
    project_id: uuid.UUID | None = None
    path: SourcePath | None = None
    options: Vars | None = None
    branch: GitRef | None = None
    limit: SourceLimit | None = None
    verbosity: Verbosity | None = None
    execution_environment_id: uuid.UUID | None = None
    credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=20)
    vault_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=VAULTS_MAX)
    proxy_credential_id: uuid.UUID | None = None
    ca_credential_id: uuid.UUID | None = None
    sync_after_project: bool | None = None
    keep_if_unread: bool | None = None
    update_on_launch: bool | None = None
    update_cache_seconds: int | None = Field(default=None, ge=0, le=86400 * 7)
    timeout_seconds: int | None = Field(default=None, ge=0, le=86400)
    enabled_var: EnabledVar | None = None
    enabled_value: EnabledValue | None = None
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None  # the worker zone its syncs run in; None: the main zone


class InventorySourceOut(Out):
    """host_count: hosts it reports; exclusive_host_count: those only it holds, which removing it deletes."""

    id: uuid.UUID
    inventory_id: uuid.UUID
    name: str
    description: str
    position: int
    kind: str
    options: dict[str, Any]
    project_id: uuid.UUID | None
    path: str
    branch: str | None
    limit: str
    verbosity: int
    execution_environment_id: uuid.UUID | None
    credential_ids: list[uuid.UUID]
    vault_credential_ids: list[uuid.UUID]
    proxy_credential_id: uuid.UUID | None
    ca_credential_id: uuid.UUID | None
    sync_after_project: bool
    keep_if_unread: bool
    update_on_launch: bool
    update_cache_seconds: int
    timeout_seconds: int
    enabled_var: str
    enabled_value: str
    credential_id: uuid.UUID | None = None
    gateway_id: uuid.UUID | None = None
    zone_id: uuid.UUID | None = None
    revision: str | None
    synced_at: datetime | None
    sync_job_id: uuid.UUID | None
    sync_status: str | None
    sync_error: str | None
    host_count: int = 0
    exclusive_host_count: int = 0
    sync_step: SyncStep | None = None  # while its sync runs, as for projects
    created_at: datetime


class SourceOrderIn(In):
    """The inventory's sources in their new order: every one, once."""

    ids: list[uuid.UUID] = Field(min_length=1, max_length=100)


# --- projects ----------------------------------------------------


CacheSeconds = Annotated[int, Field(ge=0, le=86400)]
SyncTimeout = Annotated[int, Field(ge=0, le=86400)]  # seconds, 0: none
JobTimeout = Annotated[int, Field(ge=0, le=604800)]  # seconds, 0: none


class Submodule(In):
    """A submodule as synced: its path in the repository and its commit (module: the worker's clone of it)."""

    path: str = Field(min_length=1, max_length=1024)
    commit: str = Field(pattern=r"^[0-9a-f]{40}([0-9a-f]{24})?$")
    module: str = Field(min_length=1, max_length=1024)

    @field_validator("path", "module")
    @classmethod
    def _relative(cls, v: str) -> str:
        parts = v.split("/")
        if v.startswith("/") or any(x in ("", ".", "..") for x in parts) or "\\" in v or "\0" in v:
            raise ValueError("must be a relative path without . or ..")
        return v


class ProjectIn(OwnerIn, In):
    """git: url, optional branch and credential (kind scm). local: path on the worker."""

    name: Name
    description: Description = ""
    kind: str | None = Field(default=None, pattern="^(git|local)$")  # default: local with a path, else git
    path: str | None = Field(default=None, min_length=1)
    url: GitUrl | None = None
    branch: GitRef | None = None
    credential_id: uuid.UUID | None = None
    update_on_launch: bool = False
    update_cache_seconds: CacheSeconds = 0
    allow_branch_override: bool = False
    sync_on_push: bool = False
    track_submodules: bool = False
    lfs: bool = False
    skip_tls_verify: bool = False
    proxy_direct: bool = False
    sync_timeout_seconds: SyncTimeout = 300
    install_requirements: bool = True
    proxy_credential_id: uuid.UUID | None = None
    ca_credential_id: uuid.UUID | None = None


class ProjectPatch(OwnerPatch, Patch):
    name: Name | None = None
    description: Description | None = None
    path: str | None = Field(default=None, min_length=1)
    url: GitUrl | None = None
    branch: GitRef | None = None
    credential_id: uuid.UUID | None = None
    update_on_launch: bool | None = None
    update_cache_seconds: CacheSeconds | None = None
    allow_branch_override: bool | None = None
    sync_on_push: bool | None = None
    track_submodules: bool | None = None
    lfs: bool | None = None
    skip_tls_verify: bool | None = None
    proxy_direct: bool | None = None
    sync_timeout_seconds: SyncTimeout | None = None
    install_requirements: bool | None = None
    proxy_credential_id: uuid.UUID | None = None
    ca_credential_id: uuid.UUID | None = None


class SyncStep(BaseModel):
    """Where a running sync is: the task of the sync playbook it's at (1-based), out of how many the
    project's last successful sync ran (None: no such sync to go by), and the task's name."""

    step: int
    steps: int | None
    task: str | None


class ProjectOut(OwnerOut):
    id: uuid.UUID
    name: str
    description: str
    kind: str
    path: str | None
    url: str | None
    branch: str | None
    credential_id: uuid.UUID | None
    update_on_launch: bool
    update_cache_seconds: int
    allow_branch_override: bool
    track_submodules: bool
    lfs: bool
    skip_tls_verify: bool
    proxy_direct: bool
    sync_timeout_seconds: int
    install_requirements: bool
    content_revision: str | None
    proxy_credential_id: uuid.UUID | None
    ca_credential_id: uuid.UUID | None
    revision: str | None
    submodules: list[Submodule]  # of the last successful sync
    playbooks: list[str]
    synced_at: datetime | None
    sync_job_id: uuid.UUID | None
    sync_status: str | None
    sync_error: str | None
    synced_branch: str | None  # the branch of the last successful sync: without a branch set, the default
    sync_step: SyncStep | None = None  # only in lists and a project's own view, while its sync runs
    sync_on_push: bool
    webhook_secret_count: int
    # When the latest sync started (while it waits: was requested); in lists and a project's own view.
    sync_started_at: datetime | None = None


# --- folders -------------------------------------------------------------------


class FolderIn(In):
    name: DisplayName
    parent_id: uuid.UUID | None = None  # None: the team's top level
    team_id: uuid.UUID | None = None  # needed at the top level; otherwise the parent's team


class FolderPatch(Patch):
    """Rename or move. A move to another team (of the same organization) takes the subtree along."""

    name: DisplayName | None = None
    parent_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None


class FolderOut(BaseModel):
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    parent_id: uuid.UUID | None
    path: list[str]  # names from the top level down, this folder included
    template_count: int  # directly in this folder (counting only those the user can see)
    access: Access = []


# --- templates -------------------------------------------------------------------


APPLICATION_CREDENTIALS_MAX = 10  # a template's application credentials
# What a template may let a launch choose instead of its own settings (prompt on launch).
Prompt = Literal[
    "inventory",
    "credential",
    "vault_credentials",
    "application_credentials",
    "execution_environment",
    "branch",
    "limit",
    "extra_vars",
    "job_tags",
    "skip_tags",
    "check_mode",
    "diff_mode",
    "verbosity",
    "forks",
    "timeout",
    "start_at_task",
]


def _prompts(v: list[str]) -> list[str]:
    return sorted(set(v))


Prompts = Annotated[list[Prompt], AfterValidator(_prompts)]


HostRequestAuth = Literal["token", "certificate"]


class TemplateIn(In):
    name: DisplayName
    description: Description = ""
    folder_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None  # needed at a team's top level; otherwise the folder's team
    project_id: uuid.UUID
    playbook: Playbook
    branch: GitRef | None = None  # the project must allow a branch per template
    inventory_id: uuid.UUID | None = None  # None: the launch chooses one (the inventory prompt)
    # A machine credential for the hosts that get none from their host or groups.
    credential_id: uuid.UUID | None = None
    # Vault credentials, each a --vault-id for Ansible; their decrypted values are masked in the output.
    vault_credential_ids: list[uuid.UUID] = Field(default=[], max_length=VAULTS_MAX)
    # Application credentials (environment, netbox): their variables and files in the job's environment.
    application_credential_ids: list[uuid.UUID] = Field(default=[], max_length=APPLICATION_CREDENTIALS_MAX)
    execution_environment_id: uuid.UUID | None = (
        None  # None: the team's default, the organization's or the built-in one
    )
    limit: Limit
    prompts: Prompts = []
    delegate_hosts: list[HostPattern] = []
    strict_scope: bool = False
    allow_simultaneous: bool = False  # its jobs may run at the same time
    fact_cache: bool = True  # its jobs get the hosts' stored facts and store what they gather (facts.py)
    extra_vars: Vars = {}
    # A dynamic survey (survey.check checks it) and the YAML it was made from, for editing.
    survey: dict[str, Any] | None = None
    survey_source: SurveySource | None = None
    survey_enabled: bool = True  # off: launches leave the survey out
    timeout_seconds: JobTimeout = 0
    # ansible-playbook's options (models.RUN_OPTIONS); empty, false or 0: Ansible's default.
    job_tags: Tags = ""
    skip_tags: Tags = ""
    check_mode: bool = False
    diff_mode: bool = False
    verbosity: Verbosity = 0
    forks: Forks = 0
    start_at_task: TaskName = ""
    force_handlers: bool = False
    become: bool = False
    webhook_enabled: bool = False  # launch by webhook; its secrets are made apart (webhook-secrets)
    # Host requests (host_requests.py): on or off; their settings are made apart (host-requests), as webhook secrets.
    host_requests_enabled: bool = False


class TemplatePatch(Patch):
    """folder_id moves the template into that folder and its team; team_id with folder_id null to
    another team's top level."""

    name: DisplayName | None = None
    description: Description | None = None
    folder_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    playbook: Playbook | None = None
    branch: GitRef | None = None
    inventory_id: uuid.UUID | None = None
    credential_id: uuid.UUID | None = None
    vault_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=VAULTS_MAX)  # replaces them
    application_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=APPLICATION_CREDENTIALS_MAX)
    execution_environment_id: uuid.UUID | None = None
    limit: Limit | None = None
    prompts: Prompts | None = None
    delegate_hosts: list[HostPattern] | None = None
    strict_scope: bool | None = None
    allow_simultaneous: bool | None = None
    fact_cache: bool | None = None
    extra_vars: Vars | None = None
    survey: dict[str, Any] | None = None  # null: no survey
    survey_source: SurveySource | None = None
    survey_enabled: bool | None = None
    timeout_seconds: JobTimeout | None = None
    job_tags: Tags | None = None
    skip_tags: Tags | None = None
    check_mode: bool | None = None
    diff_mode: bool | None = None
    verbosity: Verbosity | None = None
    forks: Forks | None = None
    start_at_task: TaskName | None = None
    force_handlers: bool | None = None
    become: bool | None = None
    webhook_enabled: bool | None = None
    host_requests_enabled: bool | None = None


class LastJob(Out):
    id: uuid.UUID
    status: str
    created_at: datetime
    finished_at: datetime | None


class RunOptionsOut(BaseModel):
    """models.RUN_OPTIONS: a template's settings, and what a job ran with."""

    job_tags: str = ""
    skip_tags: str = ""
    check_mode: bool = False
    diff_mode: bool = False
    verbosity: int = 0
    forks: int = 0
    start_at_task: str = ""
    force_handlers: bool = False
    become: bool = False


class TemplateOut(RunOptionsOut, Out):
    id: uuid.UUID
    team_id: uuid.UUID
    name: str
    description: str
    folder_id: uuid.UUID | None
    folder_path: list[str] = []  # names of the folder and its parents, from the top level
    last_job: LastJob | None = None
    access: Access = []
    project_id: uuid.UUID
    playbook: str
    # A template that comes with Glodrik ("run_commands"; commands.py), None for the others.
    built_in: str | None = None
    branch: str | None
    inventory_id: uuid.UUID | None
    credential_id: uuid.UUID | None = None
    vault_credential_ids: list[uuid.UUID] = []
    application_credential_ids: list[uuid.UUID] = []
    execution_environment_id: uuid.UUID | None = None  # its own; None: a default
    # What it runs in, and where that's set.
    effective_execution_environment_id: uuid.UUID | None = None
    execution_environment_from: Literal["template", "team", "organization", "built_in"] | None = None
    ee_image: str | None  # the effective execution environment's image
    limit: str
    prompts: list[str] = []
    delegate_hosts: list[str]
    strict_scope: bool = False
    allow_simultaneous: bool = False
    fact_cache: bool = True
    extra_vars: dict[str, Any]
    survey: dict[str, Any] | None = None
    survey_source: str | None = None
    survey_enabled: bool = True
    survey_password_defaults: list[str] = []  # the password questions with a default; never their values
    timeout_seconds: int
    webhook_enabled: bool = False  # launch by webhook
    webhook_secret_count: int = 0
    host_requests_enabled: bool = False
    host_request_auth: str = "token"
    host_request_ca_id: uuid.UUID | None = None
    host_request_match: list[dict[str, str]] = []
    host_request_reported_address: bool = False


class SurveyPasswordDefaultsIn(In):
    """Defaults of a template's password questions, by variable: a value sets it, null removes it; those left out
    stay."""

    defaults: dict[str, Annotated[str, Field(max_length=10_000)] | None] = Field(max_length=200)


class SurveyPasswordDefaultsOut(Out):
    names: list[str]  # the password questions with a default


class SurveyCheckIn(In):
    survey: Any


class SurveyProblem(BaseModel):
    path: str  # pages[1].questions[0].when, or a variable for answers
    message: str


class SurveyCheckOut(BaseModel):
    """The survey in its normal form, or what's wrong with it."""

    survey: dict[str, Any] | None
    problems: list[SurveyProblem]


# --- jobs ----------------------------------------------------------------------


class Choices(In):
    """What a launch chooses instead of the template's settings, each only if the template prompts for it (null:
    the template's). Lists replace the template's ([]: none)."""

    inventory_id: uuid.UUID | None = None
    credential_id: uuid.UUID | None = None
    vault_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=VAULTS_MAX)
    application_credential_ids: list[uuid.UUID] | None = Field(default=None, max_length=APPLICATION_CREDENTIALS_MAX)
    execution_environment_id: uuid.UUID | None = None
    branch: GitRef | None = None
    timeout_seconds: JobTimeout | None = None
    job_tags: Tags | None = None
    skip_tags: Tags | None = None
    check_mode: bool | None = None
    diff_mode: bool | None = None
    verbosity: Verbosity | None = None
    forks: Forks | None = None
    start_at_task: TaskName | None = None


# Machine credentials' secrets asked at launch: {credential id: {secret: value}}
# (POST /templates/{id}/asked-credentials).
CredentialSecrets = Annotated[dict[uuid.UUID, dict[Askable, Secret]], Field(max_length=100)]


class AskedCredential(Out):
    """A machine credential that asks secrets at launch, and which."""

    id: uuid.UUID
    name: str
    ask_at_launch: list[str]


class AskedPreviewIn(In):
    """What of an unsaved template decides which machine credentials ask secrets at launch."""

    template_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    folder_id: uuid.UUID | None = None
    inventory_id: uuid.UUID
    credential_id: uuid.UUID | None = None


class LaunchIn(Choices):
    """limit and extra_vars only if the template prompts for them; survey: the answers if it has a survey (they
    win over extra_vars)."""

    limit: Limit | None = None
    extra_vars: Vars = {}
    survey: dict[str, Any] = {}
    credential_secrets: CredentialSecrets = {}


class RelaunchIn(In):
    """same: the job's own commit; latest: what a launch runs now (syncing first if the project updates
    on launch or the template has a branch of its own)."""

    revision: str = Field(default="same", pattern="^(same|latest)$")
    # failed: only on the hosts that failed or were unreachable in the job (a playbook job's), as its limit.
    hosts: Literal["all", "failed"] = "all"
    credential_secrets: CredentialSecrets = {}  # entered again: a job doesn't keep them


class HostMatchRule(In):
    """A rule for client certificates: the field that names the host and the value it must have, with the host's
    variables as {{ name }} (host_requests.py)."""

    field: Literal["san_dns", "san_ip", "subject_cn"]
    value: Annotated[str, Field(min_length=1, max_length=253), AfterValidator(host_requests.check_rule_value)]


class HostRequestsIn(In):
    """A template's host request settings; what's left out stays. ca_id goes with certificate."""

    auth: HostRequestAuth | None = None
    ca_id: uuid.UUID | None = None
    match: list[HostMatchRule] | None = Field(default=None, min_length=1, max_length=host_requests.MAX_RULES)
    reported_address: bool | None = None


class HostRequestsOut(Out):
    """Host requests of a template: the URL hosts call (None: the host request address isn't set, or the API has no
    GLODRIK_HOST_REQUEST_SECRET, so the proxy's port isn't set up: ready says which), and its settings."""

    url: str | None
    ready: bool
    enabled: bool
    auth: str
    ca_id: uuid.UUID | None
    match: list[HostMatchRule]
    reported_address: bool


class HostRequestToken(Out):
    """A host's new token for host requests, in this answer only."""

    token: str


class HostRequestInfo(Out):
    """What a host request's job came from (models.Job.host_request): the host, where it connected (None: the
    inventory's address), how the host proved who it is, and the variables its request gave."""

    host: str
    address: str | None = None
    auth: str
    vars: list[str] = []


class TemplateCopyIn(In):
    """A copy in the same team: its name, and its folder (None: the team's top level)."""

    name: DisplayName
    folder_id: uuid.UUID | None = None


class ObjectCopyIn(In):
    """A copy with the same owner: an inventory, project, credential, gateway, execution environment or notifier."""

    name: Name


class JobOut(RunOptionsOut, Out):
    id: uuid.UUID
    number: int
    kind: str
    # manual, relaunch, webhook (a push, or its template's webhook), launch (the sync a launch waits for), project
    # (an inventory sync after its project's sync brought a new commit), schedule, host_request
    trigger: str
    webhook_info: JobWebhookOut | None = None  # launched by its template's webhook
    host_request: HostRequestInfo | None = None  # launched by a host request (relaunches keep it)
    commit_status: CommitStatusOut | None = None  # one job only: what its commit was last told
    schedule_id: uuid.UUID | None = None
    schedule_name: str | None = None
    playbook: str | None = None  # the template's at launch
    ee_image: str | None = None
    execution_environment_id: uuid.UUID | None = None
    project_id: uuid.UUID | None
    project_revision: str | None
    project_branch: str | None
    project_submodules: list[Submodule]
    project_content_revision: str | None
    timeout_seconds: int
    strict_scope: bool | None = None  # a playbook job's scope: true only the planned hosts
    fact_cache: bool = False  # a playbook job: it got and stored the hosts' facts
    assigned_worker: str | None
    pending_reason: str | None
    no_worker_since: datetime | None = None  # while no worker can take it; it ends after the dispatcher's limit
    step: str | None = None  # a running job's, before its output starts: what its worker does
    step_started_at: datetime | None = None
    cancel_requested_at: datetime | None
    canceled_by: str | None
    warnings: list[str]
    sync_job_id: uuid.UUID | None
    # The inventory syncs a launch waits for (or waited for), besides its project sync.
    inventory_sync_ids: list[uuid.UUID] = []
    organization_id: uuid.UUID
    team_id: uuid.UUID | None
    template_id: uuid.UUID | None
    template_name: str
    inventory_id: uuid.UUID | None
    inventory_source_id: uuid.UUID | None = None
    # An inventory sync's: hosts_added, hosts_changed, hosts_removed, groups_added, … and warnings.
    inventory_changes: dict[str, Any] | None = None
    # The Library's jobs: an import's namespace, a sync's remote source and what it brought (library_jobs.py).
    library_namespace_id: uuid.UUID | None = None
    library_remote_source_id: uuid.UUID | None = None
    library_result: dict[str, Any] | None = None
    launched_by: str | None
    status: str
    limit: str | None
    extra_vars: dict[str, Any]
    secret_var_names: list[str] = []  # secret survey answers, not in extra_vars
    rc: int | None
    ee_digest: str | None
    scope: list[str]
    error: str | None
    worker: str | None
    event_count: int | None
    certificate_issued_at: datetime | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    summarized_at: datetime | None
    output_deleted_at: datetime | None  # events deleted after the retention period; summaries remain
    # An external run's (kind "external"): where and how it ran, as its callback plugin reported it.
    external: dict[str, Any] | None = None


# --- external runs (external.py) -----------------------------------------------


class ReportTokenIn(In):
    team_id: uuid.UUID
    name: DisplayName


class ReportTokenOut(Out):
    id: uuid.UUID
    organization_id: uuid.UUID
    team_id: uuid.UUID
    name: str
    created_by: str | None
    created_at: datetime
    last_used_at: datetime | None


class ReportTokenCreated(ReportTokenOut):
    token: str  # shown once


Short = Annotated[str, Field(max_length=255)]


class GitInfo(BaseModel):
    commit: Annotated[str, Field(max_length=64)] | None = None
    branch: Short | None = None
    remote: Annotated[str, Field(max_length=1024)] | None = None  # without a login
    dirty: bool | None = None  # uncommitted changes


class ExternalRunIn(BaseModel):
    """What the callback plugin knows when the playbook starts. Unknown fields are ignored (newer plugins)."""

    playbook: Annotated[str, Field(min_length=1, max_length=1024)]
    controller: Short  # the machine ansible-playbook runs on
    user: Short = ""  # who runs it there
    cwd: Annotated[str, Field(max_length=1024)] = ""
    ansible_version: Annotated[str, Field(max_length=64)] = ""
    plugin_version: Annotated[str, Field(max_length=64)] = ""
    check_mode: bool = False
    diff: bool = False
    limit: Annotated[str, Field(max_length=4096)] | None = None
    tags: Annotated[list[Short], Field(max_length=100)] = []
    skip_tags: Annotated[list[Short], Field(max_length=100)] = []
    inventories: Annotated[list[Annotated[str, Field(max_length=1024)]], Field(max_length=20)] = []
    git: GitInfo | None = None


class ExternalRunOut(BaseModel):
    id: uuid.UUID
    number: int
    url: str | None  # the run's page, with GLODRIK_URL


class ExternalEventsIn(BaseModel):
    """A batch of ansible-runner-shaped events (the worker's format); none: the run is still alive."""

    events: Annotated[list[dict[str, Any]], Field(max_length=1000)] = []


class ExternalFinishIn(BaseModel):
    status: Literal["successful", "failed", "canceled", "error"]
    rc: int | None = None
    event_count: Annotated[int, Field(ge=0)] | None = None
    error: Annotated[str, Field(max_length=4000)] | None = None


# --- personal API tokens and test runs (testruns.py) -----------------------------


class ApiTokenIn(In):
    name: DisplayName
    expires_days: Annotated[int, Field(ge=1, le=3650)] | None = 90  # None: never


class ApiTokenOut(Out):
    id: uuid.UUID
    name: str
    created_at: datetime
    expires_at: datetime | None
    last_used_at: datetime | None


class ApiTokenCreated(ApiTokenOut):
    token: str  # shown once


class UploadInfo(BaseModel):
    sha256: Annotated[str, Field(pattern="^[0-9a-f]{64}$")]
    size: Annotated[int, Field(gt=0)]
    files: Annotated[int, Field(ge=0)] = 0


class TestRunIn(In):
    """A test run of a working copy: what a template would hold, and where the copy comes from."""

    inventory_id: uuid.UUID
    team_id: uuid.UUID | None = None  # the job's team; default: the inventory's
    playbook: Annotated[str, Field(min_length=1, max_length=1024)]
    execution_environment_id: uuid.UUID
    limit: Annotated[str, Field(max_length=4096)] | None = None
    extra_vars: Vars = {}
    credential_id: uuid.UUID | None = None  # for hosts that get none from their host or groups
    vault_credential_ids: list[uuid.UUID] = Field(default=[], max_length=VAULTS_MAX)
    delegate_hosts: Annotated[list[HostPattern], Field(max_length=100)] = []
    strict_scope: bool = False
    timeout_seconds: Annotated[int, Field(ge=0, le=86400)] = 0
    # The copy's collections/requirements.yml and roles/requirements.yml, installed before it runs.
    install_requirements: bool = True
    # Directories in the copy, first on ANSIBLE_ROLES_PATH and ANSIBLE_COLLECTIONS_PATH.
    roles_path: Annotated[list[ContentDir], Field(max_length=20)] = []
    collections_path: Annotated[list[ContentDir], Field(max_length=20)] = []
    upload: UploadInfo
    # Where it comes from: controller, user, cwd, git {commit, branch, remote, dirty}, cli_version.
    external: dict[str, Any] = {}


# --- notifications -------------------------------------------------------------


def _email(v: str) -> str:
    from .notifications import EMAIL_RE

    v = v.strip()
    if len(v) > 254 or not EMAIL_RE.match(v):
        raise ValueError(f"not an e-mail address: {v!r}")
    return v


MailAddress = Annotated[str, AfterValidator(_email)]


def _zone(v: str) -> str:
    from .recurrence import zone

    zone(v)
    return v


TimeZone = Annotated[str, Field(max_length=64), AfterValidator(_zone)]
Recipients = Annotated[list[MailAddress], Field(max_length=50)]
NotifyEvent = Literal["started", "succeeded", "failed", "not_started"]
ScopeType = Literal["organization", "team", "folder", "template", "project", "inventory", "namespace", "remote_source"]


WebhookUrl = Annotated[str, Field(min_length=8, max_length=2000, pattern=r"^https?://\S+$")]


class NotifierIn(OwnerIn, In):
    """email: an SMTP credential (use on it), the sender's address, the recipients, and whether whoever
    launched the job gets it too (their user's e-mail address; for a schedule's, whoever last changed it).
    teams: a Teams Workflows webhook URL (secret), and optionally an Entra app credential (use on it) for
    triggers limited to the tenant. slack: a Slack app's incoming webhook URL (secret)."""

    name: Name
    description: Description = ""
    kind: Literal["email", "teams", "slack"] = "email"
    credential_id: uuid.UUID | None = None
    sender: MailAddress | None = None
    webhook_url: WebhookUrl | None = None
    recipients: Recipients = []
    notify_launcher: bool = False
    timezone: TimeZone = "UTC"
    include_output: bool = True


class NotifierPatch(OwnerPatch, Patch):
    name: Name | None = None
    description: Description | None = None
    credential_id: uuid.UUID | None = None  # teams: null removes the Entra app
    sender: MailAddress | None = None
    webhook_url: WebhookUrl | None = None
    recipients: Recipients | None = None
    notify_launcher: bool | None = None
    timezone: TimeZone | None = None
    include_output: bool | None = None


class NotifierOut(OwnerOut):
    id: uuid.UUID
    name: str
    description: str
    kind: str
    credential_id: uuid.UUID | None
    sender: str
    has_webhook_url: bool
    webhook_host: str | None
    recipients: list[str]
    notify_launcher: bool
    timezone: str
    include_output: bool
    created_at: datetime
    # In the list: where it's attached (subscriptions, seen or not), and its notifications of the last 30 days by
    # status (sent, failed, pending): the list's Deliveries chart.
    use_count: int | None = None
    deliveries: dict[str, int] | None = None


class MailPreview(BaseModel):
    subject: str
    text: str
    html: str
    links: bool  # False: GLODRIK_URL isn't set, so the mail has no links to the job
    card: dict | None = None  # a Teams notifier's Adaptive Card
    slack: dict | None = None  # a Slack notifier's message (Block Kit)


class SubscriptionIn(In):
    """The notifier (use on it) for a place (edit on it), for some events."""

    notifier_id: uuid.UUID
    scope_type: ScopeType
    scope_id: uuid.UUID
    events: Annotated[list[NotifyEvent], Field(min_length=1)]


class SubscriptionPatch(Patch):
    events: Annotated[list[NotifyEvent], Field(min_length=1)] | None = None


class SubscriptionOut(BaseModel):
    id: uuid.UUID
    notifier_id: uuid.UUID
    notifier_name: str | None  # None: not visible to the user
    scope_type: str
    scope_id: uuid.UUID
    scope_name: str
    events: list[str]
    created_at: datetime
    editable: bool
    inherited: bool = False  # set on a place above the one asked for (inherited=true)


class NotificationOut(Out):
    """One notification: pending, sent or failed (after its attempts)."""

    id: uuid.UUID
    notifier_id: uuid.UUID
    event: str
    job_id: uuid.UUID | None
    schedule_id: uuid.UUID | None
    detail: str | None
    subject: str | None
    recipients: list[str]
    status: str
    attempts: int
    last_error: str | None
    created_at: datetime
    sent_at: datetime | None


# --- schedules -----------------------------------------------------------------


Overlap = Literal["skip", "run"]


class ScheduleIn(In):
    """One target: a template (with limit, extra variables and survey answers, as a launch takes them), a git
    project's sync, an inventory source's or a remote source's sync. rule: recurrence.py; timezone: an IANA name."""

    name: DisplayName
    description: Description = ""
    template_id: uuid.UUID | None = None
    project_id: uuid.UUID | None = None
    inventory_source_id: uuid.UUID | None = None
    remote_source_id: uuid.UUID | None = None
    enabled: bool = True
    timezone: str
    rule: dict[str, Any]
    overlap: Overlap = "skip"
    # A template's prompts: what its runs choose instead of the template's settings, as a launch does.
    limit: Limit | None = None
    extra_vars: Vars = {}
    choices: Choices = Choices()
    survey: dict[str, Any] = {}


class SchedulePatch(Patch):
    """survey: the answers again; secret answers left out keep their stored values."""

    name: DisplayName | None = None
    description: Description | None = None
    enabled: bool | None = None
    timezone: str | None = None
    rule: dict[str, Any] | None = None
    overlap: Overlap | None = None
    limit: Limit | None = None
    extra_vars: Vars | None = None
    choices: Choices | None = None  # replaces them
    survey: dict[str, Any] | None = None


class ScheduleOut(Out):
    """target_type: template, project, inventory_source or remote_source; text: the rule in plain words; its runs are
    for team_id (null: the organization); changed_by: who created or last changed it; last_error: why the last due
    run started no job, until one starts."""

    id: uuid.UUID
    organization_id: uuid.UUID
    name: str
    description: str
    target_type: str
    target_id: uuid.UUID
    target_name: str
    inventory_id: uuid.UUID | None = None  # an inventory source's
    team_id: uuid.UUID | None = None  # the target's team (null: the organization's)
    template_id: uuid.UUID | None
    project_id: uuid.UUID | None
    inventory_source_id: uuid.UUID | None
    remote_source_id: uuid.UUID | None = None
    enabled: bool
    timezone: str
    rule: dict[str, Any]
    text: str
    overlap: str
    limit: str | None
    extra_vars: dict[str, Any]
    choices: dict[str, Any] = {}
    survey: dict[str, Any]
    secret_var_names: list[str] = []
    changed_by: str | None
    next_run_at: datetime | None
    last_run_at: datetime | None
    last_job: LastJob | None = None
    last_error: str | None
    created_at: datetime
    access: Access = []


class SchedulePreviewIn(In):
    timezone: str
    rule: dict[str, Any]
    count: int = Field(default=5, ge=1, le=50)


class PlannedRunsOut(BaseModel):
    """A schedule's planned runs in a period; more: it has more than were listed."""

    schedule_id: uuid.UUID
    runs: list[datetime]
    more: bool = False


class SchedulePreviewOut(BaseModel):
    """The rule in its normal form and plain words, and its next runs; or what's wrong with it."""

    rule: dict[str, Any] | None
    text: str | None
    runs: list[datetime]
    error: str | None


class HostResult(BaseModel):
    """A host's latest result on an inventory: of the newest job it has results in, its worst (failed,
    unreachable, changed or ok, as HostOutcomes counts it)."""

    host: str
    result: str
    job_id: uuid.UUID
    job_number: int
    at: datetime


class HostOutcomes(BaseModel):
    """A job's hosts by their worst result: failed, unreachable, changed or ok (anything else, skipped
    included). total: the hosts in scope (once the worker reported them); processed: those with results."""

    total: int
    processed: int
    ok: int
    changed: int
    failed: int
    unreachable: int


class JobRunOut(JobOut):
    inventory_name: str | None
    hosts: HostOutcomes | None  # None for a job without results (syncs, jobs that never ran)


class OverviewFigures(BaseModel):
    """A period's playbook jobs: created in it and finished, by how they ended (failed: the playbook failed;
    error: it couldn't run), and the durations of the finished ones."""

    completed: int
    successful: int
    failed: int
    error: int = 0
    canceled: int
    median_duration: float | None
    p95_duration: float | None


class AttentionItem(BaseModel):
    """Something that went wrong and stays so until it's fixed: a template whose latest job failed, a project or
    inventory source whose latest sync failed, a schedule whose last run didn't start."""

    kind: Literal["template", "project", "inventory_source", "schedule"]
    id: uuid.UUID
    name: str
    context: str  # "Job #1844 · Production Linux", "Project sync", "Inventory source · Linux"
    detail: str  # why, in short
    at: datetime
    job_id: uuid.UUID | None = None
    inventory_id: uuid.UUID | None = None  # an inventory source's
    can_retry: bool = False  # a project or source the user may sync


class OverviewOut(BaseModel):
    """The organization's automation over a period."""

    current: OverviewFigures
    previous: OverviewFigures  # the period of the same length before
    days: list[DayFigures]
    active: list[JobRunOut]  # running first, then waiting and pending, newest first; the first few
    active_total: int
    active_running: int
    attention: list[AttentionItem]  # the newest few
    attention_total: int
    recent: list[JobRunOut]
    projects: dict[str, int]  # synced, syncing, failed, never, local
    sources: dict[str, int]  # synced, syncing, failed, never; static: inventories without sources


class JobRunsOut(BaseModel):
    total: int
    items: list[JobRunOut]
    statuses: dict[str, int]  # the matching jobs by status filter value, ignoring the status filter
    templates: list[Named]  # filter choices: what the jobs in the period ran
    inventories: list[Named]


class JobEventOut(Out):
    counter: int
    event: str
    host: str | None
    task: str | None
    stdout: str
    status: str | None  # ok, changed, failed, ignored, unreachable, skipped; None for other events
    action: str | None
    duration: float | None
    data: dict[str, Any]
    created_at: datetime


EventStatus = Annotated[str, Field(pattern="^(ok|changed|failed|ignored|unreachable|skipped)$")]


class Counts(Out):
    """As in Ansible's PLAY RECAP: ok includes changed."""

    ok: int
    changed: int
    failed: int
    ignored: int
    unreachable: int
    skipped: int


class JobHostOut(Counts):
    host: str
    rescued: int
    started_at: datetime | None
    finished_at: datetime | None
    duration: float | None


class JobTaskOut(Counts):
    play: str | None
    task: str | None
    task_path: str | None
    action: str | None
    hosts: int
    duration_total: float
    duration_max: float
    started_at: datetime | None
    finished_at: datetime | None


class HostJobOut(JobHostOut):
    """One job in a host's history."""

    job: JobOut


class HostFactsOut(BaseModel):
    """A host's stored facts (facts.py); facts None if none are. expired: older than the settings' fact_cache_hours,
    so jobs don't get them."""

    facts: dict[str, Any] | None = None
    gathered_at: datetime | None = None
    job_id: uuid.UUID | None = None
    job_number: int | None = None
    expired: bool = False
    max_age_hours: float


class FactChange(BaseModel):
    path: str
    before: Any = None
    after: Any = None
    more: int | None = None  # the last entry of a long change: how many more paths changed


class HostFactChangeOut(BaseModel):
    """What a job changed in the host's facts."""

    id: uuid.UUID
    time: datetime
    job_id: uuid.UUID | None
    job_number: int | None
    changes: list[FactChange]


class GroupJobOut(BaseModel):
    """One job in a group's history: its hosts (those in it now, also through child groups) that took part, by
    their worst result there (failed, unreachable, changed, ok), and the longest a host took."""

    job: JobOut
    hosts: int
    failed: int
    unreachable: int
    changed: int
    ok: int
    duration: float | None


class CertificateIn(In):
    public_key: str = Field(min_length=1, max_length=4096)
    destinations: list[str] = Field(max_length=10000)
    # A host the playbook added at run time behind a gateway: a certificate for its one address, any
    # address (no network restriction for runtime hosts).
    runtime_host: str | None = Field(default=None, min_length=1, max_length=253)


class CertificateOut(BaseModel):
    certificate: str
    key_id: str
    valid_before: datetime


class StartIn(In):
    """restarted: the worker had read the job's queue entry before it was restarted."""

    worker: str = Field(min_length=1, max_length=127)
    restarted: bool = False


class StepIn(In):
    step: Annotated[str, Field(min_length=1, max_length=500)]


class ScopeIn(In):
    hosts: list[Annotated[str, Field(max_length=253)]] = Field(max_length=100000)


# --- workers and topology ----------------------------

WORKER_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,126}$")
WorkerName = Annotated[str, AfterValidator(_match(WORKER_NAME_RE, "worker name"))]
ZONE_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]{0,62}$")
ZoneName = Annotated[str, AfterValidator(_match(ZONE_RE, "zone name"))]


class ZoneIn(In):
    name: ZoneName
    description: str = Field(default="", max_length=1000)


class ZonePatch(Patch):
    name: ZoneName | None = None
    description: str | None = Field(default=None, max_length=1000)


class ZoneOut(Out):
    """workers: those in it now (online or not); used: the inventories, hosts, groups and sources set to it."""

    id: uuid.UUID
    name: str
    description: str
    workers: list[str] = []
    used: int = 0
    created_at: datetime


WorkerSource = Annotated[str, Field(max_length=1024, pattern=r"^(/|ssh://)[^\s]+$")]


LIBRARY_MAX = 64  # Library jobs at a time, or versions at once, a worker may be given


PARALLEL_MAX = 256  # jobs at a time a worker may be given


class WorkerCapacity(BaseModel):
    """What a worker reports of how many playbook jobs and syncs it runs at a time; locked: set in its environment."""

    cpus: int = Field(ge=1, le=4096)
    memory_mb: int = Field(ge=1)
    jobs: int = Field(ge=1)
    locked: bool = False


class WorkerLibrary(BaseModel):
    """What a worker taking syncs reports of its Library capacity; locked: set in its environment."""

    cpus: int = Field(ge=1, le=4096)
    memory_mb: int | None = Field(default=None, ge=1)
    jobs: int = Field(ge=1, le=LIBRARY_MAX)
    threads: int = Field(ge=1, le=LIBRARY_MAX)
    locked: list[Literal["jobs", "threads"]] = []


class HeartbeatIn(In):
    role: str = Field(pattern="^(all|syncs|playbooks)$")
    source: WorkerSource | None = None
    version: str | None = Field(default=None, max_length=63)
    running: int = Field(default=0, ge=0)
    images: list[WorkerImage] | None = Field(default=None, max_length=1000)  # None: not reported
    # Its checks of the gateways the last answer named (None: not reported).
    gateway_checks: list[GatewayCheckIn] | None = Field(default=None, max_length=1000)
    capacity: WorkerCapacity | None = None
    library: WorkerLibrary | None = None  # a worker taking syncs
    zone: ZoneName | None = None  # GLODRIK_WORKER_ZONE; None: the main zone


class WantedArchive(Out):
    project_id: uuid.UUID
    revision: str
    submodules: list[dict] = []
    lfs: bool = False


class ReleaseTagsIn(In):
    """An image's tags in its registry, or why a worker couldn't list them (updates.py)."""

    image: str = Field(max_length=500)
    tags: list[Annotated[str, Field(max_length=128)]] = Field(default=[], max_length=10_000)
    error: str | None = Field(default=None, max_length=10_000)


class HeartbeatOut(Out):
    """inspect: the execution environments this worker should inspect now (it was given them)."""

    state: str
    resync: bool
    self_heal: bool
    self_heal_minutes: int
    # An admin's choices; None: from the machine. The worker's environment wins.
    parallel_jobs: int | None = None
    library_jobs: int | None = None
    library_threads: int | None = None
    inspect: list[uuid.UUID] = []
    # Where to send OpenTelemetry's signals (the settings page's): {endpoint, headers}; the worker's own OTEL_*
    # variables win.
    telemetry: dict[str, str | None] = {}
    # The gateways to check before the next heartbeat (workers that take playbooks).
    gateways: list[GatewayTarget] = []
    # The API's version, and whether this worker's works with it (versions.py): one too old gets no work.
    version: str | None = None
    compatible: bool = True
    # Commits this worker synced that other workers need: to send as archives (project_archives.py).
    archives: list[WantedArchive] = []
    # An image whose tags in its registry to list and send (updates.py).
    release_tags: str | None = None


class CopyTarget(Out):
    project_id: uuid.UUID
    source: str


class Compared(BaseModel):
    """A figure for the period and the period of the same length before it (None: nothing to compute it on)."""

    current: float | None
    previous: float | None


class JobPlaceCount(BaseModel):
    """How many job runs are at a team's top level (folder_id null) or in a folder, by their templates' places."""

    team_id: uuid.UUID | None
    folder_id: uuid.UUID | None
    count: int


class DayFigures(BaseModel):
    """One day (in the time zone asked for) of the period: its job runs and how they ended (failed: the playbook
    failed; error: it couldn't run; running and pending ones are only in runs), and durations of the finished ones."""

    day: date
    runs: int
    median_duration: float | None
    successful: int = 0
    failed: int = 0
    error: int = 0
    canceled: int = 0
    p95_duration: float | None = None
    object_id: uuid.UUID | None = None  # asked per object (by_project): the project these are of


class PlaybookUse(BaseModel):
    playbook: str | None  # None: jobs from before jobs recorded their playbook
    runs: int
    failed: int  # failed or error


class Hotspot(BaseModel):
    """Failed (or errored) jobs of one template on one inventory."""

    template_id: uuid.UUID | None
    template_name: str
    inventory_id: uuid.UUID | None
    inventory_name: str | None  # None: the inventory is gone
    failed: int


class TemplateUse(BaseModel):
    """An inventory's jobs of one template (its name then: the template may be gone)."""

    template_id: uuid.UUID | None
    template_name: str
    runs: int
    failed: int  # failed or error


class HostFailures(BaseModel):
    """An inventory's host by its jobs where it failed (without being unreachable) or was unreachable."""

    host: str
    host_id: uuid.UUID | None  # None: no longer in the inventory
    failed: int
    unreachable: int


class NewCommit(BaseModel):
    """A successful sync that fetched another commit than the one before it on its branch (the first too)."""

    time: datetime
    revision: str
    branch: str | None
    job_id: uuid.UUID


class SyncTick(BaseModel):
    id: uuid.UUID
    status: str
    created_at: datetime


class SyncHealth(BaseModel):
    count: int
    successful_percent: float | None
    median_duration: float | None
    recent: list[SyncTick]  # oldest first, at most 60
    last_failure: str | None  # the short reason of the newest failed sync in the period
    last_failure_job_id: uuid.UUID | None


class Named(BaseModel):
    id: uuid.UUID
    name: str


class StatsFilters(BaseModel):
    """What the period's jobs can be filtered by."""

    templates: list[Named]
    inventories: list[Named]
    branches: list[str | None]  # None: the repository's default branch
    ee_images: list[str]


class ProjectStatsOut(BaseModel):
    start: datetime
    end: datetime
    runs: Compared
    successful_percent: Compared  # among finished jobs; canceled ones don't count
    median_duration: Compared
    hosts: Compared  # distinct hosts that took part
    days: list[DayFigures]  # days with jobs only
    heatmap: list[list[int]]  # job starts per weekday (Monday first) and hour, in the time zone asked for
    playbooks: list[PlaybookUse] = []  # the 8 most run, most first
    hotspots: list[Hotspot] = []  # the 8 with the most failures
    commits: list[NewCommit] = []  # in the period, oldest first
    templates: list[TemplateUse] = []  # an inventory's: the 8 most run, most first
    failing_hosts: list[HostFailures] = []  # an inventory's: the 8 with the most failed jobs, most first
    syncs: SyncHealth
    filters: StatsFilters


class WebhookSecretIn(In):
    name: Name


class WebhookSecretOut(Out):
    """A webhook secret without the secret: that's only in WebhookSecretMade."""

    id: uuid.UUID
    name: str
    created_by: str | None
    created_at: datetime
    last_used_at: datetime | None


class WebhookSecretMade(WebhookSecretOut):
    secret: str  # shown once


class WebhooksOut(Out):
    """Sync on push of a project: the URL git servers call (path; the host is Glodrik's) and its secrets."""

    path: str
    sync_on_push: bool
    secrets: list[WebhookSecretOut]


WebhookSource = Literal["generic", "github", "gitlab", "gitea", "bitbucket"]  # bitbucket: Data Center


class TemplateWebhookSecretIn(In):
    """A template's webhook secret: who calls with it (generic: any system) and, for a git server, the credential
    (kind scm) that reports each job's result to the commit (None: not reported)."""

    name: Name
    source: WebhookSource = "generic"
    credential_id: uuid.UUID | None = None


class TemplateWebhookSecretOut(WebhookSecretOut):
    source: str
    credential_id: uuid.UUID | None


class TemplateWebhookSecretMade(TemplateWebhookSecretOut):
    secret: str  # shown once


class TemplateWebhookOut(Out):
    """Launch by webhook of a template: the URL callers use (path; the host is Glodrik's), whether it's on, and its
    secrets. Its jobs run for the template's team."""

    path: str
    webhook_enabled: bool
    secrets: list[TemplateWebhookSecretOut]


class CommitStatusOut(Out):
    """The latest status reported (or to report) to a webhook job's commit."""

    state: str
    status: str  # pending, sent, failed
    attempts: int
    last_error: str | None
    sent_at: datetime | None


class JobWebhookOut(BaseModel):
    """What launched a job by its template's webhook (models.Job.webhook, without the payload); vars: the extra
    variables and survey answers its body gave."""

    source: str
    secret: str | None = None
    event: str
    branch: str | None = None
    commit: str | None = None
    reports_status: bool = False
    status_error: str | None = None
    vars: list[str] = []


CatalogText = Annotated[str, Field(max_length=300)]


class PlayTags(In):
    """A play's tags as ansible-playbook --list-tags reports them: its own and its tasks'."""

    play: CatalogText
    tags: list[Annotated[str, Field(max_length=100)]] = Field(default=[], max_length=200)


class CatalogPlaybook(In):
    path: Playbook
    name: CatalogText | None = None
    # Every play's options but its tasks, handlers and variables (catalog.py, bounded there); plays_more:
    # the plays that didn't fit. Workers before 2026-11-27 send neither.
    plays: list[dict] = Field(default=[], max_length=50)
    plays_more: int = Field(default=0, ge=0)
    # The tags per play (the worker's tags.py), or why Ansible couldn't list them; neither: not listed (workers
    # before 2026-12-01, or past the worker's time budget).
    tags: list[PlayTags] | None = Field(default=None, max_length=50)
    tags_error: CatalogText | None = None


class CatalogItem(In):
    """A role or collection: from the repository, or installed from the requirements files."""

    name: Annotated[str, Field(min_length=1, max_length=255)]
    path: Annotated[str, Field(max_length=1024)]
    source: str = Field(pattern="^(repository|requirements)$")
    version: CatalogText | None = None
    description: CatalogText | None = None
    # A role's meta/main.yml (galaxy_info, dependencies) or a collection's manifest, beyond the fields above
    # (catalog.py, bounded there). Workers before 2026-11-27 don't send it.
    meta: dict | None = None
    # A role of a collection: the collection's name (the role's is <collection>.<role>). Since 2026-11-27.
    collection: Annotated[str, Field(max_length=255)] | None = None


class Catalog(In):
    """What a synced commit offers (the worker's catalog.py)."""

    playbooks: list[CatalogPlaybook] = Field(default=[], max_length=1000)
    roles: list[CatalogItem] = Field(default=[], max_length=1000)
    collections: list[CatalogItem] = Field(default=[], max_length=1000)


class ContentOut(Out):
    """The automation content of a branch's latest successful sync."""

    branch: str | None
    revision: str
    content_revision: str | None
    synced_at: datetime
    job_id: uuid.UUID
    playbooks: list[dict]
    roles: list[dict]
    collections: list[dict]


class BranchPlaybooks(Out):
    """The playbooks the latest successful sync of a branch found."""

    branch: str | None
    revision: str
    synced_at: datetime
    playbooks: list[str]


class RetainedProject(Out):
    project_id: uuid.UUID
    keep: list[str]  # commits: the repository's, content commits and submodules'
    # A sync of the project is pending or running (or done but not reported): its commits aren't in keep yet.
    syncing: bool


class RetentionOut(Out):
    """What workers keep. A clone of a project not
    listed goes; with prune, refs/glodrik/<commit> of commits not in keep go too."""

    prune: bool
    retention_days: int
    projects: list[RetainedProject]


class CopyIn(In):
    # missing: the source has no clone of the project (it needs a sync); the worker isn't at fault.
    status: str = Field(pattern="^(copying|ok|failed|missing)$")
    source: WorkerSource
    started_at: datetime
    error: str | None = Field(default=None, max_length=2000)


class CopyOut(Out):
    project_id: uuid.UUID
    project_name: str = ""
    status: str
    source: str | None
    as_of: datetime | None
    error: str | None
    updated_at: datetime


class WorkerOut(Out):
    id: uuid.UUID
    name: str
    role: str
    zone_id: uuid.UUID | None = None
    source: str | None
    version: str | None
    running: int
    state: str
    online: bool = False  # a recent heartbeat
    other_version: bool = False  # not the API's: it gets no work
    down_reason: str | None
    self_heal: bool
    self_heal_minutes: int
    parallel_jobs: int | None
    capacity: WorkerCapacity | None  # as the worker reports it
    library_jobs: int | None
    library_threads: int | None
    library: WorkerLibrary | None  # as the worker reports it
    resync_requested_at: datetime | None
    registered_at: datetime
    last_seen_at: datetime
    copies: list[CopyOut] = []


class WorkerPatch(Patch):
    """enabled false: disabled (no new jobs); true: online again, or down while a copy failed."""

    enabled: bool | None = None
    self_heal: bool | None = None
    self_heal_minutes: int | None = Field(default=None, ge=1, le=1440)
    # Playbook jobs and syncs at a time; null: from its CPUs and RAM.
    parallel_jobs: int | None = Field(default=None, ge=1, le=PARALLEL_MAX)
    # A worker taking syncs: Library jobs at a time, versions each imports at once; null: from its CPUs and RAM.
    library_jobs: int | None = Field(default=None, ge=1, le=LIBRARY_MAX)
    library_threads: int | None = Field(default=None, ge=1, le=LIBRARY_MAX)


class ComponentOut(Out):
    name: str
    status: str  # ok, warning, down, off
    details: dict[str, Any] = {}


class BrokerOut(Out):
    """A running playbook job's connection broker, next to its EE on its worker."""

    job_id: uuid.UUID
    number: int
    template_name: str
    worker: str | None
    started_at: datetime | None


class GatewayCheckOut(Out):
    """A worker's latest check of a gateway."""

    worker: str
    ok: bool
    error: str | None
    seconds: float | None
    checked_at: datetime


class GatewayStateOut(Out):
    """A gateway, its state from the workers' checks (status: ok, warning: some workers can't reach it, down: none
    can, off: no worker checked it lately; a gateway reached through another is down when that one is, else as it
    is; a gateway group is ok when all its members are, down when none is reachable, else warning), and the
    brokers' connections through it in the last day (reached, unreachable)."""

    id: uuid.UUID
    name: str
    kind: str = "gateway"
    address: str | None
    port: int | None
    via_id: uuid.UUID | None
    member_ids: list[uuid.UUID] = []
    owner: str
    hosts: int
    reached: int
    unreachable: int
    last_used_at: datetime | None
    status: str
    # The online workers' latest checks, by worker name; none for a gateway reached through another.
    checks: list[GatewayCheckOut] = []


class VersionHostOut(Out):
    """An API host or a worker that counts for the level (versions.py), with the version it runs."""

    kind: str  # api or worker
    name: str
    version: str
    online: bool
    seen_at: datetime


class TopologyOut(Out):
    api: list[ComponentOut]
    frontends: list[ComponentOut] = []
    database: ComponentOut
    valkey: ComponentOut
    workers: list[WorkerOut]
    brokers: list[BrokerOut] = []
    gateways: list[GatewayStateOut] = []
    # The oldest release among the hosts, and the hosts: during a rolling update, the features of a newer release
    # wait for the last host.
    level: str = ""
    hosts: list[VersionHostOut] = []


# --- the installation's machines and their updates (updates.py) ---------------------------


class MachineIn(In):
    """A machine as the installer registers it. version: only if its run installed it."""

    name: HostName
    instance: str = Field(min_length=1, max_length=253)
    address: Address | Literal[""] = ""
    port: Port | None = None
    local: bool = False
    services: list[Literal["glodrik", "glodrik_database", "glodrik_workers", "glodrik_gateways"]]
    gateway: str = ""  # the gateway's name in Glodrik
    version: str = Field(default="", max_length=63)
    fixed: list[str] = []


class MachineOut(Out):
    id: uuid.UUID
    name: str
    services: list[str]
    address: str | None
    port: int | None
    version: str
    online: bool | None  # its API and worker report; None for a machine without them
    zone_id: uuid.UUID | None
    gateway_id: uuid.UUID | None
    host_id: uuid.UUID | None  # in the built-in inventory
    credential_id: uuid.UUID | None  # its own; None: the template's, or a default
    credential_name: str | None  # the one its update uses
    obstacle: str | None  # why it can't be updated from the UI


class ReleasesOut(Out):
    installed: str
    newest: str | None = None  # newer than the installed one
    newest_minor: str | None = None  # of the installed minor version
    checked_at: datetime | None = None
    checking: bool = False
    error: str | None = None


class UpdateStepOut(Out):
    id: uuid.UUID
    machine_id: uuid.UUID | None
    name: str
    from_version: str
    status: str
    job_id: uuid.UUID | None
    job_number: int | None = None
    job_status: str | None = None
    pending_reason: str | None = None
    assigned_worker: str | None = None  # a pending job's: it waits for a free slot there
    error: str | None
    started_at: datetime | None
    finished_at: datetime | None


class UpdateRunOut(Out):
    id: uuid.UUID
    version: str
    status: str
    stop_requested: bool
    trigger: str
    launched_by: str | None
    error: str | None
    created_at: datetime
    finished_at: datetime | None
    steps: list[UpdateStepOut]


class MachinesOut(Out):
    machines: list[MachineOut]
    releases: ReleasesOut
    run: UpdateRunOut | None  # the running update, else the last one
    template_id: uuid.UUID | None
    inventory_id: uuid.UUID | None
    organization_id: uuid.UUID | None
    team_id: uuid.UUID | None
    credential_id: uuid.UUID | None  # the template's, for machines without one of their own


class UpdateIn(In):
    """machine_ids: null for every machine that can be updated from the UI."""

    machine_ids: list[uuid.UUID] | None = Field(default=None, min_length=1, max_length=1000)
    update_to: Literal["minor", "newest", "version"] = "minor"
    version: str | None = Field(default=None, max_length=63)


class FrontendPointIn(BaseModel):
    n: str = Field(max_length=63)
    u: str = Field("", max_length=31)
    l: dict[str, str] = Field(default_factory=dict, max_length=3)  # noqa: E741 - the points' field name
    v: float


class FrontendReportIn(BaseModel):
    """A frontend's figures from its reporter (frontends.py)."""

    at: float | None = None
    version: str = Field("", max_length=40)
    points: list[FrontendPointIn] = Field(default_factory=list, max_length=40)


class BrowserReportIn(In):
    """What a browser saw since its last report (seconds): full page loads, API calls answered, and calls that
    failed (a server error or no answer)."""

    page_loads: list[float] = Field(default_factory=list, max_length=20)
    calls: list[float] = Field(default_factory=list, max_length=500)
    failed: int = Field(0, ge=0, le=10_000)


class FinishIn(In):
    status: str = Field(pattern="^(successful|failed|error|canceled)$")
    rc: int | None = None
    ee_digest: str | None = None
    scope: list[str] = []
    error: str | None = Field(default=None, max_length=10000)
    event_count: int = Field(default=0, ge=0)
    warnings: list[Annotated[str, Field(max_length=2000)]] = Field(default=[], max_length=20)
    # project syncs
    project_revision: str | None = Field(default=None, pattern="^[0-9a-f]{40}([0-9a-f]{24})?$")
    playbooks: list[Playbook] = Field(default=[], max_length=1000)
    project_submodules: list[Submodule] = Field(default=[], max_length=1000)
    project_content_revision: str | None = Field(default=None, pattern="^[0-9a-f]{40}([0-9a-f]{24})?$")
    catalog: Catalog | None = None
    synced_branch: GitRef | None = None  # the branch synced; without one set, the repository's default
    # Where other workers copy the clone from: a path or ssh://user@host[:port]/path.
    project_source: str | None = Field(default=None, max_length=1024, pattern=r"^(/|ssh://)[^\s]+$")
    # inventory syncs: ansible-inventory --list --export, applied by the API (inventories.apply)
    inventory: dict[str, Any] | None = None
    inventory_partial: bool = False  # files of it didn't parse
    # the Library's import (ok, error, requires_ansible, readme, contents, docs) or sync ({versions: [{name,
    # version, sha256, size, manifest, import}], warnings}): library_jobs.py
    library: dict[str, Any] | None = None
    # playbook jobs with the fact cache: {host: facts} that the playbook gathered or changed (facts.store)
    facts: Annotated[dict[str, dict[str, Any]], Field(max_length=100_000)] | None = None


# --- audit log ---------------------------------------------------------------------


class AuditEntryOut(Out):
    id: int
    time: datetime
    actor_type: str  # user, system or anonymous (a failed sign-in)
    actor_id: uuid.UUID | None
    actor_name: str
    source: str | None
    forwarded_for: str | None
    user_agent: str | None
    request_id: str | None
    action: str
    object_type: str
    object_id: str | None
    object_name: str
    parent_type: str | None
    parent_id: str | None
    organization_id: uuid.UUID | None
    team_id: uuid.UUID | None
    changes: dict


class AuditOut(BaseModel):
    total: int
    items: list[AuditEntryOut]
    object_types: list[str]  # filter choices: those of the matching entries, ignoring the object type filter
    actors: list[str] = []  # filter choices: the matching entries' actors (the 50 most frequent), ignoring that filter


class AuditDay(BaseModel):
    day: date
    configuration: int
    access: int
    authentication: int
    runs: int


class AuditActivityOut(BaseModel):
    days: list[AuditDay]  # days with entries only


class AuditCheckOut(BaseModel):
    ok: bool
    entries: int  # checked, up to the first broken one
    broken_at: int | None  # the first entry that doesn't fit the chain
    reason: str | None = None


# --- search (search.py) ------------------------------------------------------------------


class SearchHit(BaseModel):
    """One thing found. parent_id: a host's inventory. type: a credential's kind, a job's status. number,
    time: a job's number and when it was created."""

    id: uuid.UUID
    name: str
    detail: str | None = None
    parent_id: uuid.UUID | None = None
    type: str | None = None
    number: int | None = None
    time: datetime | None = None


class SearchGroup(BaseModel):
    """The best hits of one kind (template, project, inventory, host, credential, execution_environment, job)
    and how many there are in all."""

    kind: str
    total: int
    hits: list[SearchHit]


class SearchOut(BaseModel):
    q: str
    groups: list[SearchGroup]


class VariablePreviewIn(In):
    host: HostName


class PreviewRef(BaseModel):
    name: str
    kind: str


class PreviewVault(BaseModel):
    """A vault credential the preview (as a launch) gets: its vault ID, and where it comes from."""

    vault_id: str
    credential_id: uuid.UUID
    name: str
    kind: str = "vault"
    source: Literal["template", "team", "organization"]


class VariablePreviewOut(BaseModel):
    """result: scripts/vars_preview.py's answer (the worker's), with "connection" (the credential and gateway
    ids jobs give the host, and from where); refs: the credentials and gateways it refers to, by id, with their
    names and kinds (a credential's type, or "gateway"), for links with their icons."""

    model_config = ConfigDict(from_attributes=True)
    id: uuid.UUID
    template_id: uuid.UUID
    host: str
    status: str
    worker: str | None
    project_revision: str | None
    project_branch: str | None
    result: dict | None
    error: str | None
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    refs: dict[str, PreviewRef] = {}
    vaults: list[PreviewVault] = []
    survey: bool = False


class PreviewFinishIn(In):
    status: Literal["done", "failed"]
    result: dict | None = None
    error: str | None = Field(default=None, max_length=10000)
