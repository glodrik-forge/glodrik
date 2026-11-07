"""Build the job spec v1 (sindri-worker's contract) for a job.

Only credentials and gateways referenced by the job's inventory go into the
spec. The worker narrows that further to the hosts in the job's scope before
anything reaches the broker, and nothing SSH-related reaches the EE.
"""

from __future__ import annotations

from sqlalchemy import select

from . import crypto
from . import models as m

SPEC_VERSION = 1


class SpecError(ValueError):
    pass


def allowed_destinations(session, job: m.Job) -> set[str]:
    """Every address:port a certificate for this job may open.

    That's each host in the job's inventory, and each gateway that is itself
    reached through another gateway (an outer gateway forwards to the inner
    one). The gateway the broker connects to directly is never a destination.
    The worker asks only for its scope, a subset of this.
    """
    t = job.template
    if t is None:
        raise SpecError("the job's template no longer exists")
    hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == t.inventory_id)).all()
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == t.inventory_id)).all()
    allowed = {f"{h.address}:{h.port}" for h in hosts}
    for gw in [h.gateway for h in hosts] + [g.gateway for g in groups]:
        while gw is not None and gw.via is not None:
            allowed.add(f"{gw.address}:{gw.port}")
            gw = gw.via
    return allowed


def build_sync(session, job: m.Job, secret_key: bytes) -> dict:
    """A project sync: the git URL, branch and source control credential. Nothing else."""
    project = session.get(m.Project, job.project_id) if job.project_id else None
    if project is None or project.kind != "git":
        raise SpecError("the project no longer exists or isn't a git project")
    cred = None
    if project.credential is not None:
        c = project.credential
        cred = {"kind": c.kind, "username": c.username or None, **crypto.decrypt(secret_key, c.id, c.secret)}
    return {
        "version": SPEC_VERSION,
        "kind": "project_sync",
        "job_id": str(job.id),
        "project": {"id": str(project.id), "url": project.url, "branch": project.branch, "credential": cred},
    }


def build(session, job: m.Job, secret_key: bytes) -> dict:
    if job.kind == "project_sync":
        return build_sync(session, job, secret_key)
    t = job.template
    if t is None:
        raise SpecError("the job's template no longer exists")
    inv = t.inventory
    hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv.id)).all()
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inv.id)).all()

    host_names = {h.name for h in hosts}
    missing = set(t.delegate_hosts) - host_names
    if missing:
        raise SpecError(f"delegate_hosts not in the inventory: {sorted(missing)}")

    creds: dict[str, m.Credential] = {}
    gateways: dict[str, m.Gateway] = {}

    def use_cred(c: m.Credential | None) -> str | None:
        if c is None:
            return None
        creds[c.name] = c
        return c.name

    def use_gateway(g: m.Gateway | None) -> str | None:
        if g is None:
            return None
        name = g.name
        while g is not None and g.name not in gateways:
            gateways[g.name] = g
            g = g.via
        return name

    spec_hosts = {
        h.name: {"address": h.address, "port": h.port, "vars": h.vars,
                 "credential": use_cred(h.credential), "gateway": use_gateway(h.gateway)}
        for h in hosts
    }
    spec_groups = {
        g.name: {"hosts": sorted(h.name for h in g.hosts), "children": sorted(c.name for c in g.children),
                 "vars": g.vars, "priority": g.priority,
                 "credential": use_cred(g.credential), "gateway": use_gateway(g.gateway)}
        for g in groups
    }

    # The commit recorded at launch, from the project the job was launched with.
    if job.project_revision is not None:
        project = {"project_id": str(job.project_id), "project_revision": job.project_revision}
    elif t.project.kind == "local":
        project = {"project_dir": t.project.path}
    else:
        raise SpecError("the job has no commit of its git project")

    spec_creds = {}
    for name, c in creds.items():
        secrets = crypto.decrypt(secret_key, c.id, c.secret)
        spec_creds[name] = {"kind": c.kind, "username": c.username, **secrets}

    return {
        "version": SPEC_VERSION,
        "job_id": str(job.id),
        "ee_image": t.ee_image,
        **project,
        "playbook": t.playbook,
        "limit": job.limit,
        "delegate_hosts": list(t.delegate_hosts),
        "extra_vars": job.extra_vars,
        "credentials": spec_creds,
        "gateways": {
            name: {"address": g.address, "port": g.port, "gateway": g.via.name if g.via else None}
            for name, g in gateways.items()
        },
        "inventory": {"hosts": spec_hosts, "groups": spec_groups},
    }
