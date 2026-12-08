# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Search anything (docs: design/search.md): one endpoint behind the UI's search dialog (Ctrl/Cmd+K).

GET /api/search?q=…&organization=… finds templates, projects, inventories, hosts, credentials, execution environments,
the Library's namespaces, collections and roles, and jobs the user can see, by name and a few more fields each,
case-insensitive, anywhere in the text. Per kind: the best few hits (exact name, then names starting with q, then the
rest, by name; jobs newest first) and how many there are in all. offset and kind page through one kind (the dialog's
"Show more"). Visibility is the lists' (access.py): nothing the user couldn't open shows up, and a kind without hits
is left out.
"""

from __future__ import annotations

import re
import uuid
from typing import Annotated, Literal

from fastapi import APIRouter, Query
from sqlalchemy import ColumnElement, func, or_, select

from . import models as m
from . import schemas as s
from .app import AccessDep, SessionDep, SignedIn

router = APIRouter(prefix="/api")
user = APIRouter(dependencies=[SignedIn])

MIN_LENGTH = 2  # shorter queries only find jobs by number
JOB_NUMBER = re.compile(r"^#?(\d{1,18})$")
SYNCS = {
    "project_sync": "Project sync",
    "inventory_sync": "Inventory sync",
    "library_import": "Library import",
    "library_sync": "Library sync",
}
Kind = Literal[
    "template",
    "project",
    "inventory",
    "host",
    "credential",
    "execution_environment",
    "namespace",
    "collection",
    "role",
    "job",
]


def rank(name: str, q: str) -> tuple[int, str]:
    """Exact name first, then names starting with q, then the rest; by name within each."""
    n, k = name.casefold(), q.casefold()
    return (0 if n == k else 1 if n.startswith(k) else 2, n)


def hits_of(kind: str, found: list[tuple[str, s.SearchHit]], q: str, limit: int, offset: int) -> s.SearchGroup | None:
    if not found:
        return None
    found.sort(key=lambda x: (*rank(x[0], q), x[1].id))
    return s.SearchGroup(kind=kind, total=len(found), hits=[h for _, h in found[offset : offset + limit]])


def matches(q: str, *values: str | None) -> bool:
    k = q.casefold()
    return any(v and k in v.casefold() for v in values)


@user.get("/search", response_model=s.SearchOut)
def search(
    session: SessionDep,
    acc: AccessDep,
    q: Annotated[str, Query(max_length=200)],
    organization: uuid.UUID | None = None,
    limit: Annotated[int, Query(ge=1, le=20)] = 5,
    offset: Annotated[int, Query(ge=0)] = 0,
    kind: Kind | None = None,
):
    """What the user can see matching q: templates (name, playbook), projects (name, URL, path, branch),
    inventories (name, description), hosts (name, address), credentials (name, username, URL), execution
    environments (name, image) and jobs (#number, or the template's or project's name). organization: only its
    things. Per kind, skip offset hits, then return up to limit hits and the total. kind: only that kind (the
    dialog's "Show more")."""
    from .routes import _folders, _list_owned, _owned_filter, _path, _templates_in, contains

    q = q.strip()
    number = JOB_NUMBER.match(q)
    groups: list[s.SearchGroup] = []
    if len(q) < MIN_LENGTH and not number:
        return s.SearchOut(q=q, groups=groups)
    names = dict(session.execute(select(m.Team.id, m.Team.name)).all())
    orgs = dict(session.execute(select(m.Organization.id, m.Organization.name)).all())

    def owner(obj) -> str:
        return names.get(obj.team_id, "") if obj.team_id else orgs.get(obj.organization_id, "")

    def want(k: str) -> bool:
        return kind is None or kind == k

    def add(k: str, found: list[tuple[str, s.SearchHit]]) -> None:
        if g := hits_of(k, found, q, limit, offset):
            groups.append(g)

    if len(q) >= MIN_LENGTH:
        if want("template"):  # the list's own search (name or playbook), with the same visibility
            folders = _folders(session)
            add(
                "template",
                [
                    (
                        t.name,
                        s.SearchHit(
                            id=t.id,
                            name=t.name,
                            detail=" / ".join([names.get(t.team_id, ""), *_path(folders, t.folder_id)])
                            + f" · {t.playbook}",
                        ),
                    )
                    for t in _templates_in(session, acc, None, False, q, organization, None, None)
                ],
            )

        if want("project"):
            add(
                "project",
                [
                    (
                        p.name,
                        s.SearchHit(id=p.id, name=p.name, detail=" · ".join(filter(None, (owner(p), p.url or p.path)))),
                    )
                    for p in _list_owned(session, acc, "project", organization, None)
                    if matches(q, p.name, p.url, p.path, p.branch)
                ],
            )

        inventories = (
            _list_owned(session, acc, "inventory", organization, None) if want("inventory") or want("host") else []
        )
        if want("inventory"):
            add(
                "inventory",
                [
                    (i.name, s.SearchHit(id=i.id, name=i.name, detail=owner(i)))
                    for i in inventories
                    if matches(q, i.name, i.description)
                ],
            )

        # Hosts of the inventories the user can see, matched in the database (there may be many).
        by_id = {i.id: i for i in inventories}
        if want("host") and by_id:
            like = contains(q)
            cond = m.Host.inventory_id.in_(by_id) & (
                m.Host.name.ilike(like, escape="\\") | m.Host.address.ilike(like, escape="\\")
            )
            total = session.scalar(select(func.count()).select_from(m.Host).where(cond)) or 0
            if total:
                k = q.casefold()
                order = (
                    func.lower(m.Host.name) != k,
                    ~func.lower(m.Host.name).startswith(k, autoescape=True),
                    func.lower(m.Host.name),
                    m.Host.id,
                )
                rows = session.scalars(select(m.Host).where(cond).order_by(*order).offset(offset).limit(limit))
                groups.append(
                    s.SearchGroup(
                        kind="host",
                        total=total,
                        hits=[
                            s.SearchHit(
                                id=h.id,
                                name=h.name,
                                parent_id=h.inventory_id,
                                detail=by_id[h.inventory_id].name + (f" · {h.address}" if h.address != h.name else ""),
                            )
                            for h in rows
                        ],
                    )
                )

        if want("credential"):
            add(
                "credential",
                [
                    (c.name, s.SearchHit(id=c.id, name=c.name, type=c.kind, detail=owner(c)))
                    for c in _list_owned(session, acc, "credential", organization, None)
                    if matches(q, c.name, c.username, c.url)
                ],
            )

        if want("execution_environment"):
            add(
                "execution_environment",
                [
                    (e.name, s.SearchHit(id=e.id, name=e.name, detail=f"{owner(e)} · {e.image}"))
                    for e in _list_owned(session, acc, "execution_environment", organization, None)
                    if matches(q, e.name, e.image)
                ],
            )

        # The Library (docs: design/library.md): namespaces by name and description, collections and roles as the
        # lists' search finds them (names, description, tags, the latest version's modules and plugins).
        if want("namespace"):
            add(
                "namespace",
                [
                    (n.name, s.SearchHit(id=n.id, name=n.name, detail=owner(n)))
                    for n in _list_owned(session, acc, "namespace", organization, None)
                    if matches(q, n.name, n.description)
                ],
            )
        library_kinds: tuple[Literal["collection", "role"], ...] = ("collection", "role")
        for content in library_kinds:
            if want(content):
                from .library import list_collections

                add(
                    content,
                    [
                        (
                            f"{c['namespace']}.{c['name']}",
                            s.SearchHit(
                                id=c["id"],
                                name=f"{c['namespace']}.{c['name']}",
                                detail=" · ".join(filter(None, (c["latest_version"], c["description"][:80]))),
                            ),
                        )
                        for c in list_collections(session, acc, organization, None, None, q, content)
                    ],
                )

    # Jobs: by number, or by the template's (a sync's: the project's) name; newest first.
    if not want("job"):
        return s.SearchOut(q=q, groups=groups)
    J = m.Job
    conds: list[ColumnElement[bool]] = []
    if number:
        conds.append(J.number == int(number.group(1)))
    if len(q) >= MIN_LENGTH:
        conds.append(J.template_name.ilike(contains(q), escape="\\"))
    stmt = _owned_filter(select(J), J, organization, None).where(or_(*conds), acc.job_condition())
    total = session.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    if total:
        first = (J.number != int(number.group(1)),) if number else ()
        jobs = session.scalars(stmt.order_by(*first, J.created_at.desc(), J.id).offset(offset).limit(limit))
        groups.append(
            s.SearchGroup(
                kind="job",
                total=total,
                hits=[
                    s.SearchHit(
                        id=j.id,
                        name=j.template_name,
                        number=j.number,
                        type=j.status,
                        time=j.created_at,
                        detail=SYNCS.get(j.kind, j.playbook),
                    )
                    for j in jobs
                ],
            )
        )
    return s.SearchOut(q=q, groups=groups)


router.include_router(user)
