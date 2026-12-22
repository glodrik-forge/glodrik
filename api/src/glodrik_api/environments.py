# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Execution environments (docs: design/execution-environments.md): the images jobs run in, as objects owned by
an organization or a team like credentials. Templates, inventory sources and test runs pick one (use on it);
templates without one run in their team's default, else the organization's, else the built-in one.

Workers pull an image as its pull policy says ("missing", "always", "never"), logging in with its registry
credential (kind "registry"). Inspections: a worker that runs playbooks pulls the image (as for a job) and runs
a short script in it (versions, collections, tools), reported to the API. An inspection is asked for when an
execution environment is created or its image, pull policy or registry change, on request ("Inspect"), and when a
job ran a digest other than the inspected one. Workers take pending inspections with their heartbeat (claim).
Workers report the images they have with their heartbeat, so the page shows which have it. Jobs need ansible-core,
ansible-runner and ssh in it (REQUIRED_TOOLS).
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from urllib.parse import urlsplit

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, or_, select

from . import models as m
from . import schemas as s
from . import topology
from .access import EDIT, USE, VIEW
from .app import AccessDep, SessionDep, SignedIn, Worker

router = APIRouter(prefix="/api")
user = APIRouter(dependencies=[SignedIn])
internal = APIRouter(prefix="/internal", dependencies=[Worker])

PLAYBOOK_ROLES = ("all", "playbooks")
INSPECTION_STALE = timedelta(minutes=15)  # a running inspection whose worker never answered is asked again
CLAIM_MAX = 2  # inspections one heartbeat hands out
# What playbook jobs need in the EE. Gateways (setsid) and passwords (askpass) are the broker's, not the EE's
# (worker/README.md, "EE requirements"); the inspection still reports setsid and sshpass.
REQUIRED_TOOLS = ("ansible-runner", "ssh")


def registry_of(image: str) -> str:
    """The registry an image comes from, as podman reads the reference: docker.io without one."""
    first, sep, _ = image.partition("/")
    if sep and ("." in first or ":" in first or first == "localhost"):
        return first
    return "docker.io"


def registry_host(cred: m.Credential) -> str:
    return urlsplit(cred.url or "").netloc


def missing(ee: m.ExecutionEnvironment) -> list[str]:
    """What jobs need and the inspected image lacks."""
    tools = (ee.inspection or {}).get("tools") or {}
    out = [t for t in REQUIRED_TOOLS if tools and not tools.get(t)]
    if ee.inspection and not ee.inspection.get("ansible_core"):
        out.insert(0, "ansible-core")
    return out


def out(ee: m.ExecutionEnvironment, caps) -> m.ExecutionEnvironment:
    from .routes import with_access

    ee.missing = missing(ee)
    return with_access(ee, set(caps) - {EDIT} if ee.built_in else caps)


BUILT_IN_NAME = "Glodrik management EE"


def ensure_built_in(session, image: str | None, organization_id: uuid.UUID) -> None:
    """The organization's built-in execution environment, with the image of this installation."""
    if image is None:
        return
    E = m.ExecutionEnvironment
    ee = session.scalars(select(E).where(E.organization_id == organization_id, E.built_in)).first()
    if ee is None:
        taken = set(session.scalars(select(E.name).where(E.organization_id == organization_id, E.team_id.is_(None))))
        name, n = BUILT_IN_NAME, 2
        while name in taken:
            name, n = f"{BUILT_IN_NAME} {n}", n + 1
        ee = E(
            id=uuid.uuid4(),
            organization_id=organization_id,
            name=name,
            description="Comes with Glodrik: Ansible with the community collections.",
            image="",
            built_in=True,
        )
        session.add(ee)
    if ee.image != image:
        ee.image, ee.inspection_status = image, None
        # An image built on the workers' machine can't be pulled.
        ee.pull = "never" if registry_of(image) == "localhost" else "missing"
        request_inspection(ee)


def ensure_all_built_in(sessions, image: str | None) -> None:
    """At the API's start. One instance at a time: several may start together."""
    if image is None:
        return
    with sessions() as session:
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext("glodrik.built_in_ee"))))
        for oid in session.scalars(select(m.Organization.id)).all():
            ensure_built_in(session, image, oid)
        session.commit()


def _changeable(ee: m.ExecutionEnvironment) -> m.ExecutionEnvironment:
    if ee.built_in:
        raise HTTPException(status.HTTP_409_CONFLICT, "it comes with Glodrik: it can't be changed or deleted")
    return ee


def request_inspection(ee: m.ExecutionEnvironment) -> None:
    if ee.inspection_status not in ("pending", "running"):
        ee.inspection_status, ee.inspection_error = "pending", None


def _registry(session, acc, ee: m.ExecutionEnvironment, current: uuid.UUID | None = None) -> None:
    """A registry credential of the organization (use on it unless already set), for the image's registry."""
    from .routes import use_ref

    with session.no_autoflush:
        cred = use_ref(
            session,
            acc,
            "credential",
            ee.registry_credential_id,
            "registry_credential_id",
            ee.organization_id,
            current=current,
        )
    if cred is None:
        return
    if cred.kind != "registry":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "registry_credential_id: not a registry credential")
    if registry_host(cred) != registry_of(ee.image):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"registry_credential_id: {cred.name} logs in to {registry_host(cred)}, the image comes "
            f"from {registry_of(ee.image)}",
        )


@user.get("/execution-environments", response_model=list[s.ExecutionEnvironmentOut])
def list_environments(
    session: SessionDep, acc: AccessDep, organization: uuid.UUID | None = None, team: uuid.UUID | None = None
):
    """With use_count: how many templates and inventory sources use each, and organizations and teams as their default
    (the list's Usage chart; unused ones can be deleted)."""
    from .routes import _list_owned

    ees = _list_owned(session, acc, "execution_environment", organization, team)
    counts: dict[uuid.UUID, int] = {}
    for col in (
        m.Template.execution_environment_id,
        m.InventorySource.execution_environment_id,
        m.Team.default_execution_environment_id,
        m.Organization.default_execution_environment_id,
    ):
        for eid, n in session.execute(select(col, func.count()).where(col.in_([e.id for e in ees])).group_by(col)):
            if eid is not None:
                counts[eid] = counts.get(eid, 0) + n
    for ee in ees:
        ee.use_count = counts.get(ee.id, 0)
    return [out(ee, ee.access) for ee in ees]


@user.post("/execution-environments", response_model=s.ExecutionEnvironmentOut, status_code=201)
def create_environment(body: s.ExecutionEnvironmentIn, session: SessionDep, acc: AccessDep, request: Request):
    """Needs edit where it goes, and use on the registry credential. A worker inspects it at its next heartbeat."""
    from .routes import _owner, commit

    ee = m.ExecutionEnvironment(
        id=uuid.uuid4(),
        name=body.name,
        description=body.description,
        image=body.image,
        pull=body.pull,
        registry_credential_id=body.registry_credential_id,
        inspection_status="pending",
        **_owner(session, acc, body),
    )
    _registry(session, acc, ee)
    session.add(ee)
    commit(session)
    return out(ee, acc.owned("execution_environment", ee))


@user.post("/execution-environments/{id}/copy", response_model=s.ExecutionEnvironmentOut, status_code=201)
def copy_environment(id: uuid.UUID, body: s.ObjectCopyIn, session: SessionDep, acc: AccessDep, request: Request):
    """A new execution environment with the same image, pull and registry login, of the same owner (a built-in one's
    copy is an ordinary one). Needs view on it and what creating the copy needs."""
    from .routes import _copy_body

    ee = _environment(session, acc, id, VIEW)
    return create_environment(_copy_body(ee, s.ExecutionEnvironmentIn, name=body.name), session, acc, request)


def _environment(session, acc, id: uuid.UUID, cap: str) -> m.ExecutionEnvironment:
    from .routes import _owned

    return _owned(session, acc, "execution_environment", id, cap)


@user.get("/execution-environments/{id}", response_model=s.ExecutionEnvironmentOut)
def get_environment(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    ee = _environment(session, acc, id, VIEW)
    return out(ee, ee.access)


@user.patch("/execution-environments/{id}", response_model=s.ExecutionEnvironmentOut)
def update_environment(id: uuid.UUID, body: s.ExecutionEnvironmentPatch, session: SessionDep, acc: AccessDep):
    """Needs edit. A new image, pull policy or registry is inspected again."""
    from .routes import _move_owner, _no_nulls, apply, commit

    ee = _changeable(_environment(session, acc, id, EDIT))
    _no_nulls(body, "name", "image", "pull", "description")
    before = (ee.image, ee.pull, ee.registry_credential_id)
    _move_owner(session, acc, ee, body)
    apply(ee, body, skip=("team_id",))
    if "registry_credential_id" in body.model_fields_set or "image" in body.model_fields_set:
        _registry(session, acc, ee, current=before[2])
    if (ee.image, ee.pull, ee.registry_credential_id) != before:
        ee.inspection_status = None
        request_inspection(ee)
    commit(session)
    return out(ee, acc.owned("execution_environment", ee))


@user.delete("/execution-environments/{id}", status_code=204)
def delete_environment(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    from .routes import delete

    return delete(
        session,
        _changeable(_environment(session, acc, id, EDIT)),
        "still in use by templates or inventory sources, or as a default",
    )


@user.post("/execution-environments/{id}/inspect", response_model=s.ExecutionEnvironmentOut)
def inspect_environment(id: uuid.UUID, session: SessionDep, acc: AccessDep, request: Request):
    """Asks a worker to pull (as the pull policy says) and inspect it again. Needs use."""
    from .routes import commit

    ee = _environment(session, acc, id, USE)
    request_inspection(ee)
    commit(session)
    return out(ee, ee.access)


@user.get("/execution-environments/{id}/workers", response_model=list[s.EnvironmentWorker])
def environment_workers(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The workers that run playbooks, and whether each has the image, as of its last heartbeat."""
    ee = _environment(session, acc, id, VIEW)
    rows = []
    for w in session.scalars(select(m.Worker).where(m.Worker.role.in_(PLAYBOOK_ROLES)).order_by(m.Worker.name)):
        found = next((i for i in (w.images or []) if i.get("image") == ee.image), None)
        rows.append(
            s.EnvironmentWorker(
                name=w.name, state=w.state, has_image=found is not None, digest=found.get("digest") if found else None
            )
        )
    return rows


@user.get("/execution-environments/{id}/usage", response_model=s.EnvironmentUsage)
def environment_usage(id: uuid.UUID, session: SessionDep, acc: AccessDep):
    """The organization and teams whose default it is, and the templates and inventory sources that choose it: those
    the user can see, and how many others there are. While there are any, it can't be deleted."""
    ee = _environment(session, acc, id, VIEW)
    uses: list[s.EnvironmentUse] = []
    hidden = 0
    Org, T = m.Organization, m.Team
    for o in session.scalars(select(Org).where(Org.default_execution_environment_id == ee.id)):
        if acc.sees_org(o.id):
            uses.append(s.EnvironmentUse(id=o.id, name=o.name, kind="organization"))
        else:
            hidden += 1
    for team in session.scalars(select(T).where(T.default_execution_environment_id == ee.id).order_by(T.name)):
        if acc.sees_team(team.id):
            uses.append(s.EnvironmentUse(id=team.id, name=team.name, kind="team"))
        else:
            hidden += 1
    for t in session.scalars(
        select(m.Template).where(m.Template.execution_environment_id == ee.id).order_by(m.Template.name)
    ):
        if VIEW in acc.template(t):
            uses.append(s.EnvironmentUse(id=t.id, name=t.name, kind="template"))
        else:
            hidden += 1
    for src in session.scalars(
        select(m.InventorySource)
        .where(m.InventorySource.execution_environment_id == ee.id)
        .order_by(m.InventorySource.name)
    ):
        inv = session.get(m.Inventory, src.inventory_id)
        if inv is not None and VIEW in acc.owned("inventory", inv):
            uses.append(
                s.EnvironmentUse(
                    id=src.id, name=f"{inv.name}: {src.name}", kind="inventory_source", inventory_id=inv.id
                )
            )
        else:
            hidden += 1
    return s.EnvironmentUsage(uses=uses, hidden=hidden)


# --- for workers ----------------------------------------------------------------------------------------------


def registry_login(secret_key: bytes, ee: m.ExecutionEnvironment) -> dict | None:
    """The registry login for pulling the image (a job spec's ee_registry): {host, username, password}."""
    cred = ee.registry_credential
    if cred is None:
        return None
    from .jobspec import _secrets

    return {
        "host": registry_host(cred),
        "username": cred.username,
        "password": _secrets(secret_key, cred).get("password", ""),
    }


def spec(secret_key: bytes, ee: m.ExecutionEnvironment) -> dict:
    """What a job spec says about its execution environment."""
    return {
        "ee_image": ee.image,
        "ee_pull": ee.pull,
        "ee_registry": registry_login(secret_key, ee),
        "ee_id": str(ee.id),
        "ee_digest": (ee.inspection or {}).get("digest"),
    }


def claim(session, worker: m.Worker, now: datetime) -> list[uuid.UUID]:
    """Pending inspections (and running ones whose worker never answered) for a worker that runs playbooks."""
    if worker.role not in PLAYBOOK_ROLES or worker.state != "online" or not topology.current(worker):
        return []
    E = m.ExecutionEnvironment
    rows = session.scalars(
        select(E)
        .where(
            or_(
                E.inspection_status == "pending",
                (E.inspection_status == "running") & (E.inspection_started_at < now - INSPECTION_STALE),
            )
        )
        .order_by(E.updated_at)
        .limit(CLAIM_MAX)
        .with_for_update(skip_locked=True)
    ).all()
    for ee in rows:
        ee.inspection_status, ee.inspection_worker, ee.inspection_started_at = "running", worker.name, now
    return [ee.id for ee in rows]


def ran_digest(session, job: m.Job, digest: str | None) -> None:
    """A job ran the image with this digest: another than the inspected one is inspected again."""
    if not digest or job.execution_environment_id is None:
        return
    ee = session.get(m.ExecutionEnvironment, job.execution_environment_id)
    if ee is not None and ee.image == job.ee_image and (ee.inspection or {}).get("digest") != digest:
        request_inspection(ee)


@internal.get("/execution-environments/{id}/spec")
def inspection_spec(id: uuid.UUID, session: SessionDep, request: Request) -> dict:
    ee = session.get(m.ExecutionEnvironment, id)
    if ee is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "execution environment not found")
    from .jobspec import SpecError

    try:
        return spec(request.app.state.settings.secret_key, ee)
    except SpecError as e:  # the registry credential's secrets don't decrypt
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


@internal.put("/execution-environments/{id}/inspection", status_code=204)
def report_inspection(id: uuid.UUID, body: s.InspectionIn, session: SessionDep):
    """A worker's inspection. One the API no longer waits for (asked again meanwhile) is ignored."""
    from .routes import commit

    ee = session.scalars(
        select(m.ExecutionEnvironment).where(m.ExecutionEnvironment.id == id).with_for_update()
    ).first()
    if ee is None or ee.inspection_status != "running":
        return
    ee.inspected_at = datetime.now(UTC)
    if body.status == "ok":
        ee.inspection_status, ee.inspection_error = "ok", None
        ee.inspection = body.inspection.model_dump() if body.inspection else None
    else:
        ee.inspection_status, ee.inspection_error = "failed", (body.error or "failed")[:10000]
    commit(session)


router.include_router(user)
router.include_router(internal)
