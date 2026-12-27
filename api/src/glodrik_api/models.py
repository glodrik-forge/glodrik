# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Database models.

The tables mirror what a job spec needs (see glodrik-worker's README): an
inventory's hosts and groups, the credentials and gateways they reference, a
project and a template that ties them together, and jobs.

Templates live in a folder tree; a template without a folder is at the top
level.

Ownership: organizations are
isolated from each other and contain teams. Credentials, gateways,
inventories and projects belong to a team, or to the organization when
team_id is null (shared by all its teams). Folders and templates always
belong to a team. References never cross organizations. Users are internal
(username and password); only admins can do anything until grants exist. Deleting something still referenced fails
(RESTRICT) instead of
silently changing what a job would connect with.
"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import (
    JSON,
    BigInteger,
    Boolean,
    CheckConstraint,
    Column,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    LargeBinary,
    String,
    Table,
    Text,
    UniqueConstraint,
    false,
    func,
    select,
    text,
    true,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, object_session, relationship

Json = JSON().with_variant(JSONB(), "postgresql")


class Base(DeclarativeBase):
    pass


def _id() -> Mapped[uuid.UUID]:
    return mapped_column(primary_key=True, default=uuid.uuid4)


def _created() -> Mapped[datetime]:
    return mapped_column(DateTime(timezone=True), server_default=func.now())


def _fk(target: str, nullable: bool = True, ondelete: str = "RESTRICT"):
    return mapped_column(ForeignKey(target, ondelete=ondelete), nullable=nullable, index=True)


class User(Base):
    __tablename__ = "users"
    id: Mapped[uuid.UUID] = _id()
    username: Mapped[str] = mapped_column(String(63), unique=True)  # lowercase, see schemas.USERNAME_RE
    name: Mapped[str] = mapped_column(String(127), default="")
    email: Mapped[str] = mapped_column(String(254), default="")
    # Argon2id (auth.py). Never returned by the API.
    password_hash: Mapped[str] = mapped_column(Text)
    is_admin: Mapped[bool] = mapped_column(default=False)
    disabled: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    identities: Mapped[list[UserIdentity]] = relationship(lazy="selectin", viewonly=True)

    @property
    def sso(self) -> bool:
        """Signs in through the OpenID Connect provider."""
        return bool(self.identities)


class UserSession(Base):
    """A signed-in browser or script. The token itself is only stored as its SHA-256 hash."""

    __tablename__ = "user_sessions"
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _fk("users.id", nullable=False, ondelete="CASCADE")
    user: Mapped[User] = relationship()
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Organization(Base):
    __tablename__ = "organizations"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127), unique=True)
    description: Mapped[str] = mapped_column(Text, default="")
    # Galaxy and Automation Hub servers for installing projects' requirements: credential ids of kind
    # galaxy, in order. Empty: ansible-galaxy's default.
    galaxy_credential_ids: Mapped[list] = mapped_column(Json, default=list)
    # The machine credential for hosts that get none from their host, groups, template or team.
    default_credential_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("credentials.id", ondelete="RESTRICT", use_alter=True), index=True
    )
    default_credential: Mapped[Credential | None] = relationship(foreign_keys=[default_credential_id])
    # Vault credentials every job of the organization gets, unless a team's or its own has the same vault ID.
    default_vault_credentials: Mapped[list[Credential]] = relationship(
        secondary="organization_vault_credentials", order_by="Credential.name"
    )
    # What templates without an execution environment of their own or their team's run in (None: the built-in one).
    default_execution_environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("execution_environments.id", ondelete="RESTRICT", use_alter=True), index=True
    )
    default_execution_environment: Mapped[ExecutionEnvironment | None] = relationship(
        foreign_keys=[default_execution_environment_id]
    )
    built_in_environment: Mapped[ExecutionEnvironment | None] = relationship(
        primaryjoin="and_(Organization.id == foreign(ExecutionEnvironment.organization_id), "
        "ExecutionEnvironment.built_in)",
        viewonly=True,
        uselist=False,
    )
    created_at: Mapped[datetime] = _created()

    @property
    def default_vault_credential_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.default_vault_credentials]


class Team(Base):
    __tablename__ = "teams"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False)
    organization: Mapped[Organization] = relationship()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    # Glodrik's own team with its machines and their updates (updates.py): only system administrators see it and what
    # it has, whatever is granted on its organization (access.py).
    system: Mapped[bool] = mapped_column(default=False, server_default=false())
    # The machine credential for the team's templates' hosts that get none from their host, groups or template.
    default_credential_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("credentials.id", ondelete="RESTRICT", use_alter=True), index=True
    )
    default_credential: Mapped[Credential | None] = relationship(foreign_keys=[default_credential_id])
    # Vault credentials the team's jobs get, unless their own has the same vault ID; before the organization's.
    default_vault_credentials: Mapped[list[Credential]] = relationship(
        secondary="team_vault_credentials", order_by="Credential.name"
    )
    # What the team's templates without an execution environment of their own run in; before the organization's.
    default_execution_environment_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("execution_environments.id", ondelete="RESTRICT", use_alter=True), index=True
    )
    default_execution_environment: Mapped[ExecutionEnvironment | None] = relationship(
        foreign_keys=[default_execution_environment_id]
    )
    created_at: Mapped[datetime] = _created()

    @property
    def default_vault_credential_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.default_vault_credentials]


user_group_members = Table(
    "user_group_members",
    Base.metadata,
    Column("user_group_id", ForeignKey("user_groups.id", ondelete="CASCADE"), primary_key=True),
    Column("user_id", ForeignKey("users.id", ondelete="CASCADE"), primary_key=True, index=True),
    # "local" (added in Glodrik) or "oidc" (from the provider's groups at sign-in, oidc.py); sign-ins only
    # change their own.
    Column("source", String(20), nullable=False, default="local"),
)


class UserIdentity(Base):
    """A user's account at an OpenID Connect provider: its issuer and subject (sub), stable however the
    account is renamed there (oidc.py). Users with one sign in through the provider."""

    __tablename__ = "user_identities"
    __table_args__ = (UniqueConstraint("issuer", "subject"),)
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _fk("users.id", nullable=False, ondelete="CASCADE")
    issuer: Mapped[str] = mapped_column(String(255))
    subject: Mapped[str] = mapped_column(String(255))
    created_at: Mapped[datetime] = _created()
    last_login_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ApiToken(Base):
    """A user's personal API token (the glodrik CLI, scripts): the user's permissions, until it expires or is
    revoked. Stored as its SHA-256 hash."""

    __tablename__ = "api_tokens"
    __table_args__ = (UniqueConstraint("user_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    user_id: Mapped[uuid.UUID] = _fk("users.id", nullable=False, ondelete="CASCADE")
    user: Mapped[User] = relationship()
    name: Mapped[str] = mapped_column(String(127))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_at: Mapped[datetime] = _created()
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobUpload(Base):
    """A test run's working copy (tar.gz), from the CLI until the job ends."""

    __tablename__ = "job_uploads"
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    data: Mapped[bytes] = mapped_column(LargeBinary, deferred=True)
    created_at: Mapped[datetime] = _created()


class ReportToken(Base):
    """A team's token for reporting external runs (the glodrik.report collection's callback plugin): it may only
    create runs in its team and report their events and results. Stored as its SHA-256 hash."""

    __tablename__ = "report_tokens"
    __table_args__ = (UniqueConstraint("team_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False, ondelete="CASCADE")
    team_id: Mapped[uuid.UUID] = _fk("teams.id", nullable=False, ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(127))
    token_hash: Mapped[str] = mapped_column(String(64), unique=True)
    created_by: Mapped[str | None] = mapped_column(String(63))
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class UserGroup(Base):
    """A set of users in an organization; groups get roles through grants. Not an inventory group."""

    if TYPE_CHECKING:  # set for responses
        member_count: int

    __tablename__ = "user_groups"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False)
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    # The provider's groups (OIDC groups claim) whose members are in this group: updated at each sign-in.
    directory_groups: Mapped[list] = mapped_column(Json, default=list)
    members: Mapped[list[User]] = relationship(secondary=user_group_members, order_by="User.username")
    created_at: Mapped[datetime] = _created()


# What a grant can apply to, besides the organization itself: grants.<scope>_id.
GRANT_SCOPES = (
    "team",
    "folder",
    "template",
    "credential",
    "gateway",
    "inventory",
    "project",
    "execution_environment",
    "namespace",
)


class Grant(Base):
    """A role for a user or a group on the organization or one thing in it (access.py), or a team's use of
    another team's credential, gateway, inventory, project or execution environment (grantee_team_id: sharing,
    role "use" only), so the team's objects may refer to it. A user or group grant can also restrict
    capabilities through removes. Role "removal" carries only the restriction.

    Exactly one of user_id, group_id and grantee_team_id; at most one scope column, none meaning
    the whole organization. Deleting the user, group, team or scope deletes the grant.
    """

    __tablename__ = "grants"
    __table_args__ = (
        CheckConstraint("num_nonnulls(user_id, group_id, grantee_team_id) = 1", name="grants_one_principal"),
        CheckConstraint("grantee_team_id IS NULL OR role = 'use'", name="grants_team_use_only"),
        CheckConstraint(
            "(role <> 'removal' OR removes IS NOT NULL) AND "
            "(removes IS NULL OR (grantee_team_id IS NULL AND jsonb_array_length(removes) > 0))",
            name="grants_removal",
        ),
        CheckConstraint(f"num_nonnulls({', '.join(f'{x}_id' for x in GRANT_SCOPES)}) <= 1", name="grants_one_scope"),
        UniqueConstraint(
            "user_id",
            "group_id",
            "grantee_team_id",
            "organization_id",
            *(f"{x}_id" for x in GRANT_SCOPES),
            postgresql_nulls_not_distinct=True,
            name="grants_principal_scope_key",
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False, ondelete="CASCADE")
    user_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="CASCADE")
    user: Mapped[User | None] = relationship()
    group_id: Mapped[uuid.UUID | None] = _fk("user_groups.id", ondelete="CASCADE")
    group: Mapped[UserGroup | None] = relationship()
    grantee_team_id: Mapped[uuid.UUID | None] = _fk("teams.id", ondelete="CASCADE")
    grantee_team: Mapped[Team | None] = relationship(foreign_keys=[grantee_team_id])
    role: Mapped[str] = mapped_column(String(20))
    # Capabilities taken away here and below (access.py), e.g. ["run"].
    removes: Mapped[list[str] | None] = mapped_column(JSONB(none_as_null=True))
    team_id: Mapped[uuid.UUID | None] = _fk("teams.id", ondelete="CASCADE")
    folder_id: Mapped[uuid.UUID | None] = _fk("folders.id", ondelete="CASCADE")
    template_id: Mapped[uuid.UUID | None] = _fk("templates.id", ondelete="CASCADE")
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id", ondelete="CASCADE")
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id", ondelete="CASCADE")
    inventory_id: Mapped[uuid.UUID | None] = _fk("inventories.id", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id", ondelete="CASCADE")
    execution_environment_id: Mapped[uuid.UUID | None] = _fk("execution_environments.id", ondelete="CASCADE")
    namespace_id: Mapped[uuid.UUID | None] = _fk("library_namespaces.id", ondelete="CASCADE")
    created_at: Mapped[datetime] = _created()

    @property
    def scope(self) -> tuple[str, uuid.UUID]:
        for kind in GRANT_SCOPES:
            if (value := getattr(self, f"{kind}_id")) is not None:
                return kind, value
        return "organization", self.organization_id


class Owned:
    """Owned by a team, or by the organization if team_id is null. Names are unique per owner."""

    if TYPE_CHECKING:
        __tablename__: str
        id: Mapped[uuid.UUID]
        access: list[str]  # what the user may do with it, set for a response (routes.with_access)

    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False)
    team_id: Mapped[uuid.UUID | None] = _fk("teams.id")

    @property
    def shared_team_ids(self) -> list[uuid.UUID]:
        """The teams it's shared with (grants to a team), so their objects may refer to it."""
        column = {
            "credentials": "credential_id",
            "gateways": "gateway_id",
            "inventories": "inventory_id",
            "projects": "project_id",
            "execution_environments": "execution_environment_id",
            "library_namespaces": "namespace_id",
        }.get(self.__tablename__)
        session = object_session(self)
        if column is None or session is None:
            return []
        teams = session.scalars(select(Grant.grantee_team_id).where(getattr(Grant, column) == self.id))
        return [t for t in teams if t is not None]

    @classmethod
    def _owner_unique(cls) -> UniqueConstraint:
        return UniqueConstraint("organization_id", "team_id", "name", postgresql_nulls_not_distinct=True)


# A machine credential's secrets that may be asked at launch instead of stored.
ASKABLE = ("password", "become_password", "ssh_key_passphrase")


class Credential(Owned, Base):
    __tablename__ = "credentials"
    __table_args__ = (Owned._owner_unique(),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    # "ssh" (machine: hosts and groups), "scm" (source control: git projects), "proxy" (an HTTP(S) proxy:
    # url, optional login), "ca" (certificate authorities: certificates, no secrets) or "galaxy" (a Galaxy or
    # Automation Hub server: url, optional token as the password, optional auth_url), "netbox" (a NetBox
    # server for inventory sources: url, token as the password), "environment" (named entries for an
    # inventory source's environment: variables, or files whose path a variable names) or "vault" (an Ansible
    # Vault password, the vault ID as the username, may be empty) or "registry" (a container
    # registry's login for pulling execution environments: url https://<host>, username and password).
    kind: Mapped[str] = mapped_column(String(20), default="ssh")
    username: Mapped[str] = mapped_column(String(255))  # may be empty for scm and proxy
    # ssh: the hosts' platform, "unix" or "windows", and how they're connected to (schemas.ConnectionSettings, only
    # what's set); their hosts' and groups' variables win.
    platform: Mapped[str | None] = mapped_column(String(20))
    connection: Mapped[dict | None] = mapped_column(Json)
    # Not secret, returned by the API: a proxy's URL, a CA credential's certificates (PEM, normalized).
    url: Mapped[str | None] = mapped_column(String(300))
    auth_url: Mapped[str | None] = mapped_column(String(300))  # galaxy: Automation Hub's SSO token URL
    certificates: Mapped[str | None] = mapped_column(Text)
    # environment: the entries without their values, in order: [{"name": "AWS_ACCESS_KEY_ID", "file": false}].
    environment: Mapped[list | None] = mapped_column(Json)
    # AES-256-GCM over a JSON object with ssh_private_key, password,
    # become_password, ssh_key_passphrase and client_certificate, and an environment credential's values.
    # See crypto.py. Never returned by the API.
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    # Which secrets are set, so the API can show it without decrypting.
    has_ssh_private_key: Mapped[bool] = mapped_column(default=False)
    has_password: Mapped[bool] = mapped_column(default=False)
    has_become_password: Mapped[bool] = mapped_column(default=False)
    has_ssh_key_passphrase: Mapped[bool] = mapped_column(default=False)
    has_client_certificate: Mapped[bool] = mapped_column(default=False)
    # ssh: the secrets (ASKABLE) a launch enters instead of storing them; those aren't in secret.
    ask_at_launch: Mapped[list] = mapped_column(Json, default=list, server_default=text("'[]'::jsonb"))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ExecutionEnvironment(Owned, Base):
    """An image jobs run in: what workers pull, how, and what a worker's
    inspection found in it."""

    if TYPE_CHECKING:  # set for responses
        missing: list[str]
        use_count: int

    __tablename__ = "execution_environments"
    __table_args__ = (Owned._owner_unique(),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    image: Mapped[str] = mapped_column(String(1024))
    # "missing": pulled if the worker hasn't got it; "always": before each job; "never": put there by hand.
    pull: Mapped[str] = mapped_column(String(10), default="missing")
    # Glodrik's management EE, one per organization: made and kept up by the API (environments.ensure_built_in).
    built_in: Mapped[bool] = mapped_column(default=False)
    registry_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")  # kind "registry"
    registry_credential: Mapped[Credential | None] = relationship()
    # The latest inspection: {digest, python, ansible_core, ansible_runner, collections, tools, os}.
    inspection: Mapped[dict | None] = mapped_column(Json)
    # None (never asked), pending (a worker takes it at its next heartbeat), running, ok or failed.
    inspection_status: Mapped[str | None] = mapped_column(String(10))
    inspection_error: Mapped[str | None] = mapped_column(Text)
    inspection_worker: Mapped[str | None] = mapped_column(String(127))
    inspection_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    inspected_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class LibraryNamespace(Owned, Base):
    """A namespace of the Library: its collections, owned by the organization or a team.
    Names follow Galaxy's rules and are unique per organization, as each organization has a Library URL of its own."""

    if TYPE_CHECKING:  # set for responses
        collection_count: int
        role_count: int
        latest_at: datetime | None

    __tablename__ = "library_namespaces"
    __table_args__ = (UniqueConstraint("organization_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(64))
    description: Mapped[str] = mapped_column(Text, default="")
    links: Mapped[list] = mapped_column(Json, default=list)  # [{name, url}]
    # Filled by remote sources' syncs (created by them), or by publishing and uploading: never both, so a sync
    # can't overwrite what was published here, or the other way round.
    synced: Mapped[bool] = mapped_column(default=False)
    # Its icon (library_avatar.py): PNG, JPEG, GIF, WebP or SVG, uploaded here or copied by a sync from the remote
    # source's namespace of the name; an upload wins over syncs.
    avatar: Mapped[bytes | None] = mapped_column(LargeBinary, deferred=True)
    avatar_type: Mapped[str | None] = mapped_column(String(32))
    avatar_sha256: Mapped[str | None] = mapped_column(String(64))
    avatar_source: Mapped[str | None] = mapped_column(String(10))  # upload or sync
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class LibraryCollection(Base):
    """A collection or a role (kind) in a namespace. It goes when its last version is deleted. A role's versions
    are its tags (1.2.0, v1.2), ordered as ansible-galaxy orders them (library_store.version_key)."""

    __tablename__ = "library_collections"
    __table_args__ = (UniqueConstraint("namespace_id", "kind", "name"),)
    id: Mapped[uuid.UUID] = _id()
    namespace_id: Mapped[uuid.UUID] = _fk("library_namespaces.id", nullable=False)
    namespace: Mapped[LibraryNamespace] = relationship()
    kind: Mapped[str] = mapped_column(String(10), default="collection", server_default="collection")
    name: Mapped[str] = mapped_column(String(64))
    deprecated: Mapped[bool] = mapped_column(default=False)
    # Of the highest imported version, for lists and search: its version, description and tags.
    latest_version: Mapped[str | None] = mapped_column(String(128))
    description: Mapped[str] = mapped_column(Text, default="")
    tags: Mapped[list] = mapped_column(Json, default=list)
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class LibraryCollectionVersion(Base):
    """One version of a collection: its tarball (by SHA-256 in the Library's storage) and what its import found.
    Immutable once imported. state: importing (not installable yet), ok, or failed (kept with its import job)."""

    __tablename__ = "library_collection_versions"
    __table_args__ = (UniqueConstraint("collection_id", "version"),)
    id: Mapped[uuid.UUID] = _id()
    collection_id: Mapped[uuid.UUID] = _fk("library_collections.id", nullable=False, ondelete="CASCADE")
    collection: Mapped[LibraryCollection] = relationship()
    version: Mapped[str] = mapped_column(String(128))
    state: Mapped[str] = mapped_column(String(10), default="importing")
    source: Mapped[str] = mapped_column(String(10))  # publish (ansible-galaxy), upload (the UI) or sync
    sha256: Mapped[str] = mapped_column(String(64), index=True)
    size: Mapped[int] = mapped_column(BigInteger)
    # MANIFEST.json's collection_info: authors, description, license, tags, dependencies, repository, ...; a
    # role's galaxy_info of meta/main.yml.
    manifest: Mapped[dict] = mapped_column(Json, default=dict)
    requires_ansible: Mapped[str | None] = mapped_column(String(255))  # a role's min_ansible_version
    # The manifest's {"ns.name": "range"}; a role's meta/main.yml dependencies {"ns.role": "version" or "*"}.
    dependencies: Mapped[dict] = mapped_column(Json, default=dict)
    # Large (a collection's docs run to megabytes): loaded when one version's page reads them, not with lists.
    readme: Mapped[str] = mapped_column(Text, default="", deferred=True)
    contents: Mapped[list] = mapped_column(Json, default=list, deferred=True)  # [{content_type, name, description}]
    docs: Mapped[dict] = mapped_column(Json, default=dict, deferred=True)  # the import's docs of modules, plugins
    import_job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    import_error: Mapped[str | None] = mapped_column(Text)  # a short reason, as a failed sync's
    published_by_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    published_by: Mapped[str | None] = mapped_column(String(127))  # the username, kept after the user is deleted
    # A synced version's source, and its name kept after the source is deleted.
    remote_source_id: Mapped[uuid.UUID | None] = _fk("library_remote_sources.id", ondelete="SET NULL")
    remote_source_name: Mapped[str | None] = mapped_column(String(127))
    created_at: Mapped[datetime] = _created()
    imported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class LibraryRemoteSource(Owned, Base):
    """Where the Library copies collections and roles from:
    kind "galaxy", a Galaxy server (galaxy.ansible.com, an Automation Hub or another Glodrik's Library), or kind
    "git", a git repository with roles, reached through a git project's settings (project) or its own (url, a
    source control credential, proxy, CAs). A Galaxy server with a credential is the credential's (url ""), so its
    token goes nowhere else. What to sync is a list like a requirements.yml's, {name, version}: a
    namespace alone is all of it, version a range. A git source's roles are {name, path}: a role (in path, else
    roles/<name> or the repository's top) or a namespace (every role in path, else roles/); its versions are the
    tags (git_mode "tags": all the filters pick, or git_tag alone), each one every role's, or the commits of a
    branch (git_mode "branch": git_branch, else the default branch), 0.0.0+<date>.<time>.<commit>. git_seen is
    what the last sync found at each version, {version: {commit, roles}}, so the next fetches only what's new. The
    filters apply to every entry. A sync deletes the versions it brought that the filters no longer pick, and
    keeps those the server no longer lists."""

    if TYPE_CHECKING:  # set for responses
        sync_started_at: datetime | None

    __tablename__ = "library_remote_sources"
    __table_args__ = (Owned._owner_unique(),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(10), default="galaxy")  # galaxy or git
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id")  # git: the project's URL and connection
    project: Mapped[Project | None] = relationship()
    url: Mapped[str] = mapped_column(Text)  # git with a project, galaxy with a credential: ""
    # galaxy: a galaxy credential (token and SSO URL); git: a source control credential
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship(foreign_keys=[credential_id])
    proxy_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    proxy_credential: Mapped[Credential | None] = relationship(foreign_keys=[proxy_credential_id])
    # The worker zone its syncs run in (None: the main zone), for a server only that zone reaches.
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")
    ca_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    ca_credential: Mapped[Credential | None] = relationship(foreign_keys=[ca_credential_id])
    skip_tls_verify: Mapped[bool] = mapped_column(default=False)
    proxy_direct: Mapped[bool] = mapped_column(default=False)
    collections: Mapped[list] = mapped_column(Json, default=list)  # [{name, version}]
    roles: Mapped[list] = mapped_column(
        Json, default=list
    )  # [{name, version}]: ns.role or a namespace; git: {name, path}
    git_mode: Mapped[str] = mapped_column(String(10), default="tags")  # tags or branch
    git_tag: Mapped[str | None] = mapped_column(String(128))  # tags: only this one
    git_branch: Mapped[str | None] = mapped_column(String(255))  # branch: this one, else the default branch
    git_seen: Mapped[dict] = mapped_column(Json, default=dict)
    version_regex: Mapped[str | None] = mapped_column(String(255))
    latest_count: Mapped[int | None] = mapped_column(Integer)  # only the newest n versions of each
    ansible_version: Mapped[str | None] = mapped_column(String(32))  # only versions whose requires_ansible fits
    prereleases: Mapped[bool] = mapped_column(default=False)
    dependencies: Mapped[bool] = mapped_column(default=True)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=3600)
    sync_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL", use_alter=True, name="fk_library_remote_sources_sync_job_id")
    )
    sync_status: Mapped[str | None] = mapped_column(String(20))
    sync_error: Mapped[str | None] = mapped_column(Text)
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    created_at: Mapped[datetime] = _created()
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )

    @property
    def server_url(self) -> str:
        """Where a sync goes: the project's repository, the Galaxy credential's server, else the source's url."""
        if self.kind == "git" and self.project is not None:
            return self.project.url or ""
        if self.kind == "galaxy" and self.credential is not None:
            return self.credential.url or ""
        return self.url


gateway_group_members = Table(
    "gateway_group_members",
    Base.metadata,
    Column("group_id", ForeignKey("gateways.id", ondelete="CASCADE"), primary_key=True),
    Column("gateway_id", ForeignKey("gateways.id", ondelete="RESTRICT"), primary_key=True, index=True),
)


class Gateway(Owned, Base):
    """A gateway (kind "gateway": an address, maybe reached through another) or a group of gateways (kind "group":
    members, no address), whose jobs each go through one reachable member (jobspec.pick_gateway). Wherever a gateway
    can be set, a group can."""

    __tablename__ = "gateways"
    __table_args__ = (
        Owned._owner_unique(),
        CheckConstraint(
            "(kind = 'gateway' AND address IS NOT NULL AND port IS NOT NULL)"
            " OR (kind = 'group' AND address IS NULL AND port IS NULL AND via_id IS NULL)",
            name="gateways_kind_fields",
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    kind: Mapped[str] = mapped_column(String(20), default="gateway", server_default="gateway")
    address: Mapped[str | None] = mapped_column(String(253))
    port: Mapped[int | None] = mapped_column(Integer)  # 2222 for a gateway when not given (routes.create_gateway)
    via_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    via: Mapped[Gateway | None] = relationship(remote_side="Gateway.id")
    # A group's gateways (kind "gateway" only: groups don't nest).
    members: Mapped[list[Gateway]] = relationship(
        secondary=gateway_group_members,
        primaryjoin="Gateway.id == gateway_group_members.c.group_id",
        secondaryjoin="Gateway.id == gateway_group_members.c.gateway_id",
        order_by="Gateway.name",
    )
    created_at: Mapped[datetime] = _created()

    @property
    def member_ids(self) -> list[uuid.UUID]:
        return [g.id for g in self.members]


class Inventory(Owned, Base):
    if TYPE_CHECKING:  # set for responses
        host_count: int
        group_count: int
        manual_host_count: int
        disabled_host_count: int
        sources: list[Any]
        vars_in_effect: Any
        source_vars: list[Any]
        sourced_credential: Any
        sourced_gateway: Any
        sourced_zone: Any

    __tablename__ = "inventories"
    __table_args__ = (Owned._owner_unique(),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    # Its own variables for "all": the hand-made layer, before the sources' group_vars/all.
    vars: Mapped[dict] = mapped_column(Json, default=dict)
    # The gateway (or group) of hosts that get none from themselves or their groups.
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    gateway: Mapped[Gateway | None] = relationship()
    # The worker zone of hosts that get none from themselves or their groups (None: the main zone).
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")
    hosts: Mapped[list[Host]] = relationship(
        back_populates="inventory", cascade="all, delete-orphan", passive_deletes=True
    )
    groups: Mapped[list[Group]] = relationship(
        back_populates="inventory", cascade="all, delete-orphan", passive_deletes=True
    )
    created_at: Mapped[datetime] = _created()


# Memberships and nestings as they are, from every claim together:
# manual is the hand-made claim; group_host_sources and group_child_sources hold the sources' claims. A row
# exists while it has any claim (inventories.py keeps that true).
group_hosts = Table(
    "group_hosts",
    Base.metadata,
    Column("group_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("host_id", ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True),
    Column("manual", Boolean, nullable=False, server_default=true()),
)

group_children = Table(
    "group_children",
    Base.metadata,
    Column("parent_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("child_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("manual", Boolean, nullable=False, server_default=true()),
)

group_host_sources = Table(
    "group_host_sources",
    Base.metadata,
    Column("group_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("host_id", ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True, index=True),
)

group_child_sources = Table(
    "group_child_sources",
    Base.metadata,
    Column("parent_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("child_id", ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True),
    Column("source_id", ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True, index=True),
)

inventory_source_credentials = Table(
    "inventory_source_credentials",
    Base.metadata,
    Column("source_id", ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)

# A template's vault credentials (kind "vault"), each passed to Ansible with --vault-id; an inventory source's for
# its syncs; a team's and an organization's defaults.
template_vault_credentials = Table(
    "template_vault_credentials",
    Base.metadata,
    Column("template_id", ForeignKey("templates.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)
inventory_source_vault_credentials = Table(
    "inventory_source_vault_credentials",
    Base.metadata,
    Column("source_id", ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)
team_vault_credentials = Table(
    "team_vault_credentials",
    Base.metadata,
    Column("team_id", ForeignKey("teams.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)
organization_vault_credentials = Table(
    "organization_vault_credentials",
    Base.metadata,
    Column("organization_id", ForeignKey("organizations.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)

# A template's application credentials (kinds "environment" and "netbox"): their variables and files in the
# job's environment, for the playbook's API calls (NetBox, Satellite, IPA, ...).
template_application_credentials = Table(
    "template_application_credentials",
    Base.metadata,
    Column("template_id", ForeignKey("templates.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="RESTRICT"), primary_key=True, index=True),
)

# The credentials a job was given (jobspec.build, when the worker fetches its spec): a playbook job's inventory's
# hosts' and
# groups', its default, vault and application credentials and its EE's registry login; a sync's. Gone with either.
job_credentials = Table(
    "job_credentials",
    Base.metadata,
    Column("job_id", ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("credential_id", ForeignKey("credentials.id", ondelete="CASCADE"), primary_key=True, index=True),
)

# The notifiers attached to a job's places (for any event) while it ran, recorded with its status changes
# (notifications._before_commit): a notifier's Jobs tab. Gone with either.
job_notifiers = Table(
    "job_notifiers",
    Base.metadata,
    Column("job_id", ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("notifier_id", ForeignKey("notifiers.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Host(Base):
    """A host. manual: made by hand (the hand-made claim); address, port and vars are that claim's, the
    first layer. A source's claim is a HostSource; a host without any claim is deleted. enabled: switched on by
    hand, also on a sourced host; a job leaves the host out while it's off or a source's claim disables it."""

    __tablename__ = "hosts"
    __table_args__ = (UniqueConstraint("inventory_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    inventory_id: Mapped[uuid.UUID] = _fk("inventories.id", nullable=False, ondelete="CASCADE")
    inventory: Mapped[Inventory] = relationship(back_populates="hosts")
    name: Mapped[str] = mapped_column(String(253))
    manual: Mapped[bool] = mapped_column(default=True, server_default=true())
    address: Mapped[str] = mapped_column(String(253))
    port: Mapped[int | None] = mapped_column(Integer)  # None: its groups', credential's or connection's default
    vars: Mapped[dict] = mapped_column(Json, default=dict)
    claims: Mapped[list[HostSource]] = relationship(viewonly=True)
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship()
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    gateway: Mapped[Gateway | None] = relationship()
    zone_id: Mapped[uuid.UUID | None] = _fk(
        "zones.id"
    )  # its jobs' worker zone; None: its groups', else the inventory's
    enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    groups: Mapped[list[Group]] = relationship(secondary=group_hosts, back_populates="hosts")
    # Its token for host requests (host_requests.py), encrypted; made by the first job of a template that takes
    # them, which hands it to the host. Renewing it clears it.
    request_token: Mapped[bytes | None] = mapped_column(LargeBinary)


class HostFacts(Base):
    """A host's facts as its last job with the fact cache stored them (facts.py): Ansible's fact cache, which the
    next jobs get while they're newer than the settings' fact_cache_hours."""

    __tablename__ = "host_facts"
    host_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True)
    facts: Mapped[dict] = mapped_column(Json, default=dict)
    gathered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")


class HostFactChange(Base):
    """What a job changed in a host's facts: [{path, before, after}] (facts.diff), without the facts that change on
    every run (the time, free memory, uptime). The newest facts.KEEP_CHANGES of each host are kept."""

    __tablename__ = "host_fact_changes"
    __table_args__ = (Index("ix_host_fact_changes_host_time", "host_id", "time"),)
    id: Mapped[uuid.UUID] = _id()
    host_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"))
    job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    changes: Mapped[list] = mapped_column(Json, default=list)


class Group(Base):
    """A group; manual, vars and priority as for hosts. hosts and children are the memberships of every claim
    together; changing them here changes the hand-made claim (routes._set_members)."""

    __tablename__ = "groups"
    __table_args__ = (UniqueConstraint("inventory_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    inventory_id: Mapped[uuid.UUID] = _fk("inventories.id", nullable=False, ondelete="CASCADE")
    inventory: Mapped[Inventory] = relationship(back_populates="groups")
    name: Mapped[str] = mapped_column(String(255))
    manual: Mapped[bool] = mapped_column(default=True, server_default=true())
    vars: Mapped[dict] = mapped_column(Json, default=dict)
    priority: Mapped[int | None] = mapped_column(Integer)
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship()
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    gateway: Mapped[Gateway | None] = relationship()
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")
    hosts: Mapped[list[Host]] = relationship(secondary=group_hosts, back_populates="groups")
    children: Mapped[list[Group]] = relationship(
        secondary=group_children,
        primaryjoin=lambda: Group.id == group_children.c.parent_id,
        secondaryjoin=lambda: Group.id == group_children.c.child_id,
    )
    claims: Mapped[list[GroupSource]] = relationship(viewonly=True)


class InventorySource(Base):
    """Where an inventory's hosts and groups come from: ansible-inventory on a path in a project (kind "project"), or
    a plugin with the options and a credential of the kind (source_types.py).
    position orders the sources; later ones' variables win."""

    __tablename__ = "inventory_sources"
    __table_args__ = (UniqueConstraint("inventory_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    inventory_id: Mapped[uuid.UUID] = _fk("inventories.id", nullable=False, ondelete="CASCADE")
    inventory: Mapped[Inventory] = relationship()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    position: Mapped[int] = mapped_column(Integer, default=0)
    kind: Mapped[str] = mapped_column(String(20), default="project")
    options: Mapped[dict] = mapped_column(Json, default=dict)  # the plugin's; a project's source has none
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id")
    project: Mapped[Project | None] = relationship()
    path: Mapped[str] = mapped_column(Text, default="")
    # A branch, tag or commit of its own (the project must allow it): each sync syncs it first, as a template's.
    branch: Mapped[str | None] = mapped_column(String(255))
    limit: Mapped[str] = mapped_column(Text, default="", server_default="")  # ansible-inventory --limit; "": none
    verbosity: Mapped[int] = mapped_column(default=0, server_default="0")  # -v to -vvvvv
    # None: the worker's GLODRIK_MANAGEMENT_EE.
    execution_environment_id: Mapped[uuid.UUID | None] = _fk("execution_environments.id")
    execution_environment: Mapped[ExecutionEnvironment | None] = relationship()
    credentials: Mapped[list[Credential]] = relationship(
        secondary=inventory_source_credentials, order_by="Credential.name"
    )
    vault_credentials: Mapped[list[Credential]] = relationship(
        secondary=inventory_source_vault_credentials, order_by="Credential.name"
    )
    proxy_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    proxy_credential: Mapped[Credential | None] = relationship(foreign_keys=[proxy_credential_id])
    ca_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    ca_credential: Mapped[Credential | None] = relationship(foreign_keys=[ca_credential_id])
    sync_after_project: Mapped[bool] = mapped_column(default=False)
    # A sync that left out files it couldn't read removes nothing.
    keep_if_unread: Mapped[bool] = mapped_column(default=False)
    # The project brought a new commit while the source synced: it syncs again when that sync ends.
    sync_again: Mapped[bool] = mapped_column(default=False)
    update_on_launch: Mapped[bool] = mapped_column(default=False)
    update_cache_seconds: Mapped[int] = mapped_column(Integer, default=0)
    timeout_seconds: Mapped[int] = mapped_column(Integer, default=300)  # 0: none
    # The host variable (a dotted path) that says whether a host is enabled, and the value that means it is
    # (empty: a true value); "" for none (inventories.enabled_claim).
    enabled_var: Mapped[str] = mapped_column(String(255), default="", server_default="")
    enabled_value: Mapped[str] = mapped_column(String(255), default="", server_default="")
    # The machine credential and gateway (or group) of the hosts it reports that get none from themselves or their
    # groups (inventories.source_defaults); glodrik_credential and glodrik_gateway in its variables win.
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship(foreign_keys=[credential_id])
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    gateway: Mapped[Gateway | None] = relationship(foreign_keys=[gateway_id])
    # The source's variables for "all" (group_vars/all), a layer like its hosts' and groups'.
    all_vars: Mapped[dict] = mapped_column(Json, default=dict)
    # glodrik_credential and glodrik_gateway in those variables, by the names resolved at its last sync: the whole
    # inventory's, as Ansible reads "all" (inventories.inventory_connection).
    all_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    all_gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    all_zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")
    # The worker zone its syncs run in (None: the main zone), for a server only that zone reaches.
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")
    # The last successful sync: the project commit it read and when; the latest sync whatever its result.
    revision: Mapped[str | None] = mapped_column(String(64))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    sync_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL", use_alter=True, name="fk_inventory_sources_sync_job_id")
    )
    sync_status: Mapped[str | None] = mapped_column(String(20))
    sync_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()

    @property
    def vault_credential_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.vault_credentials]


class HostSource(Base):
    """A source's claim on a host, with its layer: variables, and address and port if it set them
    (ansible_host, ansible_port). enabled: what the source's enabled variable said, None without one. Its credential
    and gateway beat those set by hand on the host (inventories.host_connections)."""

    __tablename__ = "host_sources"
    host_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("hosts.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[InventorySource] = relationship(lazy="joined")
    vars: Mapped[dict] = mapped_column(Json, default=dict)
    address: Mapped[str | None] = mapped_column(String(253))
    port: Mapped[int | None] = mapped_column(Integer)
    enabled: Mapped[bool | None] = mapped_column()
    # glodrik_credential, glodrik_gateway and glodrik_zone in its variables, by the names resolved at the sync.
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")


class GroupSource(Base):
    """A source's claim on a group, with its variables and priority (ansible_group_priority)."""

    __tablename__ = "group_sources"
    group_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("groups.id", ondelete="CASCADE"), primary_key=True)
    source_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("inventory_sources.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    source: Mapped[InventorySource] = relationship(lazy="joined")
    vars: Mapped[dict] = mapped_column(Json, default=dict)
    priority: Mapped[int | None] = mapped_column(Integer)
    # As for hosts.
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id")
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")


class Project(Owned, Base):
    if TYPE_CHECKING:  # set for responses
        sync_step: Any
        sync_started_at: datetime | None

    __tablename__ = "projects"
    __table_args__ = (
        Owned._owner_unique(),
        # One built-in project per organization (commands.py).
        Index("ix_projects_built_in", "organization_id", unique=True, postgresql_where=text("kind = 'built_in'")),
    )
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    # "git", "local" (a directory on the worker for the lab and tests) or "built_in" (playbooks that come with the
    # worker, for built-in templates only: commands.py).
    kind: Mapped[str] = mapped_column(String(20), default="local")
    path: Mapped[str | None] = mapped_column(Text)  # local
    url: Mapped[str | None] = mapped_column(Text)  # git
    branch: Mapped[str | None] = mapped_column(String(255))  # branch, tag or commit; None: the remote's default
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")  # kind scm
    credential: Mapped[Credential | None] = relationship(foreign_keys=[credential_id])
    # Sync before every launch; a launch reuses a successful sync of the same branch younger than
    # update_cache_seconds (only with update_on_launch). allow_branch_override: templates may name a branch
    # of their own.
    update_on_launch: Mapped[bool] = mapped_column(default=False)
    update_cache_seconds: Mapped[int] = mapped_column(Integer, default=0)
    allow_branch_override: Mapped[bool] = mapped_column(default=False)
    # Submodules follow their branch instead of the pinned commit; Git LFS files are fetched.
    track_submodules: Mapped[bool] = mapped_column(default=False)
    lfs: Mapped[bool] = mapped_column(default=False)
    # git doesn't check the server's TLS certificate (http.sslVerify false); a CA credential is the better way.
    skip_tls_verify: Mapped[bool] = mapped_column(default=False)
    # Without a proxy credential: connect directly, not through the proxy the worker host passes into containers.
    proxy_direct: Mapped[bool] = mapped_column(default=False)
    sync_timeout_seconds: Mapped[int] = mapped_column(default=300)  # 0: none
    # Install collections/requirements.yml and roles/requirements.yml into a content commit.
    install_requirements: Mapped[bool] = mapped_column(default=True)
    # The sync's HTTP(S) proxy (a credential of kind proxy) and extra CAs (kind ca).
    proxy_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    proxy_credential: Mapped[Credential | None] = relationship(foreign_keys=[proxy_credential_id])
    ca_credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    ca_credential: Mapped[Credential | None] = relationship(foreign_keys=[ca_credential_id])
    # The last successful sync: its commit and the playbooks found in it.
    revision: Mapped[str | None] = mapped_column(String(64))
    playbooks: Mapped[list] = mapped_column(Json, default=list)
    submodules: Mapped[list] = mapped_column(Json, default=list)  # [{path, commit, module}]
    # The last successful sync's content commit: its commit plus installed collections and roles; None
    # without requirements.
    content_revision: Mapped[str | None] = mapped_column(String(64))
    # The branch of the last successful sync, as the sync found it: without a branch set, the default.
    synced_branch: Mapped[str | None] = mapped_column(String(255))
    synced_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The latest sync job, whatever its result.
    sync_job_id: Mapped[uuid.UUID | None] = mapped_column(
        ForeignKey("jobs.id", ondelete="SET NULL", use_alter=True, name="fk_projects_sync_job_id")
    )
    sync_status: Mapped[str | None] = mapped_column(String(20))
    description: Mapped[str] = mapped_column(Text, default="")
    # What the last successful sync's commit offers: {"playbooks", "roles", "collections"} (the worker's
    # catalog.py); None before the first sync that reported it.
    catalog: Mapped[dict | None] = mapped_column(Json)
    # Why the last sync failed, in short (from the worker); None after a successful one.
    sync_error: Mapped[str | None] = mapped_column(Text)
    # Sync on push (webhooks.py): on, with webhook secrets to check pushes against (made on the Permissions
    # tab); off refuses pushes but keeps the secrets. webhook_pending: a push came while a sync ran, so
    # another sync follows it.
    sync_on_push: Mapped[bool] = mapped_column(default=False)
    webhook_pending: Mapped[bool] = mapped_column(default=False)
    webhook_secrets: Mapped[list[WebhookSecret]] = relationship(
        order_by="WebhookSecret.created_at", lazy="selectin", passive_deletes=True
    )

    @property
    def webhook_secret_count(self) -> int:
        return len(self.webhook_secrets)

    created_at: Mapped[datetime] = _created()


class WebhookSecret(Base):
    """A secret a git server signs its push webhooks with (or sends, GitLab), for a project's sync on push.
    Several per project: to rotate without a gap, and for mirrors. Encrypted (webhooks.encrypt); the API
    shows it once, when it's made."""

    __tablename__ = "project_webhook_secrets"
    __table_args__ = (UniqueConstraint("project_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    project_id: Mapped[uuid.UUID] = _fk("projects.id", nullable=False, ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(127))
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    created_by: Mapped[str | None] = mapped_column(String(255))  # the username as it was
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class TemplateWebhookSecret(Base):
    """A secret a caller of a template's webhook signs its requests with (or sends), as a project's
    WebhookSecret. Encrypted (webhooks.encrypt, of "template"); the API shows it once, when it's made. source: who
    calls with it (webhooks.SOURCES); a git server's credential (kind scm) reports each job's result to the commit."""

    __tablename__ = "template_webhook_secrets"
    __table_args__ = (UniqueConstraint("template_id", "name"),)
    id: Mapped[uuid.UUID] = _id()
    template_id: Mapped[uuid.UUID] = _fk("templates.id", nullable=False, ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(127))
    secret: Mapped[bytes] = mapped_column(LargeBinary)
    source: Mapped[str] = mapped_column(String(20), default="generic")
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship()
    created_by: Mapped[str | None] = mapped_column(String(255))  # the username as it was
    created_at: Mapped[datetime] = _created()
    last_used_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class CommitStatus(Base):
    """A job's status to report to the commit its webhook launched it for (an outbox, filled in the job's
    transaction; commit_status.py sends them): state pending, success, failure or error; status pending, sent,
    failed or replaced (a newer state came before it was sent)."""

    __tablename__ = "commit_statuses"
    id: Mapped[uuid.UUID] = _id()
    job_id: Mapped[uuid.UUID] = _fk("jobs.id", nullable=False, ondelete="CASCADE")
    state: Mapped[str] = mapped_column(String(10))
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class Folder(Base):
    """A folder of templates in a team. Names are unique among siblings, also at the team's top level."""

    __tablename__ = "folders"
    __table_args__ = (UniqueConstraint("team_id", "parent_id", "name", postgresql_nulls_not_distinct=True),)
    id: Mapped[uuid.UUID] = _id()
    team_id: Mapped[uuid.UUID] = _fk("teams.id", nullable=False)
    name: Mapped[str] = mapped_column(String(127))
    parent_id: Mapped[uuid.UUID | None] = _fk("folders.id")
    created_at: Mapped[datetime] = _created()


# The ansible-playbook options a template sets and a job ran with. Empty, false or 0: Ansible's own default (forks: the
# project's ansible.cfg, else 5). check_mode is the job type: true is check, false run. PROMPTED_OPTIONS are also
# prompts (schemas.Prompt); force handlers and become are the template's alone.
PROMPTED_OPTIONS = ("job_tags", "skip_tags", "check_mode", "diff_mode", "verbosity", "forks", "start_at_task")
RUN_OPTIONS = (*PROMPTED_OPTIONS, "force_handlers", "become")


class RunOptions:
    """RUN_OPTIONS as columns: a template's settings, and what a job ran with (the template's or a launch's)."""

    job_tags: Mapped[str] = mapped_column(Text, default="", server_default="")  # --tags, comma-separated
    skip_tags: Mapped[str] = mapped_column(Text, default="", server_default="")  # --skip-tags
    check_mode: Mapped[bool] = mapped_column(default=False, server_default=false())  # --check
    diff_mode: Mapped[bool] = mapped_column(default=False, server_default=false())  # --diff
    verbosity: Mapped[int] = mapped_column(default=0, server_default="0")  # -v to -vvvvv
    forks: Mapped[int] = mapped_column(default=0, server_default="0")
    start_at_task: Mapped[str] = mapped_column(Text, default="", server_default="")
    force_handlers: Mapped[bool] = mapped_column(default=False, server_default=false())
    become: Mapped[bool] = mapped_column(default=False, server_default=false())  # --become for every play


class Template(RunOptions, Base):
    __tablename__ = "templates"
    __table_args__ = (
        UniqueConstraint("team_id", "folder_id", "name", postgresql_nulls_not_distinct=True),
        Index(
            "ix_templates_built_in", "team_id", "built_in", unique=True, postgresql_where=text("built_in IS NOT NULL")
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    team_id: Mapped[uuid.UUID] = _fk("teams.id", nullable=False)
    team: Mapped[Team] = relationship()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    folder_id: Mapped[uuid.UUID | None] = _fk("folders.id")
    project_id: Mapped[uuid.UUID] = _fk("projects.id", nullable=False)
    project: Mapped[Project] = relationship()
    playbook: Mapped[str] = mapped_column(Text)
    # Which template that comes with Glodrik it is ("run_commands"), or None for the others (commands.py): every team
    # has one, with the built-in project, its playbook and its survey fixed.
    built_in: Mapped[str | None] = mapped_column(String(20))
    # A branch, tag or commit of its own (the project must allow it); every launch syncs it first.
    branch: Mapped[str | None] = mapped_column(String(255))
    # None only if the launch chooses one (the inventory prompt).
    inventory_id: Mapped[uuid.UUID | None] = _fk("inventories.id")
    inventory: Mapped[Inventory | None] = relationship()
    # A machine credential for the job's hosts that get none from their host or groups (it doesn't win
    # over them, unlike in AAP); below it come the team's and the organization's defaults.
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    credential: Mapped[Credential | None] = relationship(foreign_keys=[credential_id])
    vault_credentials: Mapped[list[Credential]] = relationship(
        secondary=template_vault_credentials, order_by="Credential.name"
    )
    application_credentials: Mapped[list[Credential]] = relationship(
        secondary=template_application_credentials, order_by="Credential.name"
    )
    # None: the team's default, else the organization's, else the built-in one (effective_environment).
    execution_environment_id: Mapped[uuid.UUID | None] = _fk("execution_environments.id")
    execution_environment: Mapped[ExecutionEnvironment | None] = relationship()
    limit: Mapped[str] = mapped_column(Text)  # never empty: "all" for every host
    # What a launch may choose instead of the template's (PROMPTS); nothing else can be changed at launch.
    prompts: Mapped[list] = mapped_column(Json, default=list)
    # Host names in the inventory the playbook delegates to without its plays matching them. With strict
    # scope only these and the matched hosts get connections; otherwise they're opened at once.
    delegate_hosts: Mapped[list] = mapped_column(Json, default=list)
    # Only the matched hosts and delegate_hosts, none added at run time; otherwise every host of the inventory
    # and hosts added at run time get connections on demand.
    strict_scope: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Its jobs may run at the same time; otherwise a job waits until the one before it is done (dispatch.py).
    allow_simultaneous: Mapped[bool] = mapped_column(default=False, server_default=false())
    # Its jobs get the hosts' stored facts (Ansible's fact cache) and store what they gather (facts.py).
    fact_cache: Mapped[bool] = mapped_column(default=True, server_default=true())
    extra_vars: Mapped[dict] = mapped_column(Json, default=dict)
    # A dynamic survey, normalized by survey.check, and the YAML the form made it
    # from (for editing only; null if it was set without one).
    survey: Mapped[dict | None] = mapped_column(Json)
    survey_source: Mapped[str | None] = mapped_column(Text)
    # Off: launches, schedules, webhooks and host requests leave the survey out; it stays as it is.
    survey_enabled: Mapped[bool] = mapped_column(default=True, server_default=true())
    # Defaults of password questions: {variable: the value encrypted with the template's id and the variable
    # (crypto.encrypt_value, owner "survey-default:<variable>"), base64}; never shown. A launch that leaves such a
    # question empty gets its default.
    survey_secret_defaults: Mapped[dict] = mapped_column(Json, default=dict, server_default=text("'{}'::jsonb"))
    timeout_seconds: Mapped[int] = mapped_column(default=0)  # 0: none; jobs of many hours are normal
    # Launch by webhook (webhooks.py): on or off; who may call is in webhook_secrets, each with its source. Its
    # jobs run for the template's team, as its schedules do: no user's rights.
    webhook_enabled: Mapped[bool] = mapped_column(default=False)
    webhook_secrets: Mapped[list[TemplateWebhookSecret]] = relationship(
        cascade="all, delete-orphan", order_by="TemplateWebhookSecret.name"
    )
    # Host requests (host_requests.py): a host of the inventory asks for a run of itself, on the host request port.
    # auth: "token" (each host's own, Host.request_token) or "certificate" (a client certificate that the CA
    # credential host_request_ca_id signed, naming the host as one of host_request_match's rules says: [{"field":
    # san_dns | san_ip | subject_cn, "value": text with the host's variables as {{ name }}}]); reported_address:
    # connect to the address the host reports (else the request's), for that job only. Its jobs run for the
    # template's team, as webhooks' do.
    host_requests_enabled: Mapped[bool] = mapped_column(default=False)
    host_request_auth: Mapped[str] = mapped_column(String(20), default="token")
    host_request_ca_id: Mapped[uuid.UUID | None] = _fk("credentials.id")
    host_request_ca: Mapped[Credential | None] = relationship(foreign_keys=[host_request_ca_id])
    host_request_match: Mapped[list] = mapped_column(
        Json, default=lambda: [{"field": "san_dns", "value": "{{ inventory_hostname }}"}]
    )
    host_request_reported_address: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = _created()

    @property
    def webhook_secret_count(self) -> int:
        return len(self.webhook_secrets)

    @property
    def vault_credential_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.vault_credentials]

    @property
    def application_credential_ids(self) -> list[uuid.UUID]:
        return [c.id for c in self.application_credentials]

    @property
    def effective_environment(self) -> tuple[ExecutionEnvironment | None, str | None]:
        """The execution environment its jobs run in, and where it comes from: "template", "team", "organization"
        or "built_in". None only if the installation has no management EE."""
        org = self.team.organization
        for ee, where in (
            (self.execution_environment, "template"),
            (self.team.default_execution_environment, "team"),
            (org.default_execution_environment, "organization"),
            (org.built_in_environment, "built_in"),
        ):
            if ee is not None:
                return ee, where
        return None, None

    @property
    def effective_execution_environment_id(self) -> uuid.UUID | None:
        ee, _ = self.effective_environment
        return ee.id if ee else None

    @property
    def execution_environment_from(self) -> str | None:
        return self.effective_environment[1]

    @property
    def ee_image(self) -> str | None:
        ee, _ = self.effective_environment
        return ee.image if ee else None


# The inventory syncs a launch waits for (update on launch), besides its project sync (Job.sync_job_id).
job_inventory_syncs = Table(
    "job_inventory_syncs",
    Base.metadata,
    Column("job_id", ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True),
    Column("sync_job_id", ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True, index=True),
)


class Job(RunOptions, Base):
    """A playbook run of a template, a project sync (kind "project_sync", template_id null), an inventory
    source's sync (kind "inventory_sync": inventory_source_id, inventory_id and the project's commit it read), or
    the Library's import of a collection version (kind "library_import") or a remote source's sync ("library_sync")."""

    __tablename__ = "jobs"
    __table_args__ = (
        Index("ix_jobs_project_created", "project_id", "created_at"),
        Index(
            "ix_jobs_external_running",
            "reported_at",
            postgresql_where=text("kind = 'external' AND status = 'running'"),
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    # Shown as #1847: a sequence over all jobs, in launch order (migration 0023).
    number: Mapped[int] = mapped_column(BigInteger, server_default=text("nextval('jobs_number_seq')"), unique=True)
    kind: Mapped[str] = mapped_column(String(20), default="playbook", server_default="playbook")
    # What started it: manual (a user's launch or sync), relaunch, webhook (a push), launch (the sync a
    # launch waits for), schedule.
    trigger: Mapped[str] = mapped_column(String(20), default="manual", server_default="manual")
    schedule_id: Mapped[uuid.UUID | None] = _fk("schedules.id", ondelete="SET NULL")
    schedule_name: Mapped[str | None] = mapped_column(String(127))  # kept if the schedule is deleted
    # The template's project at launch (or the synced project) and the commit the job ran;
    # a sync sets the commit it fetched. None for local projects.
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id", ondelete="SET NULL")
    project_revision: Mapped[str | None] = mapped_column(String(64))
    # The branch, tag or commit synced (a sync) or launched from (a playbook job); None: the remote's default.
    project_branch: Mapped[str | None] = mapped_column(String(255))
    # The submodules' commits, as synced: [{path, commit, module}].
    project_submodules: Mapped[list] = mapped_column(Json, default=list)
    # The content commit the job ran (or a sync made): project_revision plus installed requirements.
    project_content_revision: Mapped[str | None] = mapped_column(String(64))
    # A sync's: where other workers copy the project's clone from (the sync worker's GLODRIK_PROJECT_SOURCE).
    project_source: Mapped[str | None] = mapped_column(String(1024))
    # Seconds from the start the worker (and failing that, the API) allows; 0: none.
    timeout_seconds: Mapped[int] = mapped_column(default=0, server_default="0")
    # A playbook job's scope: its template's strict_scope at launch (true for jobs from before the choice).
    strict_scope: Mapped[bool | None] = mapped_column()
    # A playbook job's sync before it runs (update on launch, a template branch); the job is "waiting"
    # until that and its inventory syncs (job_inventory_syncs) finish.
    sync_job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    inventory_syncs: Mapped[list[Job]] = relationship(
        secondary=job_inventory_syncs,
        primaryjoin=lambda: Job.id == job_inventory_syncs.c.job_id,
        secondaryjoin=lambda: Job.id == job_inventory_syncs.c.sync_job_id,
        order_by=lambda: Job.created_at,
        viewonly=True,
    )
    template_id: Mapped[uuid.UUID | None] = _fk("templates.id", ondelete="SET NULL")
    template: Mapped[Template | None] = relationship()
    template_name: Mapped[str] = mapped_column(String(127))  # kept if the template goes away; a sync's project
    # The template's team at launch (a sync: the project's owner); jobs stay visible there. Deleting the
    # organization (only possible once it's empty) deletes its jobs.
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False, ondelete="CASCADE")
    team_id: Mapped[uuid.UUID | None] = _fk("teams.id", ondelete="SET NULL")
    # The template's inventory at launch, so a host's job history stays right
    # when the template changes later.
    inventory_id: Mapped[uuid.UUID | None] = _fk("inventories.id", ondelete="SET NULL")
    launched_by_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    launched_by: Mapped[str | None] = mapped_column(String(63))  # username, kept if the user goes away
    # waiting (for its sync), pending, running, successful, failed, error, canceled
    status: Mapped[str] = mapped_column(String(20), default="pending", index=True)
    limit: Mapped[str | None] = mapped_column(Text)
    extra_vars: Mapped[dict] = mapped_column(Json, default=dict)
    # Secret survey answers (password questions), encrypted with the job's id (crypto.encrypt_vars), and
    # their names to show; they're not in extra_vars, and the worker masks them in the output.
    secret_vars: Mapped[bytes | None] = mapped_column(LargeBinary)
    secret_var_names: Mapped[list] = mapped_column(Json, default=list)
    # Machine credentials' secrets entered at launch ({credential id: {secret: value}}, crypto.encrypt_vars with
    # owner "asked"); removed when the job ends.
    asked_secrets: Mapped[bytes | None] = mapped_column(LargeBinary)
    fact_cache: Mapped[bool] = mapped_column(default=False, server_default=false())  # the template's, at launch
    rc: Mapped[int | None] = mapped_column(Integer)
    ee_digest: Mapped[str | None] = mapped_column(Text)
    scope: Mapped[list] = mapped_column(Json, default=list)
    error: Mapped[str | None] = mapped_column(Text)  # why the job couldn't run, if it couldn't
    event_count: Mapped[int | None] = mapped_column(Integer)  # events the worker sent, set at finish
    # What its worker does before the job's output starts (pulling the image, reading the project), and since when.
    step: Mapped[str | None] = mapped_column(String(500))
    step_started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    certificate_issued_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # once per job
    # Certificates for hosts added at run time behind a gateway, one destination each (capped per job).
    runtime_certificates: Mapped[int] = mapped_column(default=0, server_default="0")
    # The member each gateway group its hosts use went through, by the group's id (jobspec.pick_gateway).
    gateway_picks: Mapped[dict | None] = mapped_column(Json)
    worker: Mapped[str | None] = mapped_column(String(127))
    # The zone it runs in, as dispatch found it from its hosts or source (None: the main zone).
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id", ondelete="SET NULL")
    # The worker the API dispatched the job to (dispatch.py), and why a pending job has none.
    assigned_worker: Mapped[str | None] = mapped_column(String(127), index=True)
    assigned_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    pending_reason: Mapped[str | None] = mapped_column(Text)
    # Since when dispatch has found no eligible worker for it (None while it has one); the dispatcher ends it after
    # GLODRIK_NO_WORKER_TIMEOUT_SECONDS.
    no_worker_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # A machine's update (updates.py): not on this worker, which is the machine's own; and not dispatched before
    # held_until, while other jobs still use the gateway that it restarts.
    excluded_worker: Mapped[str | None] = mapped_column(String(127))
    held_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # Cancelling (routes.cancel_job): a running job's cancel is requested, its worker stops it and reports
    # "canceled"; canceled_by also on jobs canceled before they ran.
    cancel_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # From the worker, e.g. LFS files that stayed pointer files.
    warnings: Mapped[list] = mapped_column(Json, default=list)
    # A successful sync's automation content (catalog.py), as the project's catalog.
    project_catalog: Mapped[dict | None] = mapped_column(Json)
    # A successful sync's playbooks (a template's branch gets its suggestions from them).
    project_playbooks: Mapped[list | None] = mapped_column(Json)
    canceled_by: Mapped[str | None] = mapped_column(String(150))
    # An inventory sync's source, and what it changed: {hosts_added, …, groups_removed} (inventories.Changes).
    inventory_source_id: Mapped[uuid.UUID | None] = _fk("inventory_sources.id", ondelete="SET NULL")
    inventory_changes: Mapped[dict | None] = mapped_column(Json)
    # The Library's jobs: an import's namespace (kind "library_import"), a remote
    # source's sync (kind "library_sync"), and what a sync brought: {imported, failed, skipped, collections}.
    library_namespace_id: Mapped[uuid.UUID | None] = _fk("library_namespaces.id", ondelete="SET NULL")
    library_remote_source_id: Mapped[uuid.UUID | None] = _fk("library_remote_sources.id", ondelete="SET NULL")
    library_result: Mapped[dict | None] = mapped_column(Json)
    # An external run's (kind "external"): where and how it ran, as its callback
    # plugin reported it: {controller, user, cwd, ansible_version, plugin_version, check_mode, tags, skip_tags,
    # inventories, git: {commit, branch, remote, dirty}}. The reporting token it came with, and its last report
    # (the reaper ends runs that stop reporting).
    external: Mapped[dict | None] = mapped_column(Json)
    # Launched by its template's webhook (trigger "webhook"): {source, secret (its name), secret_id, event, commit,
    # branch, status (where the commit's status goes: provider, url, commit; None: not reported), status_error (why
    # not), vars (the extra variables and survey answers its body gave)} and payload, the request's body, which
    # reaches the job as glodrik_webhook_payload.
    webhook: Mapped[dict | None] = mapped_column(Json, deferred=True)
    # Launched by a host request (trigger "host_request", host_requests.py): {host, address (where it connects, for
    # this job only; None: the inventory's), auth (token or certificate), vars (the names the request's variables
    # gave)}. Relaunches keep it.
    host_request: Mapped[dict | None] = mapped_column(Json)
    if TYPE_CHECKING:  # set for one job's response (routes.get_job)
        commit_status: CommitStatus | None

    @property
    def webhook_info(self) -> dict | None:
        """Job.webhook without the payload (only a webhook job's is loaded)."""
        if self.trigger != "webhook" or self.kind != "playbook" or not self.webhook:
            return None
        w = self.webhook
        return {
            **{k: w.get(k) for k in ("source", "secret", "event", "branch", "commit", "status_error")},
            "vars": w.get("vars") or [],
            "reports_status": bool(w.get("status")),
        }

    # A test run's (trigger "cli", no template): what a template would hold, {credential_id, vault_credential_ids,
    # delegate_hosts}; its inventory, playbook, EE, limit, scope and timeout are the job's own columns. A template's
    # job: the credentials chosen at launch instead of the template's ({credential_id, vault_credential_ids,
    # application_credential_ids}, each only if chosen).
    run_settings: Mapped[dict | None] = mapped_column(Json)
    report_token_id: Mapped[uuid.UUID | None] = _fk("report_tokens.id", ondelete="SET NULL")
    reported_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The template's playbook and EE image at launch, kept for statistics (the template may change).
    playbook: Mapped[str | None] = mapped_column(Text)
    ee_image: Mapped[str | None] = mapped_column(Text)
    # The execution environment it was launched with (ee_image is its image then); kept as null if it's deleted.
    execution_environment_id: Mapped[uuid.UUID | None] = _fk("execution_environments.id", ondelete="SET NULL")
    execution_environment: Mapped[ExecutionEnvironment | None] = relationship()
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    summarized_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # see summaries.py
    output_deleted_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))  # retention

    @property
    def inventory_sync_ids(self) -> list[uuid.UUID]:
        return [j.id for j in self.inventory_syncs]


class Schedule(Base):
    """Launches a template, or syncs a project, an inventory source or the Library's remote source, by a rule in a
    time zone (recurrence.py). Exactly one of the targets is set; it runs for the target's
    team (or organization), not with a person's rights: a template schedule's choices are checked against what the
    team may use at every run (access.TeamAccess)."""

    __tablename__ = "schedules"
    id: Mapped[uuid.UUID] = _id()
    organization_id: Mapped[uuid.UUID] = _fk("organizations.id", nullable=False, ondelete="CASCADE")
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    template_id: Mapped[uuid.UUID | None] = _fk("templates.id", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id", ondelete="CASCADE")
    inventory_source_id: Mapped[uuid.UUID | None] = _fk("inventory_sources.id", ondelete="CASCADE")
    remote_source_id: Mapped[uuid.UUID | None] = _fk("library_remote_sources.id", ondelete="CASCADE")
    enabled: Mapped[bool] = mapped_column(default=True)
    timezone: Mapped[str] = mapped_column(String(63))
    rule: Mapped[dict] = mapped_column(Json)  # recurrence.check's normal form
    # skip: no run while the schedule's last job hasn't finished; run: start one anyway.
    overlap: Mapped[str] = mapped_column(String(10), default="skip")
    # A template's launch: limit (null: the template's), extra variables, survey answers (the secret ones
    # encrypted with the schedule's id, crypto.encrypt_vars), and what it chose instead of the template's for its
    # other prompts ({inventory_id, credential_id, ...}, as LaunchIn names them, each only if chosen).
    limit: Mapped[str | None] = mapped_column(Text)
    choices: Mapped[dict] = mapped_column(Json, default=dict)
    extra_vars: Mapped[dict] = mapped_column(Json, default=dict)
    survey: Mapped[dict] = mapped_column(Json, default=dict)
    secret_vars: Mapped[bytes | None] = mapped_column(LargeBinary)
    # Who created or last changed it: its runs are for the target's team (TeamAccess), not this user's rights;
    # notifiers that notify the launcher tell them.
    changed_by_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    next_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), index=True)
    last_run_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    # Why the last due run started no job (skipped, missed, refused), until one starts.
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()


class Notifier(Owned, Base):
    """Where notifications go: kind "email" through an SMTP credential, to
    fixed addresses and optionally to whoever launched the job (their user's e-mail address); kind "teams" to a
    Teams Workflows webhook (its URL encrypted in secret), optionally with an Entra app's token (credential of
    kind entra); kind "slack" to a Slack app's incoming webhook (its URL encrypted in secret)."""

    __tablename__ = "notifiers"
    __table_args__ = (Owned._owner_unique(),)
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127))
    description: Mapped[str] = mapped_column(Text, default="")
    kind: Mapped[str] = mapped_column(String(20), default="email")
    credential_id: Mapped[uuid.UUID | None] = _fk("credentials.id")  # email: smtp; teams: entra, optional
    sender: Mapped[str] = mapped_column(String(254), default="")  # email
    secret: Mapped[bytes | None] = mapped_column(LargeBinary)  # teams, slack: the webhook URL (crypto.encrypt_value)
    webhook_host: Mapped[str | None] = mapped_column(String(253))  # teams, slack: where it posts, to show

    @property
    def has_webhook_url(self) -> bool:
        return self.secret is not None

    recipients: Mapped[list] = mapped_column(Json, default=list)
    notify_launcher: Mapped[bool] = mapped_column(default=False)
    # The time zone of the times in its mails (an IANA name), and whether failed tasks' output goes in them.
    timezone: Mapped[str] = mapped_column(String(64), default="UTC", server_default="UTC")
    include_output: Mapped[bool] = mapped_column(default=True, server_default="true")
    created_at: Mapped[datetime] = _created()


class NotificationSubscription(Base):
    """A notifier attached to one place, for some events: started, succeeded, failed, not_started (a
    scheduled run that didn't start). Exactly one scope is set: an organization or a team (all their jobs),
    a folder (its templates' jobs, subfolders included), a template, a project (its syncs), an inventory
    (its sources' syncs), a Library namespace (imports into it) or remote source (its syncs)."""

    __tablename__ = "notification_subscriptions"
    __table_args__ = (
        UniqueConstraint(
            "notifier_id",
            "organization_id",
            "team_id",
            "folder_id",
            "template_id",
            "project_id",
            "inventory_id",
            "namespace_id",
            "remote_source_id",
            postgresql_nulls_not_distinct=True,
        ),
    )
    id: Mapped[uuid.UUID] = _id()
    notifier_id: Mapped[uuid.UUID] = _fk("notifiers.id", nullable=False, ondelete="CASCADE")
    organization_id: Mapped[uuid.UUID | None] = _fk("organizations.id", ondelete="CASCADE")
    team_id: Mapped[uuid.UUID | None] = _fk("teams.id", ondelete="CASCADE")
    folder_id: Mapped[uuid.UUID | None] = _fk("folders.id", ondelete="CASCADE")
    template_id: Mapped[uuid.UUID | None] = _fk("templates.id", ondelete="CASCADE")
    project_id: Mapped[uuid.UUID | None] = _fk("projects.id", ondelete="CASCADE")
    inventory_id: Mapped[uuid.UUID | None] = _fk("inventories.id", ondelete="CASCADE")
    namespace_id: Mapped[uuid.UUID | None] = _fk("library_namespaces.id", ondelete="CASCADE")
    remote_source_id: Mapped[uuid.UUID | None] = _fk("library_remote_sources.id", ondelete="CASCADE")
    events: Mapped[list] = mapped_column(Json, default=list)
    created_at: Mapped[datetime] = _created()


class Notification(Base):
    """One notification to send (an outbox, filled in the transaction of the job's change; notifications.py
    sends them): pending, sent or failed after its attempts."""

    __tablename__ = "notifications"
    id: Mapped[uuid.UUID] = _id()
    notifier_id: Mapped[uuid.UUID] = _fk("notifiers.id", nullable=False, ondelete="CASCADE")
    event: Mapped[str] = mapped_column(String(20))
    job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    schedule_id: Mapped[uuid.UUID | None] = _fk("schedules.id", ondelete="SET NULL")
    detail: Mapped[str | None] = mapped_column(Text)  # a schedule's reason, a test's note
    subject: Mapped[str | None] = mapped_column(Text)  # as sent
    recipients: Mapped[list] = mapped_column(Json, default=list)  # as sent
    status: Mapped[str] = mapped_column(String(10), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    next_attempt_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)
    last_error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    sent_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class SettingValue(Base):
    """An installation-wide setting set on the settings page (settings.FIELDS, settings_store.py); a secret one
    encrypted. Settings the environment sets aren't stored."""

    __tablename__ = "settings"
    key: Mapped[str] = mapped_column(String(63), primary_key=True)
    value: Mapped[Any] = mapped_column(Json, nullable=True)
    secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class ApiHost(Base):
    """A host with API instances, by its name in the topology (GLODRIK_API_NAME), and the version it last ran: for
    Glodrik's level during a rolling update (versions.py). Kept up by the instances' heartbeats."""

    __tablename__ = "api_hosts"
    name: Mapped[str] = mapped_column(String(127), primary_key=True)
    version: Mapped[str] = mapped_column(String(63))
    seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class Machine(Base):
    """A machine of the installation, registered by the installer (python -m glodrik_api ensure-machines): its name in
    the installer's inventory, its API's and worker's name in the topology (instance), and what runs there (services:
    the inventory's groups glodrik, glodrik_database, glodrik_workers and glodrik_gateways). host: the machine in the
    built-in inventory that updates run on (updates.py)."""

    __tablename__ = "machines"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(253), unique=True)
    instance: Mapped[str] = mapped_column(String(253))
    # The installer's last address and port of it; its host's may be another, as an administrator set it.
    address: Mapped[str] = mapped_column(String(253), default="", server_default="")
    port: Mapped[int | None] = mapped_column(Integer)
    services: Mapped[list] = mapped_column(Json, default=list)
    # What the installer's last run or the last update installed; its API and worker report theirs themselves.
    version: Mapped[str] = mapped_column(String(63), default="", server_default="")
    # Variables of the installer's inventory that keep the machine from following releases (glodrik_version, …).
    fixed: Mapped[list] = mapped_column(Json, default=list)
    local: Mapped[bool] = mapped_column(default=False, server_default=false())  # the installer ran on it
    host_id: Mapped[uuid.UUID | None] = _fk("hosts.id")
    host: Mapped[Host | None] = relationship()
    gateway_id: Mapped[uuid.UUID | None] = _fk("gateways.id", ondelete="SET NULL")
    gateway: Mapped[Gateway | None] = relationship()
    created_at: Mapped[datetime] = _created()


class UpdateRun(Base):
    """An update of machines to a version, one after the other (updates.py). status: running, successful, failed or
    stopped (after a machine, by an administrator)."""

    __tablename__ = "update_runs"
    __table_args__ = (
        Index("ix_update_runs_running", "status", unique=True, postgresql_where=text("status = 'running'")),
    )
    id: Mapped[uuid.UUID] = _id()
    version: Mapped[str] = mapped_column(String(63))
    status: Mapped[str] = mapped_column(String(20), default="running")
    stop_requested: Mapped[bool] = mapped_column(default=False, server_default=false())
    trigger: Mapped[str] = mapped_column(String(20))  # its jobs', as Job.trigger
    extra_vars: Mapped[dict] = mapped_column(Json, default=dict)  # its jobs'
    schedule_id: Mapped[uuid.UUID | None] = _fk("schedules.id", ondelete="SET NULL")
    launched_by_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    launched_by: Mapped[str | None] = mapped_column(String(150))
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    steps: Mapped[list[UpdateStep]] = relationship(cascade="all, delete-orphan", order_by="UpdateStep.position")


class UpdateStep(Base):
    """A machine of an update run. status: pending, running (its job), verifying (until the machine is back on the new
    version), successful, failed or skipped."""

    __tablename__ = "update_steps"
    __table_args__ = (UniqueConstraint("run_id", "position"),)
    id: Mapped[uuid.UUID] = _id()
    run_id: Mapped[uuid.UUID] = _fk("update_runs.id", nullable=False, ondelete="CASCADE")
    position: Mapped[int] = mapped_column()
    machine_id: Mapped[uuid.UUID | None] = _fk("machines.id", ondelete="SET NULL")
    machine: Mapped[Machine | None] = relationship()
    name: Mapped[str] = mapped_column(String(253))  # kept if the machine goes away
    from_version: Mapped[str] = mapped_column(String(63), default="", server_default="")
    status: Mapped[str] = mapped_column(String(20), default="pending")
    job_id: Mapped[uuid.UUID | None] = _fk("jobs.id", ondelete="SET NULL")
    job: Mapped[Job | None] = relationship()
    error: Mapped[str | None] = mapped_column(Text)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ReleaseCheck(Base):
    """The tags of an image in its registry, as a worker last listed them (updates.py): the management EE's, which
    each release has. requested_at: asked for again; claimed_at: given to a worker."""

    __tablename__ = "release_checks"
    image: Mapped[str] = mapped_column(String(500), primary_key=True)
    tags: Mapped[list] = mapped_column(Json, default=list)
    error: Mapped[str | None] = mapped_column(Text)
    checked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    claimed_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class ProjectArchive(Base):
    """A git project's commit as jobs get it (submodules and LFS files in), as a tar.gz in the Library's storage
    (library_store.py, by SHA-256), for the workers that didn't sync it (project_archives.py). No foreign key:
    archives of a deleted project go with the retention."""

    __tablename__ = "project_archives"
    project_id: Mapped[uuid.UUID] = mapped_column(primary_key=True)
    revision: Mapped[str] = mapped_column(String(64), primary_key=True)
    sha256: Mapped[str] = mapped_column(String(64))
    size: Mapped[int] = mapped_column(BigInteger)
    created_at: Mapped[datetime] = _created()


class Zone(Base):
    """A worker zone: workers in a network of their own (a DMZ) that run the jobs of the hosts set to it, and the syncs
    of the inventory sources and Library remote sources set to it. Global, made by system administrators or by the
    first heartbeat of a worker naming it (GLODRIK_WORKER_ZONE). No zone (None) everywhere is the main zone."""

    __tablename__ = "zones"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(63), unique=True)  # schemas.ZONE_RE
    description: Mapped[str] = mapped_column(Text, default="", server_default="")
    created_at: Mapped[datetime] = _created()


class Worker(Base):
    """A worker, as it registers with its heartbeat."""

    __tablename__ = "workers"
    id: Mapped[uuid.UUID] = _id()
    name: Mapped[str] = mapped_column(String(127), unique=True)
    role: Mapped[str] = mapped_column(String(20))  # all, syncs or playbooks
    zone_id: Mapped[uuid.UUID | None] = _fk("zones.id")  # None: the main zone
    source: Mapped[str | None] = mapped_column(String(1024))  # where others copy its clones from
    version: Mapped[str | None] = mapped_column(String(63))
    running: Mapped[int] = mapped_column(default=0)  # jobs, as of the last heartbeat
    # online, down (a copy failed for good) or disabled (by an admin); offline is a missing heartbeat.
    state: Mapped[str] = mapped_column(String(20), default="online")
    down_reason: Mapped[str | None] = mapped_column(Text)
    self_heal: Mapped[bool] = mapped_column(default=False)  # a down worker resyncs on its own
    self_heal_minutes: Mapped[int] = mapped_column(default=5)
    resync_requested_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    # The images it has, as of its last heartbeat: [{"image": "quay.io/x/ee:1", "digest": "sha256:…"}].
    images: Mapped[list] = mapped_column(Json, default=list)
    # Playbook jobs and syncs at a time, as an admin chose it (None: from the machine), and as the worker reports
    # it: {"cpus", "memory_mb", "jobs", "locked": set in its environment}.
    parallel_jobs: Mapped[int | None] = mapped_column()
    capacity: Mapped[dict | None] = mapped_column(Json)
    # Library jobs at a time and versions each imports at once, as an admin chose them (None: from the machine), and
    # as the worker reports them: {"cpus", "memory_mb", "jobs", "threads", "locked": ["jobs", "threads"] set in its
    # environment}.
    library_jobs: Mapped[int | None] = mapped_column()
    library_threads: Mapped[int | None] = mapped_column()
    library: Mapped[dict | None] = mapped_column(Json)
    registered_at: Mapped[datetime] = _created()
    last_seen_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class GatewayCheck(Base):
    """A worker's latest check of a gateway it connects to directly:
    the gateway's sshd answered, or why not. Sent with the heartbeat, every 15 s."""

    __tablename__ = "gateway_checks"
    worker_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True)
    gateway_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("gateways.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    ok: Mapped[bool]
    error: Mapped[str | None] = mapped_column(String(255))  # why not: "connection refused", "timed out", ...
    seconds: Mapped[float | None]  # how long until the sshd answered
    checked_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class WorkerCopy(Base):
    """A copying worker's copy of a git project's clone."""

    __tablename__ = "worker_copies"
    worker_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("workers.id", ondelete="CASCADE"), primary_key=True)
    project_id: Mapped[uuid.UUID] = mapped_column(
        ForeignKey("projects.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    status: Mapped[str] = mapped_column(String(20))  # copying, ok, failed or missing (not on the source)
    source: Mapped[str | None] = mapped_column(String(1024))
    # The start of the last successful copy: it holds every sync from that source finished before.
    as_of: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    error: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), server_default=func.now(), onupdate=func.now()
    )


class JobEvent(Base):
    """One ansible-runner event, as the worker sent it (masked, see step 3e).

    status, task_uuid, action, started, ended and duration are taken from the
    event when it's stored, for filtering and statistics (summaries.derive).
    """

    __tablename__ = "job_events"
    __table_args__ = (UniqueConstraint("job_id", "counter"), Index("ix_job_events_job_id_host", "job_id", "host"))
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = _fk("jobs.id", nullable=False, ondelete="CASCADE")
    counter: Mapped[int] = mapped_column(Integer)
    event: Mapped[str] = mapped_column(String(63))
    host: Mapped[str | None] = mapped_column(String(253))
    task: Mapped[str | None] = mapped_column(Text)
    stdout: Mapped[str] = mapped_column(Text, default="")
    data: Mapped[dict] = mapped_column(Json, default=dict)
    # ok, changed, failed, ignored, unreachable, skipped; None for other events
    status: Mapped[str | None] = mapped_column(String(20))
    task_uuid: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str | None] = mapped_column(String(255))  # resolved module, e.g. ansible.builtin.command
    started: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ended: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration: Mapped[float | None] = mapped_column(Float)  # seconds
    created_at: Mapped[datetime] = _created()


# --- summaries (summaries.py): written once per finished job, kept after its events are deleted ---


class _Counts:
    """Results as in Ansible's PLAY RECAP: ok includes changed."""

    ok: Mapped[int] = mapped_column(Integer, default=0)
    changed: Mapped[int] = mapped_column(Integer, default=0)
    failed: Mapped[int] = mapped_column(Integer, default=0)
    ignored: Mapped[int] = mapped_column(Integer, default=0)
    unreachable: Mapped[int] = mapped_column(Integer, default=0)
    skipped: Mapped[int] = mapped_column(Integer, default=0)


class JobHostSummary(_Counts, Base):
    __tablename__ = "job_host_summaries"
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    host: Mapped[str] = mapped_column(String(253), primary_key=True, index=True)
    rescued: Mapped[int] = mapped_column(Integer, default=0)
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    duration: Mapped[float | None] = mapped_column(Float)  # first task start to last task end, seconds


class JobTaskStat(_Counts, Base):
    """One row per task of a job, over all its hosts. Tasks are matched by file, line and name."""

    __tablename__ = "job_task_stats"
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True, autoincrement=True)
    job_id: Mapped[uuid.UUID] = _fk("jobs.id", nullable=False, ondelete="CASCADE")
    play: Mapped[str | None] = mapped_column(Text)
    task: Mapped[str | None] = mapped_column(Text)
    task_path: Mapped[str | None] = mapped_column(Text)  # relative to the project, e.g. site.yml:12
    action: Mapped[str | None] = mapped_column(String(255))
    hosts: Mapped[int] = mapped_column(Integer, default=0)
    duration_total: Mapped[float] = mapped_column(Float, default=0.0)  # over all hosts
    duration_max: Mapped[float] = mapped_column(Float, default=0.0)  # slowest host
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class JobModuleStat(_Counts, Base):
    __tablename__ = "job_module_stats"
    job_id: Mapped[uuid.UUID] = mapped_column(ForeignKey("jobs.id", ondelete="CASCADE"), primary_key=True)
    action: Mapped[str] = mapped_column(String(255), primary_key=True, index=True)
    count: Mapped[int] = mapped_column(Integer, default=0)  # task results, one per host and task
    duration_total: Mapped[float] = mapped_column(Float, default=0.0)


class AuditEntry(Base):
    """One entry of the audit log (audit.py). Written only by audit.py, in the
    transaction of the change; the database refuses updates and deletes. No foreign keys: entries outlive
    what they name, so names are kept as they were."""

    __tablename__ = "audit_log"
    __table_args__ = (
        Index("ix_audit_log_object", "object_type", "object_id"),
        Index("ix_audit_log_parent", "parent_type", "parent_id"),
    )
    id: Mapped[int] = mapped_column(BigInteger, primary_key=True)  # in chain order
    time: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    # user (actor_id, actor_name the username as it was) or system (actor_name the reason, e.g. "push (github)").
    actor_type: Mapped[str] = mapped_column(String(20))
    actor_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    actor_name: Mapped[str] = mapped_column(String(255))
    source: Mapped[str | None] = mapped_column(String(64))  # the request's peer address
    forwarded_for: Mapped[str | None] = mapped_column(String(255))  # X-Forwarded-For as received
    user_agent: Mapped[str | None] = mapped_column(String(255))
    request_id: Mapped[str | None] = mapped_column(String(64))
    action: Mapped[str] = mapped_column(String(63), index=True)  # e.g. project.updated, session.failed
    object_type: Mapped[str] = mapped_column(String(31))
    object_id: Mapped[str | None] = mapped_column(String(63))
    object_name: Mapped[str] = mapped_column(String(255))
    # What the object belongs to, for an object's history with its parts (a host: its inventory).
    parent_type: Mapped[str | None] = mapped_column(String(31))
    parent_id: Mapped[str | None] = mapped_column(String(63))
    organization_id: Mapped[uuid.UUID | None] = mapped_column(index=True)
    team_id: Mapped[uuid.UUID | None] = mapped_column()
    changes: Mapped[dict] = mapped_column(Json, default=dict)
    prev_hash: Mapped[str] = mapped_column(String(64))
    hash: Mapped[str] = mapped_column(String(64))


class VariablePreview(Base):
    """What a template's playbook gives one host's plays, worked out by Ansible in the template's EE on a worker:
    pending (on a worker's queue), running, done
    (result) or failed (error). Kept a day; the commit it read is recorded."""

    __tablename__ = "variable_previews"
    id: Mapped[uuid.UUID] = _id()
    template_id: Mapped[uuid.UUID] = _fk("templates.id", nullable=False, ondelete="CASCADE")
    host: Mapped[str] = mapped_column(String(253))
    requested_by_id: Mapped[uuid.UUID | None] = _fk("users.id", ondelete="SET NULL")
    status: Mapped[str] = mapped_column(String(16), default="pending")
    worker: Mapped[str | None] = mapped_column(String(253))
    project_revision: Mapped[str | None] = mapped_column(String(64))
    project_branch: Mapped[str | None] = mapped_column(String(255))
    project_submodules: Mapped[list] = mapped_column(Json, default=list)
    project_content_revision: Mapped[str | None] = mapped_column(String(64))
    result: Mapped[dict | None] = mapped_column(Json)
    error: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = _created()
    started_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
