# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Updates of Glodrik from its UI: the installation's machines, and what updates them.

The installer registers its machines at the end of a run (register, python -m glodrik_api ensure-machines). They are
hosts of a built-in inventory, which the built-in template "Update Glodrik" runs on; both belong to the team "Glodrik"
that only system administrators see (Team.system). So a machine's credential, port or gateway are its host's, and
schedules, notifications and the jobs' output work as for any template.

Launching the template (by hand, from the topology page, by a schedule) makes an update run (UpdateRun, one at a time):
the machines that its limit picks, Glodrik's first, then those that run only a worker, then the gateways. Each gets a
job of its own (_begin), in the management EE of the new version, which has that release's installer
(/usr/share/glodrik/installer/update.yml): the settings that the installer saved on the machine are all it needs.
Never on the machine's own worker (Job.excluded_worker), which the job restarts. A machine is done when its API and
worker report the new version, a gateway when a worker reaches it again; the first failure ends the run. The Updater
thread of any API instance moves the run on, so it survives the restart of the instance that started it.

Jobs that run on a machine's worker get what stopping it gives them: 5 minutes. A gateway's job waits as long for the
jobs that use the gateway (Job.held_until), while new ones get another member of its group (gateway_checks.pick).

What can't be updated this way (obstacles): what nothing else keeps running meanwhile. Those take the installer.

The available versions are the management EE's tags in its registry, which a worker lists once a day and on request
(claim_check, from the heartbeat).
"""

from __future__ import annotations

import logging
import re
import threading
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, HTTPException, Request, status
from sqlalchemy import func, or_, select

from . import audit, commands, gateway_checks, inventories, jobspec, topology, zones
from . import models as m
from . import schemas as s
from .app import AdminUser, CurrentSession, SessionDep, Worker

log = logging.getLogger("glodrik.updates")

BUILT_IN = commands.UPDATE
PLAYBOOK = "update_glodrik.yml"
TEAM = "Glodrik"
INVENTORY = "Glodrik machines"
TEMPLATE = "Update Glodrik"
ORGANIZATION = "Default"

GATEWAY_WAIT = timedelta(minutes=5)  # as long as stopping a worker gives its jobs
BACK_WAIT = timedelta(minutes=10)  # for a machine to report its new version
CHECK_EVERY = timedelta(days=1)
CHECK_STALE = timedelta(minutes=5)  # a claimed check whose worker never answered

GLODRIK, DATABASE, WORKERS, GATEWAYS = "glodrik", "glodrik_database", "glodrik_workers", "glodrik_gateways"
FINISHED = ("successful", "failed", "error", "canceled")
ACTIVE = ("running", "verifying")

VERSION_RE = re.compile(r"^(\d+)\.(\d+)\.(\d+)(?:(a|b|rc)(\d+))?$")
SURVEY: dict = {
    "pages": [
        {
            "title": "Version",
            "questions": [
                {
                    "variable": "update_to",
                    "label": "Update to",
                    "type": "choice",
                    "required": True,
                    "default": "minor",
                    "choices": [
                        {"value": "minor", "label": "Newest release of the installed minor version"},
                        {"value": "newest", "label": "Newest release"},
                        {"value": "version", "label": "A given version"},
                    ],
                },
                {
                    "variable": "update_version",
                    "label": "Version",
                    "help": "Such as 0.3.1.",
                    "type": "text",
                    "required": True,
                    "when": 'update_to == "version"',
                },
            ],
        }
    ]
}


# --- versions --------------------------------------------------------------------------------


def version_key(version: str) -> tuple | None:
    """Sorts releases, pre-releases before their release; None for a tag that is no version (latest)."""
    found = VERSION_RE.match(version)
    if found is None:
        return None
    major, minor, patch, kind, n = found.groups()
    return (int(major), int(minor), int(patch), {"a": 0, "b": 1, "rc": 2, None: 3}[kind], int(n or 0))


def split_image(image: str) -> tuple[str, str]:
    """An image's name and its tag ("latest" without one). One pinned by its digest has no tag to replace."""
    if "@" in image:
        raise HTTPException(
            status.HTTP_409_CONFLICT, "the management EE is pinned by its digest: update with the installer"
        )
    name, sep, tag = image.rpartition(":")
    return (name, tag) if sep and "/" not in tag else (image, "latest")


def newest(tags: list[str], installed: str, minor: bool = False) -> str | None:
    """The newest release among the tags that is newer than the installed one; pre-releases only if one is installed.
    minor: of the installed minor version only."""
    own = version_key(installed)
    if own is None:
        return None
    found = [
        (key, tag)
        for tag in tags
        if (key := version_key(tag)) is not None
        and key > own
        and (key[3] == 3 or own[3] < 3)
        and (not minor or key[:2] == own[:2])
    ]
    return max(found)[1] if found else None


def releases(session, settings) -> s.ReleasesOut:
    if settings.management_ee is None:
        return s.ReleasesOut(installed=topology.version())
    try:
        image, installed = split_image(settings.management_ee)
    except HTTPException as e:
        return s.ReleasesOut(installed=topology.version(), error=e.detail)
    check = session.get(m.ReleaseCheck, image)
    tags = check.tags if check is not None else []
    return s.ReleasesOut(
        installed=installed,
        newest=newest(tags, installed),
        newest_minor=newest(tags, installed, minor=True),
        checked_at=check.checked_at if check is not None else None,
        checking=check is not None and check.requested_at is not None,
        error=check.error if check is not None else None,
    )


def target(session, settings, answers: dict) -> str:
    """The version an update installs: the newest one asked for, or the installed one again if there is none (the
    images under its tags may be newer)."""
    found = releases(session, settings)
    choice = answers.get("update_to") or "minor"
    if choice != "version":
        wanted = found.newest if choice == "newest" else found.newest_minor
        return wanted or found.installed
    version = str(answers.get("update_version") or "").strip()
    if version == found.installed:
        return version
    key, own = version_key(version), version_key(found.installed)
    if key is None:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"update_version: {version!r} is no version, such as 0.3.1"
        )
    if own is not None and key < own:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT,
            f"update_version: {found.installed} is installed, and its database can't go back to {version}",
        )
    return version


def claim_check(session, settings, worker: m.Worker, now: datetime) -> str | None:
    """The image whose tags this worker should list now, once a day or when asked: a worker of the main zone, and only
    where the installer registered machines (Kubernetes updates with Helm)."""
    if settings.management_ee is None or worker.zone_id is not None or worker.role not in ("all", "playbooks"):
        return None
    if "@" in settings.management_ee or session.scalar(select(m.Machine.id).limit(1)) is None:
        return None
    image, _ = split_image(settings.management_ee)
    if session.get(m.ReleaseCheck, image) is None:
        session.add(m.ReleaseCheck(image=image, tags=[]))
        session.flush()
    check = session.scalars(
        select(m.ReleaseCheck).where(m.ReleaseCheck.image == image).with_for_update(skip_locked=True)
    ).first()
    if check is None or (check.claimed_at is not None and check.claimed_at > now - CHECK_STALE):
        return None
    due = check.checked_at is None or check.checked_at <= now - CHECK_EVERY
    if not due and check.requested_at is None:
        return None
    check.claimed_at = now
    return image


# --- the machines ----------------------------------------------------------------------------


def ensure(session) -> m.Template:
    """The team, inventory and template, made if missing."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("glodrik.updates"))))
    template = session.scalars(select(m.Template).where(m.Template.built_in == BUILT_IN)).first()
    if template is not None:
        return template
    team = session.scalars(select(m.Team).where(m.Team.system)).first()
    if team is None:
        orgs = session.scalars(select(m.Organization).order_by(m.Organization.created_at)).all()
        if not orgs:
            raise ValueError("there is no organization yet")
        org = next((o for o in orgs if o.name == ORGANIZATION), orgs[0])
        taken = set(session.scalars(select(m.Team.name).where(m.Team.organization_id == org.id)))
        team = m.Team(
            id=uuid.uuid4(),
            organization_id=org.id,
            name=commands.free_name(taken, TEAM),
            description="Glodrik's own machines and their updates, for system administrators only.",
            system=True,
        )
        session.add(team)
        session.flush()
    inventory = m.Inventory(
        id=uuid.uuid4(),
        organization_id=team.organization_id,
        team_id=team.id,
        name=INVENTORY,
        description="The machines that the installer set up.",
    )
    session.add(inventory)
    session.flush()
    template = m.Template(
        id=uuid.uuid4(),
        team_id=team.id,
        name=TEMPLATE,
        description="Update Glodrik's machines, one after the other.",
        project_id=commands.ensure_project(session, team.organization_id).id,
        playbook=PLAYBOOK,
        built_in=BUILT_IN,
        inventory_id=inventory.id,
        limit="all",
        prompts=["limit"],
        fact_cache=False,
        survey=commands.survey_mod.check(SURVEY),
    )
    session.add(template)
    session.flush()
    return template


def register(session, given: list[s.MachineIn]) -> bool:
    """The installation's machines as the installer has them, for those from before; True if anything changed. Its
    address and port are its host's only when they are new, so what an administrator set there stays."""
    template = ensure(session)
    changed = False
    known = {x.name: x for x in session.scalars(select(m.Machine))}
    for g in given:
        machine = known.pop(g.name, None)
        if machine is None:
            machine = m.Machine(id=uuid.uuid4(), name=g.name, instance=g.instance, services=[], fixed=[])
            session.add(machine)
            changed = True
        values: dict[str, Any] = {
            "instance": g.instance,
            "services": g.services,
            "fixed": sorted(g.fixed),
            "local": g.local,
            "port": g.port,
            "gateway_id": _gateway_id(session, g) if GATEWAYS in g.services else None,
        }
        if g.version:
            values["version"] = g.version
        if g.address:
            values["address"] = g.address
        moved = [f for f in ("address", "port") if f in values and getattr(machine, f) != values[f]]
        for field, value in values.items():
            if getattr(machine, field) != value:
                setattr(machine, field, value)
                changed = True
        if g.local or not g.address:
            continue
        if machine.host_id is None:
            host = session.scalars(
                select(m.Host).where(m.Host.inventory_id == template.inventory_id, m.Host.name == g.name)
            ).first() or m.Host(
                id=uuid.uuid4(),
                inventory_id=template.inventory_id,
                name=g.name,
                address=g.address,
                port=g.port,
                vars={},
            )
            session.add(host)
            session.flush()
            machine.host_id = host.id
            changed = True
        elif (host := session.get(m.Host, machine.host_id)) is not None:
            for field in moved:
                setattr(host, field, values[field])
    for machine in known.values():
        forget(session, machine)
        changed = True
    session.flush()
    return changed


def _gateway_id(session, g: s.MachineIn) -> uuid.UUID | None:
    found = session.scalars(
        select(m.Gateway).where(m.Gateway.kind == "gateway", m.Gateway.name == g.gateway).order_by(m.Gateway.created_at)
    ).all()
    return next((x.id for x in found if x.address == g.address), found[0].id if found else None)


def forget(session, machine: m.Machine) -> None:
    host = session.get(m.Host, machine.host_id) if machine.host_id else None
    session.delete(machine)
    session.flush()
    if host is not None:
        session.delete(host)


def _rank(machine: m.Machine) -> tuple:
    """The installer's order: Glodrik's machines, those that run only a worker, the gateways."""
    services = machine.services
    return (0 if GLODRIK in services else 1 if DATABASE in services else 2 if WORKERS in services else 3, machine.name)


class State:
    """What the machines run now, from the heartbeats and the gateways' checks (loaded once)."""

    def __init__(self, session, settings, now: datetime) -> None:
        self.session, self.now = session, now
        self.since = now - timedelta(seconds=settings.worker_offline_seconds)
        self.machines = sorted(session.scalars(select(m.Machine)), key=_rank)
        self.apps = [x for x in self.machines if GLODRIK in x.services]
        self.apis = {a.name: a for a in session.scalars(select(m.ApiHost))}
        self.workers = {w.name: w for w in session.scalars(select(m.Worker))}
        self.template = session.scalars(select(m.Template).where(m.Template.built_in == BUILT_IN)).first()
        self.zones = {z.id: z.name for z in session.scalars(select(m.Zone))}

    def worker(self, machine: m.Machine) -> m.Worker | None:
        """Its worker. With one Glodrik machine, that one's has its container's name, not the machine's."""
        return self.workers.get(machine.instance) if {GLODRIK, WORKERS} & set(machine.services) else None

    def zone(self, machine: m.Machine) -> uuid.UUID | None:
        """The zone its update runs in: its worker's, else its host's (a gateway's, as an administrator set it)."""
        if (w := self.worker(machine)) is not None:
            return w.zone_id
        host = machine.host
        return host.zone_id if host is not None and not {GLODRIK, WORKERS} & set(machine.services) else None

    def version(self, machine: m.Machine) -> str:
        if GLODRIK in machine.services:
            if len(self.apps) == 1:
                return topology.version()
            if (api := self.apis.get(machine.instance)) is not None:
                return api.version
        if WORKERS in machine.services and (w := self.workers.get(machine.instance)) is not None:
            return w.version or machine.version
        return machine.version

    def online(self, machine: m.Machine) -> bool | None:
        """Its API and worker report; None for a machine without either."""
        if GLODRIK in machine.services:
            if len(self.apps) == 1:
                return True
            api = self.apis.get(machine.instance)
            return api is not None and api.seen_at >= self.since
        if WORKERS in machine.services:
            w = self.workers.get(machine.instance)
            return w is not None and w.last_seen_at >= self.since
        return None

    def credential(self, machine: m.Machine) -> m.Credential | None:
        """The machine credential its update gets, as jobspec.build works it out."""
        host, t = machine.host, self.template
        if host is None or t is None:
            return None
        groups = self.session.scalars(select(m.Group).where(m.Group.inventory_id == host.inventory_id)).all()
        conns = inventories.connections_in_effect(self.session, host.inventory_id, [host], list(groups))
        own = conns.hosts[host.id].credential_id
        if own is None:
            mine = inventories.host_groups(self.session, host.inventory_id).get(host.id, ())
            own = next((c for g in mine if g in conns.groups and (c := conns.groups[g].credential_id)), None)
        if own is not None:
            return self.session.get(m.Credential, own)
        return jobspec.job_default_credential(self.session, t)[0]

    def obstacle(self, machine: m.Machine) -> str | None:
        """Why the machine can't be updated from the UI."""
        services = set(machine.services)
        if machine.fixed:
            return f"The installer's inventory sets {', '.join(machine.fixed)}: update it with the installer."
        if DATABASE in services:
            return "It runs the database, which nothing replaces meanwhile: update it with the installer."
        if GLODRIK in services and len(self.apps) < 2:
            return "It is the only machine that runs Glodrik: update it with the installer."
        if machine.local or machine.host is None:
            return "Its address isn't known, as the installer ran on it: update it with the installer."
        if GLODRIK in services and not any(self.online(x) for x in self.apps if x is not machine):
            return "No other Glodrik machine is online."
        zone = self.zone(machine)
        if not any(
            w.name != machine.instance
            and w.zone_id == zone
            and w.role in ("all", "playbooks")
            and w.state == "online"
            and w.last_seen_at >= self.since
            and topology.current(w)
            for w in self.workers.values()
        ):
            if zone is not None:
                return f"Zone {self.zones.get(zone, '')} has no other online worker: update it with the installer."
            return "No other online worker takes playbooks."
        cred = self.credential(machine)
        if cred is None:
            return "It has no machine credential."
        if cred.ask_at_launch:
            return f"Its machine credential, {cred.name}, asks for secrets at launch."
        return None


# --- update runs -----------------------------------------------------------------------------


def running(session) -> m.UpdateRun | None:
    return session.scalars(select(m.UpdateRun).where(m.UpdateRun.status == "running")).first()


def start(
    session,
    state,
    t: m.Template,
    limit: str,
    answers: dict,
    trigger: str,
    user: m.User | None = None,
    launched_by: str | None = None,
    schedule: m.Schedule | None = None,
) -> m.Job:
    """An update run of the machines the limit picks, and its first job. Without a limit, those that can't be updated
    from the UI are left out; ones that it names are refused."""
    session.execute(select(func.pg_advisory_xact_lock(func.hashtext("glodrik.updates"))))
    if running(session) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "an update is already running")
    if state.settings.management_ee is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "GLODRIK_MANAGEMENT_EE isn't set")
    now = datetime.now(UTC)
    version = target(session, state.settings, answers)
    found = State(session, state.settings, now)
    if t.inventory_id is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the template has no inventory")
    tree, _, _ = zones.load_tree(session, t.inventory_id)
    try:
        picked = zones.limit_hosts(tree, limit)
    except zones.LimitError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, f"limit: {e}") from None
    everything = limit.strip() in ("", "all", "*")
    machines = [x for x in found.machines if x.name in picked]
    obstacles = {x.name: why for x in machines if (why := found.obstacle(x)) is not None}
    machines = [x for x in machines if x.name not in obstacles]
    if obstacles and (not everything or not machines):
        raise HTTPException(status.HTTP_409_CONFLICT, " ".join(f"{name}: {why}" for name, why in obstacles.items()))
    if not machines:
        raise HTTPException(status.HTTP_409_CONFLICT, f"limit: no machine of Glodrik's matches {limit!r}")
    run = m.UpdateRun(
        id=uuid.uuid4(),
        version=version,
        trigger=trigger,
        extra_vars=answers,
        schedule_id=schedule.id if schedule else None,
        launched_by_id=user.id if user else None,
        launched_by=user.username if user else launched_by,
        steps=[
            m.UpdateStep(id=uuid.uuid4(), position=i, machine_id=x.id, name=x.name, from_version=found.version(x))
            for i, x in enumerate(machines)
        ],
    )
    session.add(run)
    session.flush()
    _record(session, run, "started", {"machines": [x.name for x in machines]})
    first = run.steps[0]
    return _begin(session, state, run, first, found)


def _record(session, run: m.UpdateRun, what: str, changes: dict | None = None) -> None:
    audit.record(session, f"update.{what}", "update", run.id, f"Glodrik {run.version}", changes)


def _finish(session, run: m.UpdateRun, result: str, error: str | None = None) -> None:
    now = datetime.now(UTC)
    for step in run.steps:
        if step.status == "pending":
            step.status = "skipped"
    run.status, run.error, run.finished_at = result, error, now
    _record(session, run, "finished", {"status": result, **({"error": error} if error else {})})
    session.commit()


def _fail(session, run: m.UpdateRun, step: m.UpdateStep, error: str) -> None:
    step.status, step.error, step.finished_at = "failed", error, datetime.now(UTC)
    _finish(session, run, "failed", f"{step.name}: {error}")


def _begin(session, state, run: m.UpdateRun, step: m.UpdateStep, found: State) -> m.Job:
    """The step's job, started (commits), or an HTTPException saying why not."""
    from . import routes  # routes imports half the API; not at module load

    machine = session.get(m.Machine, step.machine_id) if step.machine_id else None
    t = found.template
    if machine is None or t is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the machine is no longer registered")
    if (why := found.obstacle(machine)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, why)
    if {GLODRIK, WORKERS} & set(machine.services) and machine.host.zone_id != found.zone(machine):
        machine.host.zone_id = found.zone(machine)
    now = datetime.now(UTC)
    image, _ = split_image(state.settings.management_ee)
    hold = machine.gateway_id is not None and bool(_gateway_jobs(session, machine.gateway_id))

    def created(job: m.Job) -> None:
        step.status, step.job_id, step.started_at = "running", job.id, now

    return routes._start(
        session,
        state,
        session.get(m.User, run.launched_by_id) if run.launched_by_id else None,
        t,
        routes.launch_choices(session, _TemplatesOwn(), t, {"limit": machine.name}),
        extra_vars=dict(run.extra_vars),
        trigger=run.trigger,
        schedule=session.get(m.Schedule, run.schedule_id) if run.schedule_id else None,
        launched_by=run.launched_by,
        update=routes.MachineUpdate(
            ee_image=f"{image}:{run.version}",
            excluded_worker=machine.instance if {GLODRIK, WORKERS} & set(machine.services) else None,
            held_until=now + GATEWAY_WAIT if hold else None,
            created=created,
        ),
    )


class _TemplatesOwn:
    """launch_choices' rights for a launch that chooses only the limit: nothing to ask."""

    def owned(self, kind: str, obj) -> frozenset[str]:
        return frozenset()


def _gateway_jobs(session, gateway_id: uuid.UUID) -> list[m.Job]:
    """The running playbook jobs that may use the gateway: a group's pick, or an inventory set to it (or to one that
    is reached through it)."""
    from .dispatch import _inventory_gateways

    via = set(session.scalars(select(m.Gateway.id).where(m.Gateway.via_id == gateway_id))) | {gateway_id}
    cache: dict = {}
    out = []
    for job in session.scalars(select(m.Job).where(m.Job.status == "running", m.Job.kind == "playbook")):
        used = {uuid.UUID(x) for x in (job.gateway_picks or {}).values()}
        if job.inventory_id is not None:
            used |= _inventory_gateways(session, job.inventory_id, cache)
        if used & via:
            out.append(job)
    return out


def _back(session, step: m.UpdateStep, version: str, found: State, since: datetime) -> str | None:
    """What the machine still lacks to be updated, None once it is back on the version."""
    machine = step.machine
    if machine is None:
        return "the machine is no longer registered"
    reports = []
    if GLODRIK in machine.services:
        api = found.apis.get(machine.instance)
        reports.append(("API", api.version if api else None, api.seen_at if api else None))
    if (w := found.worker(machine)) is not None:
        reports.append(("worker", w.version, w.last_seen_at))
    for what, reported, seen in reports:
        if seen is None or seen < since:
            return f"its {what} hasn't reported since the update"
        if version_key(version) is not None and reported != version:
            return f"its {what} still runs {reported}"
    if machine.gateway is not None:
        workers = [w for w in found.workers.values() if w.last_seen_at >= found.since]
        state = gateway_checks.states(session, [machine.gateway], workers, found.now)[machine.gateway.id]
        checked = [c for c in state.checks if c.checked_at >= since]
        if checked and not any(c.ok for c in checked):
            return "no worker reaches the gateway"
        if not checked and machine.gateway.via_id is None:
            return "no worker has checked the gateway since the update"
    return None


def advance(session, state, run: m.UpdateRun) -> None:
    """Moves the run (locked by the caller) on by one step at most."""
    now = datetime.now(UTC)
    session.info["reason"] = f"update to {run.version}"
    step = next((x for x in run.steps if x.status in (*ACTIVE, "pending")), None)
    if step is None:
        return _finish(session, run, "successful")
    if step.status == "running":
        job = step.job
        if job is None:
            return _fail(session, run, step, "its job was deleted")
        if job.status not in FINISHED:
            if (
                job.status == "pending"
                and job.held_until is not None
                and step.machine is not None
                and step.machine.gateway_id is not None
                and not _gateway_jobs(session, step.machine.gateway_id)
            ):
                job.held_until = None
                session.commit()
                state.dispatcher.wake()
            return None
        if job.status != "successful":
            return _fail(session, run, step, f"job #{job.number} ended as {job.status}")
        step.status = "verifying"
    if step.status == "verifying":
        since = step.job.finished_at if step.job is not None and step.job.finished_at else step.started_at or now
        lacks = _back(session, step, run.version, State(session, state.settings, now), since)
        if lacks is not None:
            if now - since > BACK_WAIT:
                return _fail(session, run, step, lacks)
            session.commit()
            return None
        step.status, step.finished_at = "successful", now
        if step.machine is not None:
            step.machine.version = run.version
        if not any(x.status == "pending" for x in run.steps):
            return _finish(session, run, "successful")
        session.commit()
        return None
    if run.stop_requested:
        return _finish(session, run, "stopped")
    try:
        _begin(session, state, run, step, State(session, state.settings, now))
    except HTTPException as e:
        session.rollback()  # and its lock on the run with it: another instance may have it by now
        session.refresh(run, with_for_update=True)
        session.refresh(step)
        if run.status == "running" and step.status == "pending":
            _fail(session, run, step, str(e.detail))
    return None


def tick(state) -> None:
    with state.sessions() as session:
        run = session.scalars(
            select(m.UpdateRun).where(m.UpdateRun.status == "running").with_for_update(skip_locked=True)
        ).first()
        if run is not None:
            advance(session, state, run)


class Updater(threading.Thread):
    """tick() every few seconds, in every API process: whichever gets the run's lock moves it on."""

    def __init__(self, state, interval: float = 5.0) -> None:
        super().__init__(name="glodrik-updater", daemon=True)
        self.state, self.interval = state, interval
        self.stopping = threading.Event()

    def run(self) -> None:
        while not self.stopping.wait(self.interval):
            try:
                tick(self.state)
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("moving the update on failed, retrying")

    def stop(self) -> None:
        self.stopping.set()


# --- the API ---------------------------------------------------------------------------------

router = APIRouter(prefix="/api")
internal = APIRouter(prefix="/internal", dependencies=[Worker])


def _run_out(run: m.UpdateRun | None) -> s.UpdateRunOut | None:
    if run is None:
        return None
    out = s.UpdateRunOut.model_validate(run)
    for step, o in zip(run.steps, out.steps, strict=True):
        if step.job is not None:
            o.job_number, o.job_status, o.pending_reason = step.job.number, step.job.status, step.job.pending_reason
            o.assigned_worker = step.job.assigned_worker
    return out


@router.get("/machines", response_model=s.MachinesOut)
def list_machines(session: SessionDep, request: Request, _: AdminUser):
    """The machines the installer registered (none on Kubernetes), the available releases and the last update."""
    settings = request.app.state.settings
    found = State(session, settings, datetime.now(UTC))
    out = []
    for x in found.machines:
        cred = found.credential(x)
        out.append(
            s.MachineOut(
                id=x.id,
                name=x.name,
                services=x.services,
                address=x.host.address if x.host else None,
                port=x.host.port if x.host else None,
                version=found.version(x),
                online=found.online(x),
                zone_id=found.zone(x),
                gateway_id=x.gateway_id,
                host_id=x.host_id,
                credential_id=x.host.credential_id if x.host else None,
                credential_name=cred.name if cred else None,
                obstacle=found.obstacle(x),
            )
        )
    t = found.template
    last = session.scalars(select(m.UpdateRun).order_by(m.UpdateRun.created_at.desc()).limit(1)).first()
    return s.MachinesOut(
        machines=out,
        releases=releases(session, settings),
        run=_run_out(last),
        template_id=t.id if t else None,
        inventory_id=t.inventory_id if t else None,
        organization_id=t.team.organization_id if t else None,
        team_id=t.team_id if t else None,
        credential_id=t.credential_id if t else None,
    )


@router.post("/machines/check-releases", status_code=202)
def check_releases(session: SessionDep, request: Request, _: AdminUser) -> None:
    """Has a worker list the available releases with its next heartbeat."""
    settings = request.app.state.settings
    if settings.management_ee is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "GLODRIK_MANAGEMENT_EE isn't set")
    image, _tag = split_image(settings.management_ee)
    check = session.get(m.ReleaseCheck, image)
    if check is None:
        check = m.ReleaseCheck(image=image, tags=[])
        session.add(check)
    check.requested_at = datetime.now(UTC)
    session.commit()


@router.post("/machines/update", response_model=s.UpdateRunOut, status_code=201)
def update_machines(body: s.UpdateIn, session: SessionDep, request: Request, found: CurrentSession, _: AdminUser):
    """Launches the template "Update Glodrik": on the named machines or every one that can be updated from the UI."""
    t = session.scalars(select(m.Template).where(m.Template.built_in == BUILT_IN)).first()
    if t is None:
        raise HTTPException(status.HTTP_409_CONFLICT, "the installer hasn't registered any machines")
    limit = "all"
    if body.machine_ids is not None:
        names = list(session.scalars(select(m.Machine.name).where(m.Machine.id.in_(body.machine_ids))))
        if len(names) != len(set(body.machine_ids)):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "machine_ids: unknown machine")
        limit = ",".join(sorted(names))
    answers = {"update_to": body.update_to} | ({"update_version": body.version} if body.version else {})
    start(session, request.app.state, t, limit, answers, "manual", user=found.user)
    return _run_out(running(session))


@router.post("/updates/{id}/stop", response_model=s.UpdateRunOut)
def stop_update(id: uuid.UUID, session: SessionDep, _: AdminUser):
    """Ends the update after the machine it is at."""
    run = session.scalars(select(m.UpdateRun).where(m.UpdateRun.id == id).with_for_update()).first()
    if run is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "update not found")
    if run.status != "running":
        raise HTTPException(status.HTTP_409_CONFLICT, "the update has already ended")
    if not run.stop_requested:
        run.stop_requested = True
        _record(session, run, "stopped")
    session.commit()
    return _run_out(run)


@router.delete("/machines/{id}", status_code=204)
def delete_machine(id: uuid.UUID, session: SessionDep, _: AdminUser) -> None:
    """Forgets a machine that is gone; the installer registers it again while its inventory has it."""
    machine = session.get(m.Machine, id)
    if machine is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "machine not found")
    busy = select(m.UpdateStep.id).where(
        m.UpdateStep.machine_id == id, or_(m.UpdateStep.status.in_(ACTIVE), m.UpdateStep.status == "pending")
    )
    if session.scalar(busy.limit(1)) is not None:
        raise HTTPException(status.HTTP_409_CONFLICT, "it is part of the running update")
    forget(session, machine)
    session.commit()


@internal.put("/release-tags", status_code=204)
def release_tags(body: s.ReleaseTagsIn, session: SessionDep) -> None:
    """The tags a worker found for the image that its heartbeat's answer named (claim_check)."""
    check = session.scalars(select(m.ReleaseCheck).where(m.ReleaseCheck.image == body.image).with_for_update()).first()
    if check is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "not asked for")
    if body.error is None:
        check.tags = [t for t in body.tags if version_key(t) is not None]
    check.error = body.error
    check.checked_at, check.requested_at, check.claimed_at = datetime.now(UTC), None, None
    session.commit()


router.include_router(internal)
