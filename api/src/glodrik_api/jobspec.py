# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Build the job spec v1 (glodrik-worker's contract) for a job.

Only credentials and gateways referenced by the job's inventory, and the
job's default credential, go into the spec. The worker narrows that further
to the hosts in the job's scope before anything reaches the broker, and
nothing SSH-related reaches the EE. Credentials are named by their ids: two
owners may each have a credential of the same name. Every credential that
goes in is added to `used`, which the spec's route records as the job's
(models.job_credentials).
"""

from __future__ import annotations

import re
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.orm.attributes import set_committed_value

from . import crypto, environments, gateway_checks, host_requests, inventories, source_types, webhooks
from . import models as m
from . import schemas as s
from .schemas import plain_names

SPEC_VERSION = 1


class SpecError(ValueError):
    pass


def _secrets(secret_key: bytes, c: m.Credential) -> dict:
    """The credential's secrets; one that doesn't decrypt fails the job with its name, not with a 500."""
    try:
        return crypto.decrypt(secret_key, c.id, c.secret)
    except crypto.DecryptError as e:
        raise SpecError(f"credential {c.name}: its secrets {e}: save them again") from None


PORT_OVERRIDES = frozenset({"ansible_psrp_port", "ansible_winrm_port"})


def _ports(variables: dict[str, Any]) -> set[int]:
    found = (str(s.bare(variables[k])) for k in (*s.PORT_VARS, *PORT_OVERRIDES) if k in variables)
    return {int(p) for p in found if p.isdecimal()}


class Gateways:
    """The gateways a playbook job uses, gateway groups replaced by the member picked for the job
    (gateway_checks.pick). Picks are kept in
    job.gateway_picks: a spec fetched again, and the job's certificate, use the same. With pick=False, a group
    without a pick yet is left out (the certificate: only what the spec gave the job)."""

    def __init__(self, session, job: m.Job, pick: bool = True):
        self.session, self.job, self.pick = session, job, pick
        self.picks: dict[str, str] = dict(job.gateway_picks or {})
        self.worker: m.Worker | None = None
        if pick and (name := job.assigned_worker or job.worker):
            self.worker = session.scalars(select(m.Worker).where(m.Worker.name == name)).first()

    def concrete(self, g: m.Gateway | None) -> m.Gateway | None:
        if g is None or g.kind != "group":
            return g
        key = str(g.id)
        chosen = next((x for x in g.members if str(x.id) == self.picks.get(key)), None)
        if chosen is None and self.pick:
            try:
                chosen = gateway_checks.pick(self.session, g, self.worker, self.job.id, datetime.now(UTC))
            except ValueError as e:
                raise SpecError(str(e)) from None
            self.picks[key] = str(chosen.id)
        return chosen

    def chain(self, g: m.Gateway | None) -> list[m.Gateway]:
        """The gateway (a group's pick) and each it's reached through, innermost first."""
        out: list[m.Gateway] = []
        g = self.concrete(g)
        while g is not None and g not in out:
            out.append(g)
            g = self.concrete(g.via)
        return out

    def via(self, g: m.Gateway) -> str | None:
        """The id of the gateway g is reached through (a group's pick)."""
        outer = self.concrete(g.via)
        return str(outer.id) if outer is not None else None

    def save(self) -> None:
        if self.picks != (self.job.gateway_picks or {}):
            self.job.gateway_picks = self.picks


def allowed_destinations(session, job: m.Job) -> set[str]:
    """Every address:port a certificate for this job may open.

    That's each host in the job's inventory, at its address in effect (a source's,
    as the job's spec has it) and its port, else every port its variables, the
    groups', the credentials or its connection's default may give it (the worker
    works out which: connection.py), and each gateway that is itself
    reached through another gateway (an outer gateway forwards to the inner
    one), and with gateways the credentials' domain controllers (Kerberos).
    The gateway the broker connects to directly is never a destination.
    The worker asks only for its scope, a subset of this.
    """
    planned = plan(session, job)
    inventory_id = planned.inventory_id
    hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inventory_id, inventories.active_hosts())).all()
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inventory_id)).all()
    in_effect = inventories.effective_hosts(session, list(hosts))
    shared = [inventories.inventory_vars(session, inventory_id)] if inventory_id else []
    shared += [g.vars for g in inventories.effective_groups(session, list(groups)).values()]
    conns = inventories.connections_in_effect(session, inventory_id, list(hosts), list(groups))
    creds = [
        *_load(session, m.Credential, conns.credential_ids()).values(),
        job_default_credential(session, planned)[0],
    ]
    ports = {22, 5985, 5986, *(p for v in shared for p in _ports(v))}
    ports |= {p for c in creds if c is not None and (p := (c.connection or {}).get("port"))}
    reported = requested_address(job)
    allowed = {
        f"{reported.get(h.name, in_effect[h.id].address)}:{port}"
        for h in hosts
        for e in (in_effect[h.id],)
        for port in ({e.port} if e.port and not e.vars.keys() & PORT_OVERRIDES else ports | {e.port or 22})
        | _ports(e.vars)
    }
    resolver = Gateways(session, job, pick=False)
    chains = [resolver.chain(gw) for gw in _load(session, m.Gateway, conns.gateway_ids()).values()]
    if chains:
        controllers = {dc for c in creds if c is not None for dc in (c.connection or {}).get("domain_controllers", ())}
        allowed |= {f"{dc}:88" for dc in controllers}
    for chain in chains:
        allowed |= {f"{gw.address}:{gw.port}" for gw in chain[:-1]}
    return allowed


def requested_address(job: m.Job) -> dict[str, str]:
    """{host: address} for a host request's job (and its relaunches) that connects to the address the host reported:
    for that job only, the inventory keeps its own."""
    r = job.host_request or {}
    return {r["host"]: r["address"]} if job.kind == "playbook" and r.get("address") else {}


def host_request_tokens(session, t: m.Template | None, hosts: list[m.Host], secret_key: bytes) -> dict[str, str]:
    """{host: token} for a template that takes host requests with tokens: each host's own, made for those without
    one. The job hands it to the host (glodrik_host_request_token), which sends it with its requests."""
    if t is None or not t.host_requests_enabled or t.host_request_auth != "token":
        return {}
    out = {}
    for h in hosts:
        token = None
        if h.request_token is not None:
            try:
                token = host_requests.decrypt_token(secret_key, h.id, h.request_token)
            except crypto.DecryptError:
                token = None  # saved with another key: a new one, which the job hands to the host
        if token is None:
            token = host_requests.new_token()
            h.request_token = host_requests.encrypt_token(secret_key, h.id, token)
        out[h.name] = token
    session.flush()
    return out


def _note(used: set[uuid.UUID], *creds: m.Credential | None) -> None:
    used.update(c.id for c in creds if c is not None)


def build_sync(session, job: m.Job, secret_key: bytes, used: set[uuid.UUID], public_url: str | None = None) -> dict:
    """A project sync: the git URL, the job's branch (the project's when the sync was created, or a
    template's), the source control credential, the submodule and LFS options, the proxy with its
    credential, the extra CAs or skipping the certificate check. Nothing else."""
    project = session.get(m.Project, job.project_id) if job.project_id else None
    if project is None or project.kind != "git":
        raise SpecError("the project no longer exists or isn't a git project")

    def decrypted(c: m.Credential | None) -> dict | None:
        if c is None:
            return None
        _note(used, c)
        return {"kind": c.kind, "username": c.username or None, **_secrets(secret_key, c)}

    proxy = None
    if (pc := project.proxy_credential) is not None:
        login = decrypted(pc) or {}
        proxy = {"url": pc.url, "username": pc.username or None, "password": login.get("password")}
    ca = project.ca_credential.certificates if project.ca_credential is not None else None
    _note(used, project.ca_credential)
    galaxy = galaxy_servers(session, job, secret_key, used, public_url)
    return {
        "version": SPEC_VERSION,
        "kind": "project_sync",
        "job_id": str(job.id),
        "timeout": job.timeout_seconds,
        "project": {
            "id": str(project.id),
            "url": project.url,
            "branch": job.project_branch,
            "credential": decrypted(project.credential),
            "track_submodules": project.track_submodules,
            "lfs": project.lfs,
            "proxy": proxy,
            "ca_certificates": ca,
            "skip_tls_verify": project.skip_tls_verify,
            "proxy_direct": project.proxy_direct and project.proxy_credential is None,
            "install_requirements": project.install_requirements,
            "galaxy": galaxy,
        },
    }


def galaxy_servers(
    session, job: m.Job, secret_key: bytes, used: set[uuid.UUID], public_url: str | None = None
) -> list[dict]:
    """The organization's Galaxy and Automation Hub servers, in order, for ansible-galaxy: a project sync's and a
    test run's requirements files. The organization's own Library ("library") with a token of the job's
    (library_token), while Glodrik knows its public address. ansible-galaxy skips a server it can't reach or that
    lacks a collection."""
    from .galaxy import library_token, library_url

    out = []
    org = session.get(m.Organization, job.organization_id)
    for cid in org.galaxy_credential_ids if org else []:
        if cid == "library":
            if public_url:
                out.append(
                    {"url": library_url(public_url, org), "auth_url": None, "token": library_token(secret_key, job.id)}
                )
            continue
        c = session.get(m.Credential, uuid.UUID(str(cid)))
        if c is not None and c.kind == "galaxy":
            _note(used, c)
            out.append({"url": c.url, "auth_url": c.auth_url, "token": _secrets(secret_key, c).get("password")})
    return out


def build_library_import(session, job: m.Job) -> dict:
    """The Library's import of a collection or role version: which
    tarball (the worker fetches it from GET /api/internal/jobs/{id}/library-artifact) and what it claims to be."""
    v = session.scalars(
        select(m.LibraryCollectionVersion).where(m.LibraryCollectionVersion.import_job_id == job.id)
    ).first()
    c = session.get(m.LibraryCollection, v.collection_id) if v is not None else None
    ns = session.get(m.LibraryNamespace, c.namespace_id) if c is not None else None
    if v is None or c is None or ns is None:
        raise SpecError("the collection version was deleted")
    return {
        "version": SPEC_VERSION,
        "kind": "library_import",
        "job_id": str(job.id),
        "timeout": job.timeout_seconds,
        "collection": {
            "kind": c.kind,
            "namespace": ns.name,
            "name": c.name,
            "version": v.version,
            "sha256": v.sha256,
        },
    }


def _branch_of(project) -> str | None:
    """A project's branch, if it names one that looks like a branch."""
    from .schemas import GIT_BRANCH_RE

    b = project.branch
    return b if b and GIT_BRANCH_RE.match(b) and not re.fullmatch(r"[0-9a-f]{7,40}", b) else None


def build_library_sync(session, job: m.Job, secret_key: bytes, used: set[uuid.UUID]) -> dict:
    """A remote source's sync: the server with its token, or
    the git repository with its source control credential (a project's, if the source names one), the proxy and
    CAs as for a project sync, what to sync with the filters, and what the Library has already."""
    from .library_jobs import avatars, have, synced

    src = session.get(m.LibraryRemoteSource, job.library_remote_source_id) if job.library_remote_source_id else None
    if src is None:
        raise SpecError("the remote source no longer exists")
    # A git source with a project connects as the project's syncs do.
    conn: m.LibraryRemoteSource | m.Project = src
    if src.kind == "git" and src.project_id is not None:
        project = session.get(m.Project, src.project_id)
        if project is None or project.kind != "git":
            raise SpecError("the remote source's project no longer exists or isn't a git project")
        conn = project
    token = auth_url = git = None
    if (c := conn.credential) is not None:
        _note(used, c)
        secret = _secrets(secret_key, c)
        if src.kind == "git":
            git = {"kind": c.kind, "username": c.username or None, **secret}
        else:
            token, auth_url = secret.get("password"), c.auth_url
    proxy = None
    if (pc := conn.proxy_credential) is not None:
        _note(used, pc)
        proxy = {"url": pc.url, "username": pc.username or None, "password": _secrets(secret_key, pc).get("password")}
    _note(used, conn.ca_credential)
    return {
        "version": SPEC_VERSION,
        "kind": "library_sync",
        "job_id": str(job.id),
        "timeout": job.timeout_seconds,
        "source": {
            "kind": src.kind,
            "url": src.server_url,
            "token": token,
            "auth_url": auth_url,
            "git_credential": git,
            "proxy": proxy,
            "ca_certificates": conn.ca_credential.certificates if conn.ca_credential is not None else None,
            "skip_tls_verify": conn.skip_tls_verify,
            "proxy_direct": conn.proxy_direct and conn.proxy_credential is None,
            "collections": src.collections,
            "roles": src.roles,
            "git_mode": src.git_mode,
            "git_tag": src.git_tag,
            # A project's branch when the source names none (a project's may be a tag or commit: then the
            # repository's default branch).
            "git_branch": (src.git_branch or (_branch_of(conn) if conn is not src else None))
            if src.git_mode == "branch"
            else None,
            "version_regex": src.version_regex,
            "latest_count": src.latest_count,
            "ansible_version": src.ansible_version,
            "prereleases": src.prereleases,
            "dependencies": src.dependencies,
        },
        "have": have(session, src),
        "have_roles": have(session, src, "role"),
        "synced": synced(session, src),
        "synced_roles": synced(session, src, "role"),
        "avatars": avatars(session, src),
        "git_seen": src.git_seen if src.kind == "git" else {},
    }


def _commit(session, job: m.Job) -> dict:
    """The commit a job runs, recorded when it was created, and where a worker without it copies the clone
    from: the latest sync that fetched it."""
    recorded = session.get(m.Project, job.project_id) if job.project_id else None
    source = session.scalars(
        select(m.Job.project_source)
        .where(
            m.Job.kind == "project_sync",
            m.Job.project_id == job.project_id,
            m.Job.project_revision == job.project_revision,
            m.Job.status == "successful",
            m.Job.project_source.is_not(None),
        )
        .order_by(m.Job.finished_at.desc())
        .limit(1)
    ).first()
    return {
        "project_id": str(job.project_id),
        "project_revision": job.project_revision,
        "project_submodules": job.project_submodules,
        "project_lfs": bool(recorded is not None and recorded.lfs),
        "project_source": source,
        "project_content_revision": job.project_content_revision,
    }


def credential_environment(creds: list[m.Credential], secret_key: bytes, what: str) -> dict[str, Any]:
    """The variables and files (variable -> content) environment credentials and those of an application set: an
    inventory source's in its sync, a template's application credentials in its jobs. environment_public: the
    variables that aren't masked."""
    environment: dict[str, str] = {}
    files: dict[str, str] = {}
    public: list[str] = []
    for c in creds:
        secrets = _secrets(secret_key, c)
        if c.kind in source_types.TYPES:
            found = source_types.variables(c.kind, c.url or "", c.username, secrets.get("password", ""))
            entries = [(name, value, False) for name, (value, _) in found.items()]
            public += [name for name, (_, secret) in found.items() if not secret]
        elif c.kind == "environment":
            values = secrets.get("environment") or {}
            entries = [(e["name"], values.get(e["name"], ""), e["file"]) for e in c.environment or ()]
        else:
            raise SpecError(f"credential {c.name} can't be used by {what}")
        for name, value, is_file in entries:
            if name in environment or name in files:
                raise SpecError(f"two of {what}'s credentials set {name}")
            (files if is_file else environment)[name] = value
    return {"environment": environment, "files": files, "environment_public": public}


def build_inventory_sync(session, job: m.Job, secret_key: bytes, used: set[uuid.UUID]) -> dict:
    """An inventory source's sync: the project's commit recorded on the job, the source's path, EE and
    credentials, its proxy and extra CAs. No hosts' credentials."""
    source = session.get(m.InventorySource, job.inventory_source_id) if job.inventory_source_id else None
    if source is None:
        raise SpecError("the inventory source no longer exists")
    project = session.get(m.Project, source.project_id) if source.project_id else None
    commit: dict[str, Any]
    if source.kind != source_types.PROJECT:
        file = source_types.plugin_file(source.kind, source.options)
        commit = {"source_file": file, "path": file["name"]}
    elif job.project_revision is not None:
        commit = _commit(session, job)
    elif project is not None and project.kind == "local":
        commit = {"project_dir": project.path}
    else:
        raise SpecError("the job has no commit of its git project")
    variables = credential_environment(source.credentials, secret_key, "the inventory source")
    # The inventory's owner's defaults: its team's (none for one the organization owns), its organization's.
    inv = source.inventory
    vaults = (
        effective_vaults(
            source.vault_credentials,
            session.get(m.Team, inv.team_id) if inv.team_id else None,
            session.get(m.Organization, inv.organization_id),
        )
        if project is not None
        else []
    )
    _note(used, *source.credentials, *vaults, source.proxy_credential, source.ca_credential)
    proxy = None
    if (pc := source.proxy_credential) is not None:
        login = _secrets(secret_key, pc)
        proxy = {"url": pc.url, "username": pc.username or None, "password": login.get("password")}
    return {
        "version": SPEC_VERSION,
        "kind": "inventory_sync",
        "job_id": str(job.id),
        "timeout": job.timeout_seconds,
        **_environment(session, job, secret_key, used, required=False),
        "path": "." if source.path == "/" else source.path,  # "/": the whole project
        # The source's, recorded on the job: ansible-inventory --limit and -v.
        "limit": job.limit or None,
        "verbosity": job.verbosity,
        **commit,
        **variables,
        "proxy": proxy,
        "ca_certificates": source.ca_credential.certificates if source.ca_credential is not None else None,
        "vaults": vault_spec(vaults, secret_key),
    }


def _environment(session, job: m.Job, secret_key: bytes, used: set[uuid.UUID], required: bool = True) -> dict:
    """The execution environment the job was launched with: its image, pull policy and registry login. An inventory
    sync without one runs in the management EE."""
    if job.execution_environment_id is None:
        if required or job.ee_image:
            raise SpecError("the job's execution environment no longer exists")
        return {"ee_image": None}
    ee = session.get(m.ExecutionEnvironment, job.execution_environment_id)
    _note(used, ee.registry_credential)
    if ee.image != job.ee_image:  # changed since the launch: the launch's image, as recorded
        return {**environments.spec(secret_key, ee), "ee_image": job.ee_image, "ee_digest": None}
    return environments.spec(secret_key, ee)


@dataclass
class Plan:
    """What a playbook job runs: its template's settings, or a test run's (testruns.py), which has none."""

    inventory_id: uuid.UUID
    inventory: m.Inventory
    team: m.Team
    credential: m.Credential | None
    vault_credentials: list[m.Credential]
    application_credentials: list[m.Credential]
    delegate_hosts: list
    ee_image: str | None
    playbook: str


def plan(session, job: m.Job) -> Plan:
    if job.trigger == "cli" and job.template_id is None:
        rs = job.run_settings or {}
        inv = session.get(m.Inventory, job.inventory_id) if job.inventory_id else None
        team = session.get(m.Team, job.team_id) if job.team_id else None
        if inv is None or team is None:
            raise SpecError("the test run's inventory or team no longer exists")
        if job.ee_image is None or job.playbook is None:
            raise SpecError("the test run names no execution environment or playbook")
        cred = session.get(m.Credential, uuid.UUID(rs["credential_id"])) if rs.get("credential_id") else None
        vaults = [session.get(m.Credential, uuid.UUID(cid)) for cid in rs.get("vault_credential_ids") or []]
        if None in vaults:
            raise SpecError("a vault credential of the test run no longer exists")
        return Plan(
            inv.id, inv, team, cred, vaults, [], list(rs.get("delegate_hosts") or []), job.ee_image, job.playbook
        )
    t = job.template
    if t is None:
        raise SpecError("the job's template no longer exists")
    # The template's settings, or what the launch's prompts chose instead (the job's inventory, run_settings).
    rs = job.run_settings or {}
    inv = t.inventory
    if job.inventory_id != t.inventory_id or inv is None:
        if job.inventory_id is None or (inv := session.get(m.Inventory, job.inventory_id)) is None:
            raise SpecError("the inventory the job was launched with no longer exists")
    cred = t.credential
    if "credential_id" in rs and (cred := session.get(m.Credential, uuid.UUID(rs["credential_id"]))) is None:
        raise SpecError("the machine credential the job was launched with no longer exists")
    vaults = list(t.vault_credentials)
    if "vault_credential_ids" in rs:
        vaults = [session.get(m.Credential, uuid.UUID(cid)) for cid in rs["vault_credential_ids"]]
    apps = list(t.application_credentials)
    if "application_credential_ids" in rs:
        apps = [session.get(m.Credential, uuid.UUID(cid)) for cid in rs["application_credential_ids"]]
    if None in vaults or None in apps:
        raise SpecError("a credential the job was launched with no longer exists")
    return Plan(inv.id, inv, t.team, cred, vaults, apps, list(t.delegate_hosts), job.ee_image or t.ee_image, t.playbook)


def _load(session, model, ids: set[uuid.UUID]) -> dict[uuid.UUID, Any]:
    return {o.id: o for o in session.scalars(select(model).where(model.id.in_(ids)))} if ids else {}


def job_default_credential(session, t: m.Template | Plan) -> tuple[m.Credential | None, str | None]:
    """The credential for hosts that get none from themselves, their groups or their sources: glodrik_credential in a
    source's "all" variables ("inventory"), else the template's, team's or organization's default."""
    inv = inventories.inventory_connection(session, t.inventory_id) if t.inventory_id else None
    if inv is not None and inv.credential_id is not None and (c := session.get(m.Credential, inv.credential_id)):
        return c, "inventory"
    return default_credential(t)


def default_credential(t: m.Template | Plan) -> tuple[m.Credential | None, str | None]:
    """The credential for a template's hosts that get none from their host or groups, and where it comes
    from: "template", "team" or "organization"."""
    team = t.team
    for cred, where in (
        (t.credential, "template"),
        (team.default_credential, "team"),
        (team.organization.default_credential, "organization"),
    ):
        if cred is not None:
            return cred, where
    return None, None


def effective_vaults(own: list[m.Credential], team: m.Team | None, organization: m.Organization) -> list[m.Credential]:
    """The vault credentials a job gets: its own (a template's, a test run's, a source's),
    then its team's defaults, then its organization's; for each vault ID the first."""
    out: dict[str, m.Credential] = {}
    for creds in (
        own,
        team.default_vault_credentials if team is not None else [],
        organization.default_vault_credentials,
    ):
        for c in creds:
            out.setdefault(c.username or "default", c)
    return list(out.values())


def vault_spec(vaults: list[m.Credential], secret_key: bytes) -> list[dict]:
    """Ansible Vault passwords, one --vault-id each."""
    return [{"id": c.username or "default", "password": _secrets(secret_key, c).get("password", "")} for c in vaults]


def host_request_vars(t: m.Template | None, url: str | None) -> dict:
    """glodrik_host_request_url, where a template that takes host requests is called, for the jobs that set hosts up."""
    if t is None or not t.host_requests_enabled or not url:
        return {}
    return {"glodrik_host_request_url": f"{url.rstrip('/')}/api/host-requests/templates/{t.id}"}


def job_vars(job: m.Job) -> dict:
    """The job's extra variables. A webhook job's (and its relaunches') also have the request's body
    (glodrik_webhook_payload), the event, the commit and the branch; these and the values its body gave (Job.webhook
    vars) have every string marked as no template, so Ansible never runs a "{{ … }}" a caller sent."""
    if job.kind == "playbook" and job.host_request:
        given = set(job.host_request.get("vars") or [])
        return {k: webhooks.unsafe(v) if k in given else v for k, v in job.extra_vars.items()}
    if job.kind != "playbook" or not job.webhook:
        return job.extra_vars
    w = job.webhook
    given = set(w.get("vars") or [])
    return {
        **{k: webhooks.unsafe(v) if k in given else v for k, v in job.extra_vars.items()},
        **{
            k: webhooks.unsafe(v)
            for k, v in {
                "glodrik_webhook_payload": w.get("payload"),
                "glodrik_webhook_event": w.get("event"),
                "glodrik_webhook_commit": w.get("commit"),
                "glodrik_webhook_branch": w.get("branch"),
            }.items()
        },
    }


def asking_credentials(session, inventory_id: uuid.UUID, default: m.Credential | None) -> list[m.Credential]:
    """The machine credentials a job on the inventory may use that ask secrets at launch, by name: its enabled hosts',
    its groups', and default, for hosts with none of their own. The whole inventory: hosts outside the limit may be
    delegated to or added at run time."""
    hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inventory_id, inventories.active_hosts())).all()
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inventory_id)).all()
    conns = inventories.connections_in_effect(session, inventory_id, list(hosts), list(groups))
    if conns.inventory.credential_id is not None:
        default = session.get(m.Credential, conns.inventory.credential_id)
    ids = conns.credential_ids() | ({default.id} if default is not None else set())
    found = session.scalars(select(m.Credential).where(m.Credential.id.in_(ids))).all() if ids else []
    return sorted((c for c in found if c.ask_at_launch), key=lambda c: (c.name.casefold(), str(c.id)))


def unknown_delegates(
    session, t: m.Template | Plan, inventory_id: uuid.UUID | None = None, active: bool = False
) -> list[str]:
    """The template's delegate entries that are plain names (not patterns) but name no host or group of
    its inventory (or of inventory_id, one chosen at launch); with active, a disabled host counts as none.
    Patterns are resolved by Ansible in the job's EE."""
    plain = plain_names(t.delegate_hosts)
    if not plain:
        return []
    inventory_id = inventory_id or t.inventory_id
    hosts = select(m.Host.name).where(m.Host.inventory_id == inventory_id)
    names = set(session.scalars(hosts.where(inventories.active_hosts()) if active else hosts))
    names |= set(session.scalars(select(m.Group.name).where(m.Group.inventory_id == inventory_id)))
    return sorted(plain - names - {"all", "ungrouped", "localhost"})


def build(
    session,
    job: m.Job,
    secret_key: bytes,
    used: set[uuid.UUID] | None = None,
    public_url: str | None = None,
    host_request_url: str | None = None,
    with_host_requests: bool = False,
) -> dict:
    """The job's spec; the credentials it holds are added to used. public_url: Glodrik's address, where jobs
    reach the organization's Library. with_host_requests: hand each host its token for host requests if the template
    takes them (not for a variable preview, which users see), with host_request_url, where hosts send them."""
    used = set() if used is None else used
    if job.kind == "project_sync":
        return build_sync(session, job, secret_key, used, public_url)
    if job.kind == "library_import":
        return build_library_import(session, job)
    if job.kind == "library_sync":
        return build_library_sync(session, job, secret_key, used)
    if job.kind == "inventory_sync":
        return build_inventory_sync(session, job, secret_key, used)
    t = plan(session, job)
    inv = t.inventory
    hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv.id, inventories.active_hosts())).all()
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inv.id)).all()
    active = {h.id for h in hosts}

    if missing := unknown_delegates(session, t, active=True):
        raise SpecError(f"delegate_hosts: no enabled host or group of the inventory: {missing}")

    creds: dict[str, m.Credential] = {}
    gateways: dict[str, m.Gateway] = {}

    def use_cred(c: m.Credential | None) -> str | None:
        if c is None:
            return None
        creds[str(c.id)] = c
        return str(c.id)

    resolver = Gateways(session, job)

    def use_gateway(g: m.Gateway | None) -> str | None:
        chain = resolver.chain(g)
        # By id, like credentials: names are free text and only unique per owner.
        gateways.update((str(x.id), x) for x in chain)
        return str(chain[0].id) if chain else None

    # Variables, address, port and priority as in effect, from every layer; credentials and gateways too, with the
    # sources' (glodrik_credential, glodrik_gateway and their defaults).
    hosts_in_effect = inventories.effective_hosts(session, list(hosts))
    groups_in_effect = inventories.effective_groups(session, list(groups))
    conns = inventories.connections_in_effect(session, inv.id, list(hosts), list(groups))
    cred_of = _load(session, m.Credential, conns.credential_ids())
    gw_of = _load(session, m.Gateway, conns.gateway_ids())
    source_names = {src.id: src.name for src in inventories.ordered_sources(session, inv.id)}

    def came_from(c: inventories.Connection, kind: str, host_id: uuid.UUID | None = None) -> dict:
        """Where a sourced credential or gateway comes from, for the variable preview: "source <name>", "default of
        source <name>"; nothing when set by hand."""
        src = getattr(c, f"{kind}_source")
        if src is None:
            return {}
        what = "default of source" if host_id is not None and kind in conns.defaulted.get(host_id, ()) else "source"
        return {f"{kind}_from": f"{what} {source_names.get(src, '')}".strip()}

    def cred(c: inventories.Connection) -> m.Credential | None:
        return cred_of.get(c.credential_id) if c.credential_id else None

    def gw(c: inventories.Connection) -> m.Gateway | None:
        return gw_of.get(c.gateway_id) if c.gateway_id else None

    reported = requested_address(job)
    tokens = host_request_tokens(session, job.template, list(hosts), secret_key) if with_host_requests else {}
    spec_hosts = {
        h.name: {
            "address": reported.get(h.name, hosts_in_effect[h.id].address),
            "port": hosts_in_effect[h.id].port,
            "vars": hosts_in_effect[h.id].vars
            | ({"glodrik_host_request_token": tokens[h.name]} if h.name in tokens else {}),
            "credential": use_cred(cred(conns.hosts[h.id])),
            "gateway": use_gateway(gw(conns.hosts[h.id])),
            **came_from(conns.hosts[h.id], "credential", h.id),
            **came_from(conns.hosts[h.id], "gateway", h.id),
        }
        for h in hosts
    }
    spec_groups = {
        g.name: {
            "hosts": sorted(h.name for h in g.hosts if h.id in active),
            "children": sorted(c.name for c in g.children),
            "vars": groups_in_effect[g.id].vars,
            "priority": groups_in_effect[g.id].priority,
            "credential": use_cred(cred(conns.groups[g.id])),
            "gateway": use_gateway(gw(conns.groups[g.id])),
            **came_from(conns.groups[g.id], "credential"),
            **came_from(conns.groups[g.id], "gateway"),
        }
        for g in groups
    }

    inventory_gateway = use_gateway(gw(conns.inventory))
    resolver.save()

    # The commit recorded at launch, from the project the job was launched with; a test run's uploaded copy.
    if job.trigger == "cli" and job.template_id is None:
        external = job.external or {}
        up = external.get("upload") or {}
        project: dict[str, Any] = {"upload": {"sha256": up.get("sha256"), "size": up.get("size")}}
        project |= {k: external[k] for k in ("roles_path", "collections_path") if external.get(k)}
        # Its requirements files, installed before it runs (a template's job has them in the content commit).
        if external.get("install_requirements"):
            project |= {
                "install_requirements": True,
                "galaxy": galaxy_servers(session, job, secret_key, used, public_url),
            }
    elif job.project_revision is not None:
        project = _commit(session, job)
    elif job.template is not None and job.template.project.kind == "local":
        project = {"project_dir": job.template.project.path}
    elif job.template is not None and job.template.project.kind == "built_in":
        project = {"built_in": job.template.built_in}  # its playbook comes with the worker
    else:
        raise SpecError("the job has no commit of its git project")

    # For hosts that get no credential from their host or groups: the template's, the team's default or the
    # organization's default.
    default, default_from = job_default_credential(session, t)
    default_name = use_cred(default)

    try:
        asked = crypto.decrypt_vars(secret_key, job.id, job.asked_secrets, "asked") if job.asked_secrets else {}
    except crypto.DecryptError as e:
        raise SpecError(f"the secrets entered at launch {e}: launch it again") from None
    spec_creds = {}
    for name, c in creds.items():
        # Secrets asked at launch: what the launch entered; one that wasn't asked then stays missing.
        secrets = _secrets(secret_key, c) | asked.get(name, {})
        spec_creds[name] = {"kind": c.kind, "label": c.name, "username": c.username, **secrets}
        if c.kind == "ssh":
            connection = dict(c.connection or {})
            if "type" in connection:
                connection["connection"] = connection.pop("type")
            spec_creds[name] |= {
                "platform": c.platform or "unix",
                "connection": connection,
                "certificates": c.certificates,
            }

    variables = credential_environment(t.application_credentials, secret_key, "the template")
    vaults = effective_vaults(t.vault_credentials, t.team, t.team.organization)
    _note(used, *creds.values(), *vaults, *t.application_credentials)

    try:
        secret_vars = crypto.decrypt_vars(secret_key, job.id, job.secret_vars) if job.secret_vars else {}
    except crypto.DecryptError as e:
        raise SpecError(f"the job's secret survey answers {e}: launch it again") from None

    return {
        "version": SPEC_VERSION,
        "job_id": str(job.id),
        **_environment(session, job, secret_key, used),
        "timeout": job.timeout_seconds,
        **project,
        "playbook": t.playbook,
        # "all" is no --limit: with one, Ansible leaves out the implicit localhost that plays may target.
        "limit": None if job.limit == "all" else job.limit,
        # ansible-playbook's options the job runs with (empty, false or 0: Ansible's default).
        "options": {option: getattr(job, option) for option in m.RUN_OPTIONS},
        "delegate_hosts": list(t.delegate_hosts),
        "extra_vars": job_vars(job) | host_request_vars(job.template, host_request_url if with_host_requests else None),
        # Secret survey answers: extra variables too, masked in the output.
        "secret_vars": secret_vars,
        # Other values the output never shows: the hosts' tokens for host requests.
        "masked": sorted(tokens.values()),
        "credentials": spec_creds,
        # Ansible Vault passwords, one --vault-id each.
        "vaults": vault_spec(vaults, secret_key),
        # Application credentials: variables, and files whose path a variable names, in the playbook's environment.
        **variables,
        "default_credential": default_name,
        "scope": "strict" if job.strict_scope else "inventory",
        "default_credential_from": default_from,
        "gateways": {
            name: {"address": g.address, "port": g.port, "gateway": resolver.via(g), "label": g.name}
            for name, g in gateways.items()
        },
        "inventory": {
            "hosts": spec_hosts,
            "groups": spec_groups,
            "vars": inventories.inventory_vars(session, inv.id),
            # For hosts that get no gateway from their host or groups.
            "gateway": inventory_gateway,
            **came_from(conns.inventory, "gateway"),
        },
    }


def build_preview(session, preview: m.VariablePreview, secret_key: bytes) -> dict:
    """A variable preview's spec: what a launch of its template would run now, at the commit recorded when it was
    asked for, with the template's extra variables and
    no survey answers. Built as a playbook job's (build), from a job that isn't stored."""
    t = session.get(m.Template, preview.template_id)
    if t is None:
        raise SpecError("the template no longer exists")
    job = m.Job(
        id=preview.id,
        kind="playbook",
        trigger="manual",
        template_id=t.id,
        template_name=t.name,
        inventory_id=t.inventory_id,
        project_id=t.project_id,
        project_revision=preview.project_revision,
        project_branch=preview.project_branch,
        project_submodules=list(preview.project_submodules or []),
        project_content_revision=preview.project_content_revision,
        timeout_seconds=t.timeout_seconds,
        **{option: getattr(t, option) for option in m.RUN_OPTIONS},
        limit=t.limit,
        extra_vars=dict(t.extra_vars),
        playbook=t.playbook,
        ee_image=t.ee_image,
        execution_environment_id=t.effective_execution_environment_id,
        strict_scope=t.strict_scope,
        worker=preview.worker,
    )
    set_committed_value(job, "template", t)
    try:
        return build(session, job, secret_key)
    finally:
        if job in session:
            session.expunge(job)
