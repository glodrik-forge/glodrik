# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The audit log: every change in Glodrik, who made it and when.

Changes to the objects in SPECS are recorded on their own: after each flush, the inserted, changed and
deleted objects and their changed fields are collected; at commit they're written as entries, in the same
transaction, so there's no change without an entry and no entry for a change that was rolled back. What
isn't a change of a row (signing in, adding a group member) is recorded with record().

Who: the request's signed-in user (app.current_session sets session.info["actor"]), else the system with
session.info["reason"] (e.g. "push (github)"). The request's address, user agent and id come from
app.get_session.

Entries form a hash chain: each one's hash covers its content and the previous entry's hash, so changing
or deleting entries in the database breaks the chain (verify()). Writers take a transaction-level advisory
lock for it, at the very end of their transaction, so entries are chained in commit order. The table
refuses updates and deletes (migration 0025).
"""

from __future__ import annotations

import hashlib
import json
import uuid
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from decimal import Decimal
from typing import Any, Callable

from sqlalchemy import event, func, insert, inspect, select
from sqlalchemy.orm import Session
from sqlalchemy.orm.attributes import get_history

from . import models as m

LOCK = 0x5341_7564  # pg_advisory_xact_lock key of the chain
GENESIS = "0" * 64  # the first entry's prev_hash
MAX_VALUE = 1000  # longer values (extra variables, certificates) are kept as their hash and size
PENDING = "audit_pending"


# --- what is recorded ------------------------------------------------------------------------


@dataclass(frozen=True)
class Spec:
    type: str
    ignore: frozenset[str] = frozenset()  # not changes anyone made (sync results, timestamps)
    secret: frozenset[str] = frozenset()  # recorded as "set"/"changed", never their value
    collections: tuple[str, ...] = ()  # many-to-many relationships: members added and removed
    parent: tuple[str, str] | None = None  # (type, attribute with its id)
    users_only: bool = False  # only changes users make (a worker's heartbeat isn't one)
    type_attr: str | None = None  # the type is this attribute's value (a Library entry's kind: collection, role)


ALWAYS_IGNORED = frozenset({"id", "created_at", "updated_at"})
SPECS: dict[type, Spec] = {
    m.Organization: Spec("organization", collections=("default_vault_credentials",)),
    m.Team: Spec("team", collections=("default_vault_credentials",)),
    m.UserGroup: Spec("user_group", collections=("members",)),
    m.Grant: Spec("grant"),
    m.User: Spec("user", ignore=frozenset({"last_login_at"}), secret=frozenset({"password_hash"})),
    m.Credential: Spec("credential", secret=frozenset({"secret"})),
    m.Gateway: Spec("gateway", collections=("members",)),
    m.Zone: Spec("zone"),
    m.ExecutionEnvironment: Spec(
        "execution_environment",
        ignore=frozenset(
            {
                "inspection",
                "inspection_status",
                "inspection_error",
                "inspection_worker",
                "inspection_started_at",
                "inspected_at",
            }
        ),
    ),
    m.LibraryNamespace: Spec("namespace", ignore=frozenset({"avatar", "avatar_type"})),  # avatar_sha256 tells
    m.LibraryCollection: Spec(
        "collection",
        ignore=frozenset({"latest_version", "description", "tags", "kind"}),
        parent=("namespace", "namespace_id"),
        type_attr="kind",
    ),
    m.LibraryRemoteSource: Spec(
        "remote_source", ignore=frozenset({"sync_job_id", "sync_status", "sync_error", "synced_at"})
    ),
    m.Inventory: Spec("inventory"),
    m.Host: Spec(
        "host", ignore=frozenset({"manual"}), secret=frozenset({"request_token"}), parent=("inventory", "inventory_id")
    ),
    m.InventorySource: Spec(
        "inventory_source",
        collections=("credentials", "vault_credentials"),
        parent=("inventory", "inventory_id"),
        ignore=frozenset(
            {
                "all_vars",
                "all_credential_id",
                "all_gateway_id",
                "revision",
                "synced_at",
                "sync_job_id",
                "sync_status",
                "sync_error",
                "sync_again",
            }
        ),
    ),
    m.Group: Spec(
        "inventory_group",
        ignore=frozenset({"manual"}),
        collections=("hosts", "children"),
        parent=("inventory", "inventory_id"),
    ),
    m.Project: Spec(
        "project",
        ignore=frozenset(
            {
                "revision",
                "playbooks",
                "submodules",
                "content_revision",
                "synced_branch",
                "synced_at",
                "sync_job_id",
                "sync_status",
                "catalog",
                "sync_error",
                "webhook_pending",
            }
        ),
    ),
    m.WebhookSecret: Spec(
        "webhook_secret",
        ignore=frozenset({"last_used_at", "created_by"}),
        secret=frozenset({"secret"}),
        parent=("project", "project_id"),
    ),
    m.Folder: Spec("folder"),
    m.ReportToken: Spec(
        "report_token",
        users_only=True,
        secret=frozenset({"token_hash"}),
        ignore=frozenset({"last_used_at", "created_by"}),
    ),
    m.Notifier: Spec("notifier", secret=frozenset({"secret"})),
    m.NotificationSubscription: Spec("notification_subscription"),
    m.Schedule: Spec(
        "schedule",
        users_only=True,
        secret=frozenset({"secret_vars", "asked_secrets"}),
        ignore=frozenset({"next_run_at", "last_run_at", "last_job_id", "last_error", "owner_id"}),
    ),
    m.Template: Spec(
        "template",
        parent=("project", "project_id"),
        collections=("vault_credentials", "application_credentials"),
        ignore=frozenset({"survey_source"}),
        secret=frozenset({"survey_secret_defaults"}),
    ),
    m.Worker: Spec(
        "worker",
        ignore=frozenset(
            {"role", "zone_id", "source", "version", "running", "down_reason", "registered_at", "last_seen_at"}
        ),
        users_only=True,
    ),
}
# Shown as "password" rather than the column's name.
RENAMED = {"password_hash": "password"}


def system(reason: str) -> dict:
    return {"type": "system", "id": None, "name": reason}


def user(u: m.User) -> dict:
    return {"type": "user", "id": u.id, "name": u.username}


@dataclass
class Record:
    """An entry before it's written: the object may still need its name or organization looked up."""

    action: str
    object_type: str
    object_id: str | None
    object_name: str | None = None
    changes: dict = field(default_factory=dict)
    organization_id: uuid.UUID | None = None
    team_id: uuid.UUID | None = None
    parent_type: str | None = None
    parent_id: str | None = None
    obj: Any = None  # the ORM object, for what's only known after the flush (a job's number)
    resolve: Callable[[Session, "Record"], None] | None = None
    actor: dict | None = None


def record(
    session: Session,
    action: str,
    object_type: str,
    object_id: Any,
    object_name: str,
    changes: dict | None = None,
    organization_id: uuid.UUID | None = None,
    team_id: uuid.UUID | None = None,
    parent: tuple[str, Any] | None = None,
    actor: dict | None = None,
) -> None:
    """Records something that isn't a change of a row of SPECS; written at the session's next commit."""
    session.info.setdefault(PENDING, []).append(
        Record(
            action,
            object_type,
            None if object_id is None else str(object_id),
            object_name,
            {k: _value(v) for k, v in (changes or {}).items()},
            organization_id,
            team_id,
            parent[0] if parent else None,
            str(parent[1]) if parent else None,
            actor=actor,
        )
    )


# --- values ------------------------------------------------------------------------------------


def _plain(v: Any) -> Any:
    if isinstance(v, uuid.UUID):
        return str(v)
    if isinstance(v, datetime | date):
        return v.isoformat()
    if isinstance(v, Decimal):
        return float(v)
    if isinstance(v, bytes):
        return "(binary)"
    if isinstance(v, dict):
        return {str(k): _plain(x) for k, x in v.items()}
    if isinstance(v, list | tuple | set | frozenset):
        return [_plain(x) for x in v]
    return v


def _value(v: Any) -> Any:
    v = _plain(v)
    text = json.dumps(v, sort_keys=True, ensure_ascii=False)
    if len(text) > MAX_VALUE:
        return {"sha256": hashlib.sha256(text.encode()).hexdigest(), "size": len(text)}
    return v


def _name(obj) -> str:
    for attr in ("name", "username"):
        if (v := getattr(obj, attr, None)) is not None:
            return str(v)
    return str(getattr(obj, "id", ""))


# --- collecting changes --------------------------------------------------------------------------


def _columns(obj, spec: Spec):
    """The recorded columns that are loaded: server defaults (a job's number) aren't until read again."""
    ignored = ALWAYS_IGNORED | spec.ignore
    state = inspect(obj)
    for attr in state.mapper.column_attrs:
        if attr.key not in ignored and attr.key not in state.unloaded:
            yield attr.key


def _snapshot(obj, spec: Spec) -> dict:
    out = {}
    for key in _columns(obj, spec):
        v = getattr(obj, key)
        if key in spec.secret:
            if v:
                out[RENAMED.get(key, key)] = "set"
        elif v not in (None, "", [], {}):
            out[key] = _value(v)
    return out


def _updates(obj, spec: Spec) -> dict:
    out: dict[str, Any] = {}
    for key in _columns(obj, spec):
        h = get_history(obj, key)
        if not h.has_changes():
            continue
        old, new = (h.deleted or [None])[0], (h.added or [None])[0]
        if old == new and h.deleted:
            continue
        if key in spec.secret:
            out[RENAMED.get(key, key)] = "changed"
        else:
            out[key] = {"old": _value(old), "new": _value(new)}
    for key in spec.collections:
        h = get_history(obj, key)
        added, removed = sorted(_name(x) for x in h.added), sorted(_name(x) for x in h.deleted)
        if added or removed:
            out[key] = {k: v for k, v in (("added", added), ("removed", removed)) if v}
    return out


def _object_record(session: Session, obj, action: str, changes: dict) -> Record:
    spec = SPECS[type(obj)]
    kind = str(getattr(obj, spec.type_attr) or spec.type) if spec.type_attr else spec.type
    r = Record(f"{kind}.{action}", kind, str(obj.id), _name(obj), changes, obj=obj)
    if spec.parent:
        r.parent_type, pid = spec.parent[0], getattr(obj, spec.parent[1])
        r.parent_id = str(pid) if pid else None
    elif isinstance(obj, m.Schedule | m.NotificationSubscription):
        r.parent_type, r.parent_id = _owner_of(session, obj)
    _place(session, obj, r)
    if isinstance(obj, m.Grant):
        kind, scope_id = obj.scope
        if kind != "organization":
            r.parent_type, r.parent_id = kind, str(scope_id)
        r.resolve = _grant_name
    elif isinstance(obj, m.NotificationSubscription):
        place = r.resolve

        def name(session: Session, r: Record) -> None:
            if place is not None:
                place(session, r)
            _subscription_name(session, r)

        r.resolve = name
    return r


def _subscription_name(session: Session, r: Record) -> None:
    """ "ops on project web": the notifier and the place it's attached to, not the subscription's id."""
    sub = r.obj
    with session.no_autoflush:
        notifier = session.get(m.Notifier, sub.notifier_id)
        where = ""
        for kind, model in (
            ("organization", m.Organization),
            ("team", m.Team),
            ("folder", m.Folder),
            ("template", m.Template),
            ("project", m.Project),
            ("inventory", m.Inventory),
            ("namespace", m.LibraryNamespace),
            ("remote_source", m.LibraryRemoteSource),
        ):
            if (oid := getattr(sub, f"{kind}_id", None)) is not None:
                target = session.get(model, oid)
                where = f" on {kind} {_name(target) if target else '(deleted)'}"
                break
    r.object_name = f"{notifier.name if notifier else 'a deleted notifier'}{where}"


def _owner_of(session: Session, obj) -> tuple[str | None, str | None]:
    """The page a schedule or notification subscription belongs to, for its history (its Schedules or
    Notifications tab): a source's schedule its inventory's; the organization's subscriptions have none, as grants."""
    for kind in ("team", "folder", "template", "project", "inventory", "namespace", "remote_source"):
        if (value := getattr(obj, f"{kind}_id", None)) is not None:
            return kind, str(value)
    if (source_id := getattr(obj, "inventory_source_id", None)) is not None:
        with session.no_autoflush:
            source = session.get(m.InventorySource, source_id)
        if source is not None:
            return "inventory", str(source.inventory_id)
    return None, None


SCOPES = {
    "organization": m.Organization,
    "team": m.Team,
    "folder": m.Folder,
    "template": m.Template,
    "credential": m.Credential,
    "gateway": m.Gateway,
    "inventory": m.Inventory,
    "project": m.Project,
    "execution_environment": m.ExecutionEnvironment,
    "namespace": m.LibraryNamespace,
}


def _grant_name(session: Session, r: Record) -> None:
    """ "editor for alice on project web": the grant's role, principal and scope, as they are now."""
    g = r.obj
    with session.no_autoflush:
        if g.user_id is not None:
            who = session.get(m.User, g.user_id)
            principal = f"user {who.username}" if who else "a deleted user"
        elif g.grantee_team_id is not None:
            team = session.get(m.Team, g.grantee_team_id)
            principal = f"team {team.name}" if team else "a deleted team"
        else:
            grp = session.get(m.UserGroup, g.group_id)
            principal = f"group {grp.name}" if grp else "a deleted group"
        kind, scope_id = g.scope
        target = session.get(SCOPES[kind], scope_id)
    what = g.role
    if g.removes:
        gone = ", ".join(g.removes)
        what = f"removal of {gone}" if g.role == "removal" else f"{g.role} with {gone} removed"
    r.object_name = f"{what} for {principal} on {kind} {_name(target) if target else '(deleted)'}"


def _place(session: Session, obj, r: Record) -> None:
    """The organization and team an object belongs to, as far as known without a query."""
    if isinstance(obj, m.Organization):
        r.organization_id = obj.id
    elif isinstance(obj, m.Team):
        r.organization_id, r.team_id = obj.organization_id, obj.id
    else:
        r.organization_id = getattr(obj, "organization_id", None)
        r.team_id = getattr(obj, "team_id", None)
    if r.organization_id is None and (r.team_id or r.parent_id):
        r.resolve = _resolve_place


def _resolve_place(session: Session, r: Record) -> None:
    with session.no_autoflush:
        if r.team_id is not None and (team := session.get(m.Team, r.team_id)) is not None:
            r.organization_id = team.organization_id
        elif r.parent_type == "inventory" and (inv := session.get(m.Inventory, uuid.UUID(r.parent_id))):
            r.organization_id, r.team_id = inv.organization_id, inv.team_id
        elif r.parent_type == "project" and (p := session.get(m.Project, uuid.UUID(r.parent_id))):
            r.organization_id, r.team_id = p.organization_id, p.team_id
        elif r.parent_type == "namespace" and (ns := session.get(m.LibraryNamespace, uuid.UUID(r.parent_id))):
            r.organization_id, r.team_id = ns.organization_id, ns.team_id


def _job_records(session: Session, job: m.Job, new: bool) -> list[Record]:
    """Launches, relaunches and syncs (a new job), and cancels by a user (canceled_by set)."""

    def number(_session, r: Record) -> None:
        r.changes = {"job": job.number, **r.changes}
        if r.action == "job.canceled":
            r.object_name = f"#{job.number} {job.template_name}"

    if new:
        if job.trigger == "cli":
            return []  # a test run is recorded once its working copy came (testruns.py: job.test_run)
        if job.kind == "library_import":
            return []  # recorded as the version's publication (library_jobs.py)
        if job.kind == "project_sync":
            r = Record(
                "project.synced",
                "project",
                str(job.project_id),
                job.template_name,
                {"trigger": job.trigger, "branch": job.project_branch},
            )
        elif job.kind == "external":
            x = job.external or {}
            r = Record(
                "job.reported",
                "job",
                str(job.id),
                job.template_name,
                {
                    k: v
                    for k, v in (
                        ("controller", x.get("controller")),
                        ("user", x.get("user")),
                        ("playbook", job.playbook),
                        ("token", x.get("token")),
                    )
                    if v
                },
            )
        elif job.kind == "library_sync":
            r = Record(
                "remote_source.synced",
                "remote_source",
                str(job.library_remote_source_id),
                job.template_name,
                {"trigger": job.trigger},
            )
        elif job.kind == "inventory_sync":
            r = Record(
                "inventory_source.synced",
                "inventory_source",
                str(job.inventory_source_id),
                job.template_name,
                {"trigger": job.trigger, "revision": job.project_revision},
                parent_type="inventory",
                parent_id=str(job.inventory_id) if job.inventory_id else None,
            )
        else:
            r = Record(
                "job.relaunched" if job.trigger == "relaunch" else "template.launched",
                "template",
                str(job.template_id),
                job.template_name,
                {
                    k: _value(v)
                    for k, v in (
                        ("trigger", job.trigger),
                        ("limit", job.limit),
                        ("extra_vars", job.extra_vars),
                        ("secret_vars", job.secret_var_names),
                        ("revision", job.project_revision),
                        ("branch", job.project_branch),
                    )
                    if v not in (None, {}, "")
                },
                parent_type="project",
                parent_id=str(job.project_id) if job.project_id else None,
            )
    elif get_history(job, "canceled_by").added and job.canceled_by:
        before = list(get_history(job, "status").deleted)
        if job.kind == "inventory_sync":
            parent_type: str | None = "inventory"
            parent = job.inventory_id
        else:
            parent_type, parent = "project" if job.project_id else None, job.project_id
        r = Record(
            "job.canceled",
            "job",
            str(job.id),
            job.template_name,
            {"status": before[0] if before else job.status},
            parent_type=parent_type,
            parent_id=str(parent) if parent else None,
        )
    else:
        return []
    r.organization_id, r.team_id, r.resolve = job.organization_id, job.team_id, number
    return [r]


def _after_flush(session: Session, _context) -> None:
    has_user = (session.info.get("actor") or {}).get("type") == "user"
    pending = session.info.setdefault(PENDING, [])
    for obj in session.new:
        if isinstance(obj, m.Job):
            pending += _job_records(session, obj, new=True)
        elif (spec := SPECS.get(type(obj))) and (has_user or not spec.users_only):
            pending.append(_object_record(session, obj, "created", _snapshot(obj, spec)))
    for obj in session.dirty:
        if isinstance(obj, m.Job):
            pending += _job_records(session, obj, new=False)
        elif (
            (spec := SPECS.get(type(obj)))
            and (has_user or not spec.users_only)
            and session.is_modified(obj, include_collections=True)
        ):
            if changes := _updates(obj, spec):
                pending.append(_object_record(session, obj, "updated", changes))
    for obj in session.deleted:
        if (spec := SPECS.get(type(obj))) and (has_user or not spec.users_only):
            pending.append(_object_record(session, obj, "deleted", _snapshot(obj, spec)))


# --- writing -------------------------------------------------------------------------------------


def _content(row: dict) -> str:
    """What an entry's hash covers: every column but the hash, in a fixed form."""
    keys = [c.name for c in m.AuditEntry.__table__.columns if c.name != "hash"]
    out = {}
    for k in keys:
        v = row.get(k)
        if isinstance(v, datetime):
            v = v.astimezone(UTC).isoformat()
        elif isinstance(v, uuid.UUID):
            v = str(v)
        out[k] = v
    return json.dumps(out, sort_keys=True, ensure_ascii=False, separators=(",", ":"))


def entry_hash(row: dict) -> str:
    return hashlib.sha256(_content(row).encode()).hexdigest()


def _before_commit(session: Session) -> None:
    session.flush()  # collects what's still unflushed (_after_flush)
    pending: list[Record] = session.info.pop(PENDING, [])
    if not pending:
        return
    for r in pending:
        if r.resolve is not None:
            r.resolve(session, r)
    actor = session.info.get("actor") or system(session.info.get("reason", "glodrik"))
    req = session.info.get("request") or {}
    conn = session.connection()
    conn.execute(select(func.pg_advisory_xact_lock(LOCK)))
    prev = conn.scalar(select(m.AuditEntry.hash).order_by(m.AuditEntry.id.desc()).limit(1)) or GENESIS
    now = datetime.now(UTC)
    for r in pending:
        who = r.actor or actor
        row = {
            "id": conn.scalar(select(func.nextval("audit_log_id_seq"))),
            "time": now,
            "actor_type": who["type"],
            "actor_id": who["id"],
            "actor_name": who["name"][:255],
            "source": req.get("source"),
            "forwarded_for": req.get("forwarded_for"),
            "user_agent": req.get("user_agent"),
            "request_id": req.get("request_id"),
            "action": r.action,
            "object_type": r.object_type,
            "object_id": r.object_id,
            "object_name": (r.object_name or "")[:255],
            "parent_type": r.parent_type,
            "parent_id": r.parent_id,
            "organization_id": r.organization_id,
            "team_id": r.team_id,
            "changes": r.changes,
            "prev_hash": prev,
        }
        row["hash"] = prev = entry_hash(row)
        conn.execute(insert(m.AuditEntry).values(**row))


def _forget(session: Session, *_args) -> None:
    session.info.pop(PENDING, None)


def install() -> None:
    """Once per process: records changes of every session (app.create_app calls it)."""
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)
        event.listen(Session, "before_commit", _before_commit)
        event.listen(Session, "after_rollback", _forget)
        event.listen(Session, "after_soft_rollback", _forget)


# --- checking ------------------------------------------------------------------------------------


def verify(session: Session, batch: int = 1000) -> dict:
    """Walks the chain: each entry's hash matches its content and the entry before it. Returns the
    number of entries checked and the first broken one, if any."""
    prev, count, last_id = GENESIS, 0, 0
    columns = m.AuditEntry.__table__.columns
    while True:
        rows = (
            session.execute(
                select(m.AuditEntry.__table__).where(columns.id > last_id).order_by(columns.id).limit(batch)
            )
            .mappings()
            .all()
        )
        if not rows:
            return {"ok": True, "entries": count, "broken_at": None, "last_hash": prev}
        for found in rows:
            row = dict(found)
            if row["prev_hash"] != prev:
                return {"ok": False, "entries": count, "broken_at": row["id"], "reason": "missing or reordered entries"}
            if entry_hash(row) != row["hash"]:
                return {"ok": False, "entries": count, "broken_at": row["id"], "reason": "entry changed"}
            prev, last_id, count = row["hash"], row["id"], count + 1
