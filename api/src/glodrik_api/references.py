"""References stay within what their owner may use (docs: design/folders-and-permissions.md, "Sharing").

An object owned by a team may refer to what the organization owns, what its team owns and what is shared with
its team (a grant to the team); one the organization owns only to what the organization owns. Whoever saves the
reference also needs use on it (routes.use_ref): that's about the person, this is about the owner, so a system
admin can't link the Lab team's proxy into the Default team's project either.

Checked once before each commit, for the references the transaction touched: a reference set or changed, its
target or its owner changed (moved to another team), or a share removed. So every path is covered (forms,
moves, sharing, the API) without each endpoint repeating it.
"""

from __future__ import annotations

import uuid
from dataclasses import dataclass
from typing import Callable

from fastapi import HTTPException, status
from sqlalchemy import event, func, inspect, or_, select
from sqlalchemy.orm import Session

from . import models as m
from .access import owner_may_use, team_shares

TOUCHED = "references_touched"

TARGETS = {"credential": m.Credential, "gateway": m.Gateway, "inventory": m.Inventory, "project": m.Project,
           "execution_environment": m.ExecutionEnvironment, "notifier": m.Notifier}
# Changes to these can make a reference wrong: the referring rows, their owners and the targets.
TRACKED = (m.Project, m.Template, m.Inventory, m.InventorySource, m.Host, m.Group, m.Credential, m.Gateway,
           m.ExecutionEnvironment, m.Notifier, m.NotificationSubscription, m.Team, m.Organization, m.Folder)

LABELS = {"credential": "credential", "gateway": "gateway", "inventory": "inventory", "project": "project",
          "execution_environment": "execution environment", "notifier": "notifier", "template": "template",
          "inventory_source": "inventory source", "host": "host", "inventory_group": "group",
          "notification_subscription": "notification", "team": "team", "organization": "organization"}


@dataclass(frozen=True)
class Ref:
    """A column (or a list) of a model that refers to an owned object, and how to find its owner's team."""
    model: type
    kind: str  # the referring object's kind, for messages
    field: str  # the API's field name
    target: str  # the referenced kind
    owner: Callable[[Session, object], tuple[uuid.UUID | None, uuid.UUID]]  # (team or None, an id of the owner)
    ids: Callable[[object], list] = None  # the referenced ids (default: the column of field)


def _self(_session, row):
    return row.team_id, row.id


def _inventory(session, row):
    inv = session.get(m.Inventory, row.inventory_id)
    return (inv.team_id if inv else None), row.inventory_id


def _team(_session, row):
    return row.id, row.id


def _organization(_session, row):
    return None, row.id


def _subscription(session, row):
    """A notification's place: a team, a folder or template (their team), a project or inventory (its owner),
    or the organization."""
    if row.team_id is not None:
        return row.team_id, row.team_id
    for kind, model in (("folder", m.Folder), ("template", m.Template), ("project", m.Project),
                        ("inventory", m.Inventory)):
        if (oid := getattr(row, f"{kind}_id")) is not None:
            obj = session.get(model, oid)
            return (obj.team_id if obj else None), oid
    return None, row.organization_id


REFS = (
    Ref(m.Project, "project", "credential_id", "credential", _self),
    Ref(m.Project, "project", "proxy_credential_id", "credential", _self),
    Ref(m.Project, "project", "ca_credential_id", "credential", _self),
    Ref(m.Template, "template", "project_id", "project", _self),
    Ref(m.Template, "template", "inventory_id", "inventory", _self),
    Ref(m.Template, "template", "credential_id", "credential", _self),
    Ref(m.Template, "template", "execution_environment_id", "execution_environment", _self),
    Ref(m.Template, "template", "vault_credential_ids", "credential", _self,
        ids=lambda t: [c.id for c in t.vault_credentials]),
    Ref(m.Template, "template", "application_credential_ids", "credential", _self,
        ids=lambda t: [c.id for c in t.application_credentials]),
    Ref(m.InventorySource, "inventory_source", "project_id", "project", _inventory),
    Ref(m.InventorySource, "inventory_source", "execution_environment_id", "execution_environment", _inventory),
    Ref(m.InventorySource, "inventory_source", "proxy_credential_id", "credential", _inventory),
    Ref(m.InventorySource, "inventory_source", "ca_credential_id", "credential", _inventory),
    Ref(m.InventorySource, "inventory_source", "credential_ids", "credential", _inventory,
        ids=lambda src: [c.id for c in src.credentials]),
    Ref(m.Host, "host", "credential_id", "credential", _inventory),
    Ref(m.Host, "host", "gateway_id", "gateway", _inventory),
    Ref(m.Group, "inventory_group", "credential_id", "credential", _inventory),
    Ref(m.Group, "inventory_group", "gateway_id", "gateway", _inventory),
    Ref(m.Gateway, "gateway", "via_id", "gateway", _self),
    Ref(m.ExecutionEnvironment, "execution_environment", "registry_credential_id", "credential", _self),
    Ref(m.Notifier, "notifier", "credential_id", "credential", _self),
    Ref(m.NotificationSubscription, "notification_subscription", "notifier_id", "notifier", _subscription),
    Ref(m.Team, "team", "default_credential_id", "credential", _team),
    Ref(m.Organization, "organization", "default_credential_id", "credential", _organization),
    Ref(m.Organization, "organization", "galaxy_credential_ids", "credential", _organization,
        ids=lambda o: [uuid.UUID(str(x)) for x in (o.galaxy_credential_ids or [])]),
)


def _candidates(session: Session, ref: Ref, touched: set) -> list:
    """The rows of ref worth checking: touched themselves, their owner touched (an inventory moved), or one of
    their targets touched (moved, or a share removed)."""
    model = ref.model
    conds = [model.id.in_(touched)]
    if ref.ids is None:
        conds.append(getattr(model, ref.field).in_(touched))
    if hasattr(model, "inventory_id") and ref.owner is _inventory:
        conds.append(model.inventory_id.in_(touched))
    for col in ("folder_id", "template_id", "project_id", "inventory_id"):  # a subscription's place
        if model is m.NotificationSubscription:
            conds.append(getattr(model, col).in_(touched))
    rows = list(session.scalars(select(model).where(or_(*conds))))
    target = TARGETS[ref.target]
    if ref.ids is not None and session.scalar(select(func.count()).select_from(target).where(target.id.in_(touched))):
        # A list's target touched: every row holding it (lists are short and few).
        rows += [r for r in session.scalars(select(model)) if r not in rows and touched & set(ref.ids(r))]
    return rows


def conflicts(session: Session, touched: set) -> list[str]:
    """What the touched references refer to that their owner may not use, as sentences."""
    shares = team_shares(session)
    out = []
    for ref in REFS:
        for row in _candidates(session, ref, touched):
            ids = ref.ids(row) if ref.ids else [getattr(row, ref.field)]
            owner_team, _ = ref.owner(session, row)
            for tid in ids:
                if tid is None:
                    continue
                target = session.get(TARGETS[ref.target], tid)
                if target is None or owner_may_use(owner_team, target.team_id,
                                                   shares.get((ref.target, target.id), set())):
                    continue
                out.append(_sentence(session, ref, row, owner_team, target))
    return out


def _sentence(session: Session, ref: Ref, row, owner_team, target) -> str:
    def team_name(tid):
        t = session.get(m.Team, tid)
        return f"team {t.name}" if t else "another team"
    owner = team_name(owner_team) if owner_team else "the whole organization"
    name = getattr(row, "name", None)
    what = f"{LABELS[ref.kind]} {name}" if name else LABELS[ref.kind]
    return (f"{ref.field} of {what}: {LABELS[ref.target]} {target.name} belongs to {team_name(target.team_id)} "
            f"and isn't shared with {owner}")


# --- the session hook ------------------------------------------------------------------------------


# What makes a change matter: a reference, or where the object belongs (its team, inventory, folder or place).
OWNERSHIP = ("team_id", "inventory_id", "folder_id", "organization_id", "template_id", "project_id")
RELEVANT: dict[type, set[str]] = {}
for _ref in REFS:
    RELEVANT.setdefault(_ref.model, set(OWNERSHIP)).add(
        {"vault_credential_ids": "vault_credentials", "application_credential_ids": "application_credentials",
         "credential_ids": "credentials"}.get(_ref.field, _ref.field))


def _changed(obj) -> bool:
    """A reference or the owner of a tracked object changed (not, say, a host's variables from a sync)."""
    state = inspect(obj)
    keys = RELEVANT.get(type(obj), set(OWNERSHIP))
    return any(k in state.attrs and state.attrs[k].history.has_changes() for k in keys)


def _after_flush(session: Session, _ctx) -> None:
    touched = session.info.setdefault(TOUCHED, set())
    for obj in session.new:
        if isinstance(obj, TRACKED):
            touched.add(obj.id)
    for obj in session.dirty:
        if isinstance(obj, TRACKED) and _changed(obj):
            touched.add(obj.id)
    for obj in (*session.new, *session.dirty, *session.deleted):
        if isinstance(obj, m.Grant) and obj.grantee_team_id is not None:
            touched.add(obj.scope[1])  # a share added or removed: what was shared


def _before_commit(session: Session) -> None:
    if session.info.get(TOUCHED) is None and not (session.new or session.dirty or session.deleted):
        return
    session.flush()
    touched = session.info.pop(TOUCHED, None)
    if not touched:
        return
    found = conflicts(session, touched)
    if found:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_CONTENT, "; ".join(dict.fromkeys(found)))


def _forget(session: Session, *_args) -> None:
    session.info.pop(TOUCHED, None)


def install() -> None:
    """Once per process, before audit's hook (app.create_app calls it)."""
    if not event.contains(Session, "after_flush", _after_flush):
        event.listen(Session, "after_flush", _after_flush)
        event.listen(Session, "before_commit", _before_commit)
        event.listen(Session, "after_rollback", _forget)
        event.listen(Session, "after_soft_rollback", _forget)
