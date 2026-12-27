# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Who may do what.

Grants give a user or a group a role on an organization or one thing in it:
a team, a folder, a template, or a credential, gateway, inventory or project.
A role is a set of capabilities:

    view   see it (and jobs and output of templates)
    use    attach it: an inventory, project, credential or gateway to a template, host or group
    run    launch templates
    test   test runs: a working copy uploaded with the glodrik CLI runs against an inventory (in a team)
    edit   create, change, move and delete
    admin  manage grants on it; on an organization also teams and groups

Grants add up and are inherited downwards: organization → team → folder →
subfolders → templates, and organization → team → the team's objects. A
grant's removals take capabilities away from a user or group on its scope
and everything below it, regardless of grants on those scopes. Without view,
nothing is left. A grant with only removals uses the role "removal".
Removals don't affect admins or a team's own runs (TeamAccess). Objects owned by the
organization itself can be seen and used by every member of the
organization; changing them needs edit on the organization. Inventory hosts
and groups count as their inventory.

A team's credential, gateway, inventory, project or execution environment can be shared with another
team (a grant to the team, "use" only). Whoever has view or use on that team gets them on the shared
object too, and the team's objects may refer to it. An object may only refer to what its owner may use
(owner_may_use; checked for every save in references.py): what the organization owns, what its own team
owns, and what's shared with its team. Objects the organization owns may only refer to the organization's.

Glodrik's own team (Team.system: its machines and their updates, updates.py) and everything it has are for
system admins only, whatever is granted on its organization.

Launching only needs run on the template, not use on the credentials and
inventory behind it: that's what templates are for.

System admins (users.is_admin) can do everything everywhere. A user is a
member of an organization while they're in one of its groups or have a grant
of their own in it.

Endpoints answer 404 for things the user can't see at all, so existence
doesn't leak, and 403 when they can see it but lack the capability.
"""

from __future__ import annotations

import uuid
from collections import defaultdict
from typing import Any

from fastapi import HTTPException, status
from sqlalchemy import and_, or_, select
from sqlalchemy.orm import Session

from . import models as m

VIEW, USE, RUN, TEST, EDIT, ADMIN = "view", "use", "run", "test", "edit", "admin"
ROLES: dict[str, frozenset[str]] = {
    "viewer": frozenset({VIEW}),
    "use": frozenset({VIEW, USE}),
    "operator": frozenset({VIEW, RUN}),
    # Test runs execute uploaded code with the inventory's credentials: a right of its own, in
    # Tester and Admin only.
    "tester": frozenset({VIEW, USE, TEST}),
    "editor": frozenset({VIEW, USE, RUN, EDIT}),
    "admin": frozenset({VIEW, USE, RUN, TEST, EDIT, ADMIN}),
}
REMOVAL = "removal"
REMOVABLE = (VIEW, USE, RUN, TEST, EDIT)
Granted = tuple[frozenset[str], list[tuple[str, uuid.UUID]]]  # capabilities and the scopes they come through
ALL = ROLES["admin"]
NONE: frozenset[str] = frozenset()
MEMBER = frozenset({VIEW, USE})  # on objects owned by the organization

OWNED_KINDS: dict[str, Any] = {
    "credential": m.Credential,
    "gateway": m.Gateway,
    "inventory": m.Inventory,
    "project": m.Project,
    "notifier": m.Notifier,
    "execution_environment": m.ExecutionEnvironment,
    "namespace": m.LibraryNamespace,
    "remote_source": m.LibraryRemoteSource,  # no grants of its own: its owner's
}


class Access:
    """The capabilities of one user, from their grants and their groups' grants (loaded once per request)."""

    def __init__(self, session: Session, user: m.User) -> None:
        self.session, self.user = session, user
        self.system = user.is_admin
        group_ids = set(
            session.scalars(
                select(m.user_group_members.c.user_group_id).where(m.user_group_members.c.user_id == user.id)
            )
        )
        self.group_orgs = (
            set(session.scalars(select(m.UserGroup.organization_id).where(m.UserGroup.id.in_(group_ids))))
            if group_ids
            else set()
        )
        conditions = [m.Grant.user_id == user.id]
        if group_ids:
            conditions.append(m.Grant.group_id.in_(group_ids))
        self.grants = list(session.scalars(select(m.Grant).where(or_(*conditions))))
        self.by_scope: dict[tuple[str, uuid.UUID], frozenset[str]] = defaultdict(frozenset)
        self.removed: dict[tuple[str, uuid.UUID], frozenset[str]] = defaultdict(frozenset)
        for g in self.grants:
            key = g.scope
            if g.removes:
                self.removed[key] = self.removed[key] | frozenset(g.removes)
            if g.role != REMOVAL:
                self.by_scope[key] = self.by_scope[key] | ROLES[g.role]
        self.member_orgs = self.group_orgs | {g.organization_id for g in self.grants if g.role != REMOVAL}
        self.shares = team_shares(session)
        self._folders: dict[uuid.UUID, m.Folder] | None = None
        self._team_orgs: dict[uuid.UUID, uuid.UUID] | None = None
        self.hidden_teams = (
            frozenset() if self.system else frozenset(session.scalars(select(m.Team.id).where(m.Team.system)))
        )

    # --- lookups ---------------------------------------------------------------------

    @property
    def folders(self) -> dict[uuid.UUID, m.Folder]:
        if self._folders is None:
            self._folders = {f.id: f for f in self.session.scalars(select(m.Folder))}
        return self._folders

    def team_org(self, team_id: uuid.UUID) -> uuid.UUID | None:
        if self._team_orgs is None:
            self._team_orgs = dict(self.session.execute(select(m.Team.id, m.Team.organization_id)).all())
        return self._team_orgs.get(team_id)

    def forget_folders(self) -> None:
        """After folders changed in this request."""
        self._folders = None

    # --- capabilities ------------------------------------------------------------------

    # Each place's grants (_*_granted) with the scopes they come through, from the top: _cut takes the removals
    # on any of them away.
    def _cut(self, caps: frozenset[str], scopes: list[tuple[str, uuid.UUID]]) -> frozenset[str]:
        if ADMIN in caps or not self.removed:
            return caps
        gone = frozenset().union(*(self.removed.get(key, NONE) for key in scopes))
        return NONE if VIEW in gone else caps - gone

    def _org_granted(self, org_id: uuid.UUID) -> Granted:
        return ALL if self.system else self.by_scope.get(("organization", org_id), NONE), [("organization", org_id)]

    def _team_granted(self, team_id: uuid.UUID) -> Granted:
        org = self.team_org(team_id)
        if org is None or team_id in self.hidden_teams:
            return NONE, []
        caps, scopes = self._org_granted(org)
        return caps | self.by_scope.get(("team", team_id), NONE), [*scopes, ("team", team_id)]

    def _folder_granted(self, folder_id: uuid.UUID) -> Granted:
        f = self.folders.get(folder_id)
        if f is None:
            return NONE, []
        caps, scopes = self._team_granted(f.team_id)
        seen: list[tuple[str, uuid.UUID]] = []
        while f is not None and ("folder", f.id) not in seen:
            seen.append(("folder", f.id))
            caps = caps | self.by_scope.get(("folder", f.id), NONE)
            f = self.folders.get(f.parent_id) if f.parent_id else None
        return caps, scopes + seen[::-1]

    def _place_granted(self, team_id: uuid.UUID, folder_id: uuid.UUID | None) -> Granted:
        return self._folder_granted(folder_id) if folder_id else self._team_granted(team_id)

    def _template_granted(self, t: m.Template) -> Granted:
        caps, scopes = self._place_granted(t.team_id, t.folder_id)
        if t.team_id in self.hidden_teams:
            return NONE, []
        return caps | self.by_scope.get(("template", t.id), NONE), [*scopes, ("template", t.id)]

    def org(self, org_id: uuid.UUID) -> frozenset[str]:
        return self._cut(*self._org_granted(org_id))

    def team(self, team_id: uuid.UUID) -> frozenset[str]:
        return self._cut(*self._team_granted(team_id))

    def folder(self, folder_id: uuid.UUID) -> frozenset[str]:
        return self._cut(*self._folder_granted(folder_id))

    def place(self, team_id: uuid.UUID, folder_id: uuid.UUID | None) -> frozenset[str]:
        """A team's top level, or a folder."""
        return self._cut(*self._place_granted(team_id, folder_id))

    def template(self, t: m.Template) -> frozenset[str]:
        return self._cut(*self._template_granted(t))

    def owned(self, kind: str, obj) -> frozenset[str]:
        """A credential, gateway, inventory, project, notifier, execution environment or Library namespace."""
        if obj.team_id in self.hidden_teams:
            return NONE
        caps, scopes = self._org_granted(obj.organization_id)
        caps |= self.by_scope.get((kind, obj.id), NONE)
        if obj.team_id is not None:
            caps |= self.by_scope.get(("team", obj.team_id), NONE)
            scopes.append(("team", obj.team_id))
        elif obj.organization_id in self.member_orgs:
            caps |= MEMBER
        for team_id in self.shares.get((kind, obj.id), ()):  # shared with a team: what its people have, up to use
            caps |= self.team(team_id) & MEMBER
        return self._cut(caps, [*scopes, (kind, obj.id)])

    def job(self, job: m.Job) -> frozenset[str]:
        """A job counts for the team it was launched in (or its organization) and for its template where
        that is now, so it stays visible after the template is deleted or moved. A project sync counts
        for the project, an inventory sync for the inventory."""
        if job.team_id in self.hidden_teams:
            return NONE
        caps = self.team(job.team_id) if job.team_id else self.org(job.organization_id)
        if job.template_id is not None and (t := self.session.get(m.Template, job.template_id)) is not None:
            granted, scopes = self._template_granted(t)
            caps = self._cut(caps | granted, scopes)  # a removal on the template counts for its jobs, too
        if (
            job.kind == "project_sync"
            and job.project_id is not None
            and (p := self.session.get(m.Project, job.project_id)) is not None
        ):
            caps |= self.owned("project", p)
        if (
            job.kind == "inventory_sync"
            and job.inventory_id is not None
            and (inv := self.session.get(m.Inventory, job.inventory_id)) is not None
        ):
            caps |= self.owned("inventory", inv)
        if (
            job.kind == "library_import"
            and job.library_namespace_id is not None
            and (ns := self.session.get(m.LibraryNamespace, job.library_namespace_id)) is not None
        ):
            caps |= self.owned("namespace", ns)
        if (
            job.kind == "library_sync"
            and job.library_remote_source_id is not None
            and (src := self.session.get(m.LibraryRemoteSource, job.library_remote_source_id)) is not None
        ):
            caps |= self.owned("remote_source", src)
        return caps

    def scope(self, kind: str, obj) -> frozenset[str]:
        """Capabilities on a grant scope: an organization, team, folder, template or owned object."""
        if kind == "organization":
            return self.org(obj.id)
        if kind == "team":
            return self.team(obj.id)
        if kind == "folder":
            return self.folder(obj.id)
        if kind == "template":
            return self.template(obj)
        return self.owned(kind, obj)

    # --- what to show ------------------------------------------------------------------

    def sees_org(self, org_id: uuid.UUID) -> bool:
        return self.system or org_id in self.member_orgs

    def sees_team(self, team_id: uuid.UUID) -> bool:
        """A team shows up for whoever can see it or anything in it (to navigate there)."""
        if VIEW in self.team(team_id):
            return True
        for (kind, id), caps in self.by_scope.items():
            if VIEW not in caps:
                continue
            if kind == "folder" and (f := self.folders.get(id)) and f.team_id == team_id and VIEW in self.folder(id):
                return True
            if (
                kind == "template"
                and (t := self.session.get(m.Template, id))
                and t.team_id == team_id
                and VIEW in self.template(t)
            ):
                return True
            if (
                kind in OWNED_KINDS
                and (o := self.session.get(OWNED_KINDS[kind], id))
                and o.team_id == team_id
                and VIEW in self.owned(kind, o)
            ):
                return True
        return False

    def job_condition(self):
        """SQL condition for the jobs this user can see (job() for many jobs at once)."""
        if self.system:
            return True
        if self.hidden_teams:
            return and_(
                or_(m.Job.team_id.is_(None), m.Job.team_id.not_in(self.hidden_teams)), self._granted_jobs_condition()
            )
        return self._granted_jobs_condition()

    def _granted_jobs_condition(self):
        orgs = [o for (k, o), c in self.by_scope.items() if k == "organization" and VIEW in c]
        teams = [t for (k, t), c in self.by_scope.items() if k == "team" and VIEW in c]
        folders = set()
        for (k, f), c in self.by_scope.items():
            if k == "folder" and VIEW in c:
                folders |= subtree(self.folders, f)
        templates = [t for (k, t), c in self.by_scope.items() if k == "template" and VIEW in c]
        conditions = [
            m.Job.organization_id.in_(orgs),
            m.Job.team_id.in_(teams),
            m.Job.template_id.in_(templates),
            m.Job.template_id.in_(select(m.Template.id).where(m.Template.team_id.in_(teams))),
        ]
        # Syncs of projects the user can see: granted directly, or owned by an organization they're in.
        projects = [p for (k, p), c in self.by_scope.items() if k == "project" and VIEW in c]
        conditions.append(
            and_(
                m.Job.kind == "project_sync",
                m.Job.project_id.in_(
                    select(m.Project.id).where(
                        or_(
                            m.Project.id.in_(projects),
                            and_(m.Project.team_id.is_(None), m.Project.organization_id.in_(self.member_orgs)),
                        )
                    )
                ),
            )
        )
        # Syncs of inventories the user can see, likewise.
        inventories = [i for (k, i), c in self.by_scope.items() if k == "inventory" and VIEW in c]
        conditions.append(
            and_(
                m.Job.kind == "inventory_sync",
                m.Job.inventory_id.in_(
                    select(m.Inventory.id).where(
                        or_(
                            m.Inventory.id.in_(inventories),
                            and_(m.Inventory.team_id.is_(None), m.Inventory.organization_id.in_(self.member_orgs)),
                        )
                    )
                ),
            )
        )
        # The Library's imports for whoever sees the namespace (granted, or the organization's), and syncs of the
        # organization's remote sources.
        namespaces = [n for (k, n), c in self.by_scope.items() if k == "namespace" and VIEW in c]
        conditions.append(
            and_(
                m.Job.kind == "library_import",
                m.Job.library_namespace_id.in_(
                    select(m.LibraryNamespace.id).where(
                        or_(
                            m.LibraryNamespace.id.in_(namespaces),
                            and_(
                                m.LibraryNamespace.team_id.is_(None),
                                m.LibraryNamespace.organization_id.in_(self.member_orgs),
                            ),
                        )
                    )
                ),
            )
        )
        conditions.append(
            and_(
                m.Job.kind == "library_sync",
                m.Job.library_remote_source_id.in_(
                    select(m.LibraryRemoteSource.id).where(
                        m.LibraryRemoteSource.team_id.is_(None),
                        m.LibraryRemoteSource.organization_id.in_(self.member_orgs),
                    )
                ),
            )
        )
        if folders:
            conditions.append(m.Job.template_id.in_(select(m.Template.id).where(m.Template.folder_id.in_(folders))))
        hidden = self._hidden_templates()
        if hidden:  # a removal of view on the template hides its jobs, as job() does
            return and_(or_(*conditions), or_(m.Job.template_id.is_(None), m.Job.template_id.not_in(hidden)))
        return or_(*conditions)

    def _hidden_templates(self) -> list[uuid.UUID]:
        """The templates of the user's organizations they don't see because of a removal."""
        if self.system or not any(VIEW in gone for gone in self.removed.values()):
            return []
        templates = self.session.scalars(
            select(m.Template)
            .join(m.Team, m.Team.id == m.Template.team_id)
            .where(m.Team.organization_id.in_(self.member_orgs))
        )
        return [t.id for t in templates if VIEW not in self.template(t)]


def team_shares(session: Session) -> dict[tuple[str, uuid.UUID], set[uuid.UUID]]:
    """The teams each object is shared with: (kind, id) → team ids."""
    out: dict[tuple[str, uuid.UUID], set[uuid.UUID]] = defaultdict(set)
    for g in session.scalars(select(m.Grant).where(m.Grant.grantee_team_id.is_not(None))):
        if g.grantee_team_id is not None:
            out[g.scope].add(g.grantee_team_id)
    return out


class TeamAccess:
    """What a team's own runs may use (a schedule's, a template webhook's: they run for the team, no person's
    rights): what the team may refer to (owner_may_use), as use. Only owned() and template(), what launch_choices
    and use_ref ask."""

    def __init__(self, session: Session, team_id: uuid.UUID | None, organization_id: uuid.UUID) -> None:
        self.session, self.team_id, self.organization_id = session, team_id, organization_id
        self.shares = team_shares(session)

    def owned(self, kind: str, obj) -> frozenset[str]:
        """Use on what the team may refer to; the organization's other objects only seen (use_ref says why)."""
        if obj.organization_id != self.organization_id:
            return NONE
        usable = owner_may_use(self.team_id, obj.team_id, self.shares.get((kind, obj.id), set()))
        return MEMBER if usable else frozenset({VIEW})

    def template(self, t: m.Template) -> frozenset[str]:
        return frozenset({VIEW, RUN}) if t.team_id == self.team_id else NONE


def owner_may_use(owner_team: uuid.UUID | None, target_team: uuid.UUID | None, target_teams_shared: set) -> bool:
    """May an object owned by owner_team (None: the organization) refer to one owned by target_team (None: the
    organization) and shared with target_teams_shared?"""
    if target_team is None:
        return True
    return owner_team is not None and (owner_team == target_team or owner_team in target_teams_shared)


def subtree(folders: dict[uuid.UUID, m.Folder], id: uuid.UUID) -> set[uuid.UUID]:
    children: dict[uuid.UUID | None, list[uuid.UUID]] = defaultdict(list)
    for f in folders.values():
        children[f.parent_id].append(f.id)
    out, todo = set(), [id]
    while todo:
        cur = todo.pop()
        if cur not in out:
            out.add(cur)
            todo.extend(children[cur])
    return out


def need(caps: frozenset[str], cap: str, what: str) -> None:
    """404 if the thing can't be seen at all, 403 if it can but cap is missing."""
    if VIEW not in caps:
        raise HTTPException(status.HTTP_404_NOT_FOUND, f"{what} not found")
    if cap not in caps:
        raise HTTPException(status.HTTP_403_FORBIDDEN, f"not allowed: needs {cap} on the {what}")
