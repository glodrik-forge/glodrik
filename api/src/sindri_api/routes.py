"""API routes. Everything except /api/health needs the admin token; /api/internal needs the worker token."""

from __future__ import annotations

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Annotated, TypeVar

from fastapi import APIRouter, Header, HTTPException, Query, Request, Response, status
from fastapi.responses import StreamingResponse
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError

from . import certs, crypto, jobspec, queue
from . import models as m
from . import schemas as s
from .app import Admin, SessionDep, Worker, health

router = APIRouter(prefix="/api")
admin = APIRouter(dependencies=[Admin])
internal = APIRouter(prefix="/internal", dependencies=[Worker])

T = TypeVar("T", bound=m.Base)


# --- helpers -------------------------------------------------------------------


def get_or_404(session, model: type[T], id: uuid.UUID) -> T:
    obj = session.get(model, id)
    if obj is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


def ref(session, model: type[T], id: uuid.UUID | None, field: str) -> T | None:
    if id is None:
        return None
    obj = session.get(model, id)
    if obj is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"{field}: not found")
    return obj


def commit(session, conflict: str = "conflicts with existing data") -> None:
    try:
        session.commit()
    except IntegrityError as e:
        session.rollback()
        msg = str(e.orig).lower()
        if "unique" in msg or "duplicate" in msg:
            detail = "name already exists"
        elif "foreign key" in msg:
            detail = "still in use"
        else:
            detail = conflict
        raise HTTPException(status.HTTP_409_CONFLICT, detail) from None


def delete(session, obj) -> Response:
    session.delete(obj)
    commit(session)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


def apply(obj, patch: s.Patch, skip: tuple[str, ...] = ()) -> None:
    for field in patch.model_fields_set - set(skip):
        setattr(obj, field, getattr(patch, field))


# --- health --------------------------------------------------------------------


@router.get("/health")
def get_health(request: Request, response: Response) -> dict:
    """No authentication: for load balancers and the dev script."""
    result = health(request)
    if any(v != "ok" for v in result.values()):
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return result


@admin.get("/me")
def me() -> dict:
    return {"role": "admin"}


# --- credentials -----------------------------------------------------------------


def _store_secrets(cred: m.Credential, key: bytes, secrets: dict[str, str]) -> None:
    secrets = {k: v for k, v in secrets.items() if v}
    if not (secrets.get("ssh_private_key") or secrets.get("password")):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "needs ssh_private_key or password")
    if "ssh_private_key" in secrets and "PRIVATE KEY" not in secrets["ssh_private_key"]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "ssh_private_key is not a private key")
    cred.secret = crypto.encrypt(key, cred.id, secrets)
    cred.has_ssh_private_key = "ssh_private_key" in secrets
    cred.has_password = "password" in secrets
    cred.has_become_password = "become_password" in secrets


@admin.get("/credentials", response_model=list[s.CredentialOut])
def list_credentials(session: SessionDep):
    return session.scalars(select(m.Credential).order_by(m.Credential.name)).all()


@admin.post("/credentials", response_model=s.CredentialOut, status_code=201)
def create_credential(body: s.CredentialIn, session: SessionDep, request: Request):
    cred = m.Credential(id=uuid.uuid4(), name=body.name, kind=body.kind, username=body.username)
    _store_secrets(cred, request.app.state.settings.secret_key,
                   body.model_dump(include=set(crypto.SECRET_FIELDS)))
    session.add(cred)
    commit(session)
    return cred


@admin.get("/credentials/{id}", response_model=s.CredentialOut)
def get_credential(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Credential, id)


@admin.patch("/credentials/{id}", response_model=s.CredentialOut)
def update_credential(id: uuid.UUID, body: s.CredentialPatch, session: SessionDep, request: Request):
    cred = get_or_404(session, m.Credential, id)
    apply(cred, body, skip=crypto.SECRET_FIELDS)
    changed = body.model_fields_set & set(crypto.SECRET_FIELDS)
    if changed:
        key = request.app.state.settings.secret_key
        secrets = crypto.decrypt(key, cred.id, cred.secret)
        for field in changed:
            secrets[field] = getattr(body, field)  # None clears it
        _store_secrets(cred, key, secrets)
    commit(session)
    return cred


@admin.delete("/credentials/{id}", status_code=204)
def delete_credential(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Credential, id))


# --- gateways --------------------------------------------------------------------


def _check_gateway_chain(session, gw: m.Gateway) -> None:
    seen, cur = {gw.id}, gw.via_id
    while cur is not None:
        if cur in seen:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "via_id: gateway chain loops")
        seen.add(cur)
        cur = session.get(m.Gateway, cur).via_id


@admin.get("/gateways", response_model=list[s.GatewayOut])
def list_gateways(session: SessionDep):
    return session.scalars(select(m.Gateway).order_by(m.Gateway.name)).all()


@admin.post("/gateways", response_model=s.GatewayOut, status_code=201)
def create_gateway(body: s.GatewayIn, session: SessionDep):
    ref(session, m.Gateway, body.via_id, "via_id")
    gw = m.Gateway(id=uuid.uuid4(), **body.model_dump())
    session.add(gw)
    commit(session)
    return gw


@admin.get("/gateways/{id}", response_model=s.GatewayOut)
def get_gateway(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Gateway, id)


@admin.patch("/gateways/{id}", response_model=s.GatewayOut)
def update_gateway(id: uuid.UUID, body: s.GatewayPatch, session: SessionDep):
    gw = get_or_404(session, m.Gateway, id)
    if "via_id" in body.model_fields_set:
        ref(session, m.Gateway, body.via_id, "via_id")
    apply(gw, body)
    _check_gateway_chain(session, gw)
    commit(session)
    return gw


@admin.delete("/gateways/{id}", status_code=204)
def delete_gateway(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Gateway, id))


# --- inventories, hosts, groups ------------------------------------------------------


@admin.get("/inventories", response_model=list[s.InventoryOut])
def list_inventories(session: SessionDep):
    return session.scalars(select(m.Inventory).order_by(m.Inventory.name)).all()


@admin.post("/inventories", response_model=s.InventoryOut, status_code=201)
def create_inventory(body: s.InventoryIn, session: SessionDep):
    inv = m.Inventory(**body.model_dump())
    session.add(inv)
    commit(session)
    return inv


@admin.get("/inventories/{id}", response_model=s.InventoryOut)
def get_inventory(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Inventory, id)


@admin.patch("/inventories/{id}", response_model=s.InventoryOut)
def update_inventory(id: uuid.UUID, body: s.InventoryPatch, session: SessionDep):
    inv = get_or_404(session, m.Inventory, id)
    apply(inv, body)
    commit(session)
    return inv


@admin.delete("/inventories/{id}", status_code=204)
def delete_inventory(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Inventory, id))


def _in_inventory(session, model: type[T], inv_id: uuid.UUID, id: uuid.UUID) -> T:
    obj = get_or_404(session, model, id)
    if obj.inventory_id != inv_id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{model.__tablename__[:-1]} not found")
    return obj


def _check_refs(session, body) -> None:
    if "credential_id" in body.model_fields_set or isinstance(body, s.In):
        ref(session, m.Credential, body.credential_id, "credential_id")
    if "gateway_id" in body.model_fields_set or isinstance(body, s.In):
        ref(session, m.Gateway, body.gateway_id, "gateway_id")


@admin.get("/inventories/{inv_id}/hosts", response_model=list[s.HostOut])
def list_hosts(inv_id: uuid.UUID, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    return session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id).order_by(m.Host.name)).all()


@admin.post("/inventories/{inv_id}/hosts", response_model=s.HostOut, status_code=201)
def create_host(inv_id: uuid.UUID, body: s.HostIn, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    _check_refs(session, body)
    host = m.Host(inventory_id=inv_id, **body.model_dump())
    session.add(host)
    commit(session)
    return host


@admin.get("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def get_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return _in_inventory(session, m.Host, inv_id, id)


@admin.patch("/inventories/{inv_id}/hosts/{id}", response_model=s.HostOut)
def update_host(inv_id: uuid.UUID, id: uuid.UUID, body: s.HostPatch, session: SessionDep):
    host = _in_inventory(session, m.Host, inv_id, id)
    _check_refs(session, body)
    apply(host, body)
    commit(session)
    return host


@admin.delete("/inventories/{inv_id}/hosts/{id}", status_code=204)
def delete_host(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return delete(session, _in_inventory(session, m.Host, inv_id, id))


def _group_out(g: m.Group) -> s.GroupOut:
    return s.GroupOut(id=g.id, name=g.name, hosts=sorted(h.name for h in g.hosts),
                      children=sorted(c.name for c in g.children), vars=g.vars, priority=g.priority,
                      credential_id=g.credential_id, gateway_id=g.gateway_id)


def _set_members(session, group: m.Group, body) -> None:
    inv_id = group.inventory_id
    if body.hosts is not None and ("hosts" in body.model_fields_set or isinstance(body, s.In)):
        hosts = session.scalars(select(m.Host).where(m.Host.inventory_id == inv_id,
                                                     m.Host.name.in_(body.hosts))).all()
        missing = set(body.hosts) - {h.name for h in hosts}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"hosts: unknown {sorted(missing)}")
        group.hosts = list(hosts)
    if body.children is not None and ("children" in body.model_fields_set or isinstance(body, s.In)):
        children = session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id,
                                                         m.Group.name.in_(body.children))).all()
        missing = set(body.children) - {c.name for c in children}
        if missing:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"children: unknown {sorted(missing)}")
        group.children = list(children)
        _check_group_cycles(group)


def _check_group_cycles(group: m.Group) -> None:
    def walk(g: m.Group, path: tuple[uuid.UUID, ...]) -> None:
        for c in g.children:
            if c.id in path or c is group:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "children: group cycle")
            walk(c, path + (c.id,))
    walk(group, (group.id,))


@admin.get("/inventories/{inv_id}/groups", response_model=list[s.GroupOut])
def list_groups(inv_id: uuid.UUID, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    groups = session.scalars(select(m.Group).where(m.Group.inventory_id == inv_id).order_by(m.Group.name))
    return [_group_out(g) for g in groups]


@admin.post("/inventories/{inv_id}/groups", response_model=s.GroupOut, status_code=201)
def create_group(inv_id: uuid.UUID, body: s.GroupIn, session: SessionDep):
    get_or_404(session, m.Inventory, inv_id)
    _check_refs(session, body)
    group = m.Group(id=uuid.uuid4(), inventory_id=inv_id,
                    **body.model_dump(exclude={"hosts", "children"}))
    session.add(group)
    _set_members(session, group, body)
    commit(session)
    return _group_out(group)


@admin.get("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def get_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return _group_out(_in_inventory(session, m.Group, inv_id, id))


@admin.patch("/inventories/{inv_id}/groups/{id}", response_model=s.GroupOut)
def update_group(inv_id: uuid.UUID, id: uuid.UUID, body: s.GroupPatch, session: SessionDep):
    group = _in_inventory(session, m.Group, inv_id, id)
    _check_refs(session, body)
    apply(group, body, skip=("hosts", "children"))
    _set_members(session, group, body)
    commit(session)
    return _group_out(group)


@admin.delete("/inventories/{inv_id}/groups/{id}", status_code=204)
def delete_group(inv_id: uuid.UUID, id: uuid.UUID, session: SessionDep):
    return delete(session, _in_inventory(session, m.Group, inv_id, id))


# --- projects --------------------------------------------------------------------


@admin.get("/projects", response_model=list[s.ProjectOut])
def list_projects(session: SessionDep):
    return session.scalars(select(m.Project).order_by(m.Project.name)).all()


@admin.post("/projects", response_model=s.ProjectOut, status_code=201)
def create_project(body: s.ProjectIn, session: SessionDep):
    project = m.Project(**body.model_dump())
    session.add(project)
    commit(session)
    return project


@admin.get("/projects/{id}", response_model=s.ProjectOut)
def get_project(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Project, id)


@admin.patch("/projects/{id}", response_model=s.ProjectOut)
def update_project(id: uuid.UUID, body: s.ProjectPatch, session: SessionDep):
    project = get_or_404(session, m.Project, id)
    apply(project, body)
    commit(session)
    return project


@admin.delete("/projects/{id}", status_code=204)
def delete_project(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Project, id))


# --- templates and jobs ------------------------------------------------------------


def _check_template(session, t: m.Template) -> None:
    ref(session, m.Project, t.project_id, "project_id")
    ref(session, m.Inventory, t.inventory_id, "inventory_id")
    names = set(session.scalars(select(m.Host.name).where(m.Host.inventory_id == t.inventory_id)))
    missing = set(t.delegate_hosts) - names
    if missing:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"delegate_hosts: not in the inventory: {sorted(missing)}")


@admin.get("/templates", response_model=list[s.TemplateOut])
def list_templates(session: SessionDep):
    return session.scalars(select(m.Template).order_by(m.Template.name)).all()


@admin.post("/templates", response_model=s.TemplateOut, status_code=201)
def create_template(body: s.TemplateIn, session: SessionDep):
    t = m.Template(**body.model_dump())
    _check_template(session, t)
    session.add(t)
    commit(session)
    return t


@admin.get("/templates/{id}", response_model=s.TemplateOut)
def get_template(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Template, id)


@admin.patch("/templates/{id}", response_model=s.TemplateOut)
def update_template(id: uuid.UUID, body: s.TemplatePatch, session: SessionDep):
    t = get_or_404(session, m.Template, id)
    apply(t, body)
    _check_template(session, t)
    commit(session)
    return t


@admin.delete("/templates/{id}", status_code=204)
def delete_template(id: uuid.UUID, session: SessionDep):
    return delete(session, get_or_404(session, m.Template, id))


@admin.post("/templates/{id}/launch", response_model=s.JobOut, status_code=201)
def launch(id: uuid.UUID, body: s.LaunchIn, session: SessionDep, request: Request):
    """Creates a pending job and puts it on the queue."""
    t = get_or_404(session, m.Template, id)
    job = m.Job(id=uuid.uuid4(), template_id=t.id, template_name=t.name,
                limit=body.limit if body.limit is not None else t.limit,
                extra_vars={**t.extra_vars, **body.extra_vars})
    session.add(job)
    commit(session)
    queue.enqueue(request.app.state.valkey, request.app.state.keys, str(job.id))
    return job


@admin.get("/jobs", response_model=list[s.JobOut])
def list_jobs(session: SessionDep):
    return session.scalars(select(m.Job).order_by(m.Job.created_at.desc()).limit(200)).all()


@admin.get("/jobs/{id}", response_model=s.JobOut)
def get_job(id: uuid.UUID, session: SessionDep):
    return get_or_404(session, m.Job, id)


FINISHED = ("successful", "failed", "error", "canceled")


@admin.get("/jobs/{id}/events", response_model=list[s.JobEventOut])
def list_events(id: uuid.UUID, session: SessionDep,
                after: Annotated[int, Query(ge=0)] = 0, limit: Annotated[int, Query(ge=1, le=1000)] = 500):
    get_or_404(session, m.Job, id)
    return session.scalars(select(m.JobEvent).where(m.JobEvent.job_id == id, m.JobEvent.counter > after)
                           .order_by(m.JobEvent.counter).limit(limit)).all()


@admin.get("/jobs/{id}/events/stream")
def stream_events(id: uuid.UUID, request: Request, session: SessionDep,
                  last_event_id: Annotated[int | None, Header()] = None,
                  after: Annotated[int, Query(ge=0)] = 0):
    """Server-sent events: stored events as they arrive, then "end" with the job's status.

    Reads from PostgreSQL, so it works with any number of API instances.
    Resumes after Last-Event-ID (the event counter) on reconnect.
    """
    get_or_404(session, m.Job, id)
    sessions = request.app.state.sessions
    start = last_event_id if last_event_id is not None else after

    def generate():
        last, idle, deadline = start, 0.0, None
        while True:
            with sessions() as db:
                events = db.scalars(select(m.JobEvent).where(m.JobEvent.job_id == id, m.JobEvent.counter > last)
                                    .order_by(m.JobEvent.counter).limit(500)).all()
                job = db.get(m.Job, id)
                stored = db.scalar(select(func.count()).select_from(m.JobEvent).where(m.JobEvent.job_id == id))
            for e in events:
                data = s.JobEventOut.model_validate(e).model_dump(mode="json")
                yield f"id: {e.counter}\nevent: job_event\ndata: {json.dumps(data)}\n\n"
                last = e.counter
            if job is None:
                return
            if job.status in FINISHED and not events:
                # The worker reports how many events it sent; wait until they're stored,
                # but not forever if some were lost.
                deadline = deadline or time.monotonic() + 30
                if stored >= (job.event_count or 0) or time.monotonic() > deadline:
                    yield f"event: end\ndata: {json.dumps({'status': job.status, 'rc': job.rc})}\n\n"
                    return
            if events:
                idle = 0.0
            else:
                idle += 0.5
                if idle >= 15:
                    idle = 0.0
                    yield ": keepalive\n\n"
            time.sleep(0.5)

    return StreamingResponse(generate(), media_type="text/event-stream",
                             headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"})


# --- internal: worker --------------------------------------------------------------


@internal.post("/jobs/{id}/start", response_model=s.JobOut)
def start_job(id: uuid.UUID, body: s.StartIn, session: SessionDep):
    """A worker took the job. Refused unless the job is still pending."""
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "pending":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    job.status, job.worker, job.started_at = "running", body.worker, datetime.now(UTC)
    commit(session)
    return job


@internal.post("/jobs/{id}/certificate", response_model=s.CertificateOut)
def job_certificate(id: uuid.UUID, body: s.CertificateIn, session: SessionDep, request: Request):
    """Sign the job's gateway key. Once per job, while it runs, and only for
    destinations in the job's inventory."""
    settings = request.app.state.settings
    if settings.ca_key is None:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, "no CA configured (SINDRI_CA_KEY)")
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is {job.status}")
    if job.certificate_issued_at is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "a certificate was already issued for this job")
    if not body.destinations:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "destinations: empty")
    try:
        allowed = jobspec.allowed_destinations(session, job)
    except jobspec.SpecError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None
    outside = sorted(set(body.destinations) - allowed)
    if outside:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT,
                            f"destinations not in the job's inventory: {outside}")
    destinations = sorted(set(body.destinations))
    validity = timedelta(hours=settings.cert_validity_hours)
    try:
        cert = certs.sign(certs.load_ca(settings.ca_key), body.public_key, str(job.id), destinations, validity)
    except certs.CertError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, str(e)) from None
    job.certificate_issued_at = datetime.now(UTC)
    commit(session)
    return s.CertificateOut(certificate=cert, key_id=certs.key_id(str(job.id), destinations),
                            valid_before=job.certificate_issued_at + validity)


@internal.post("/jobs/{id}/finish", response_model=s.JobOut)
def finish_job(id: uuid.UUID, body: s.FinishIn, session: SessionDep):
    job = session.scalars(select(m.Job).where(m.Job.id == id).with_for_update()).first()
    if job is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "job not found")
    if job.status not in ("pending", "running"):
        raise HTTPException(status.HTTP_409_CONFLICT, f"job is already {job.status}")
    job.status, job.rc, job.ee_digest = body.status, body.rc, body.ee_digest
    job.scope, job.error, job.event_count = body.scope, body.error, body.event_count
    job.finished_at = datetime.now(UTC)
    commit(session)
    return job


@internal.get("/jobs/{id}/spec")
def job_spec(id: uuid.UUID, session: SessionDep, request: Request) -> dict:
    """The job spec v1, with decrypted credentials. Only for the worker."""
    job = get_or_404(session, m.Job, id)
    try:
        return jobspec.build(session, job, request.app.state.settings.secret_key)
    except jobspec.SpecError as e:
        raise HTTPException(status.HTTP_409_CONFLICT, str(e)) from None


router.include_router(admin)
router.include_router(internal)
