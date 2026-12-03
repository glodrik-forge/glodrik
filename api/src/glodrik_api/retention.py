# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which commits workers keep (docs: design/projects.md, "Cleanup and retention").

Every sync keeps the commit it fetched with refs/glodrik/<commit> in the worker's clone, and so do content
commits (installed requirements) and submodules' commits. Without cleanup those refs grow forever, and
content commits, which nothing else references, keep every collection ever installed. Per git project,
workers keep:

- the project's commit, content commit and submodules';
- the latest successful sync of each branch (templates' branches included), however old;
- the commits of jobs that haven't finished, and of jobs that finished within the retention period.

Older commits may go: a relaunch of an old job with its own commit still works while the commit is in a
branch's history, which git keeps anyway; a content commit or a commit force-pushed away is gone.
Projects not listed (deleted, or local now) lose their clones on every worker.

A worker asks about a project while it holds the project's lock, so no sync of its own runs meanwhile; a
project whose sync the API still counts as pending or running (a sync may be done but not reported yet)
is skipped, so a sync's new commits are never dropped before the API knows them.
"""

from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import or_, select, true
from sqlalchemy.dialects.postgresql import distinct_on

from . import models as m


def _add(keep: set[str], revision: str | None, content: str | None, submodules) -> None:
    keep.update(c for c in (revision, content) if c)
    keep.update(sm["commit"] for sm in submodules or () if isinstance(sm, dict) and sm.get("commit"))


def keep_commits(
    session, retention_days: int, now: datetime | None = None, project_id: uuid.UUID | None = None
) -> dict[uuid.UUID, set[str]]:
    """Per git project (or just project_id), the commits to keep. With retention_days 0 every job's
    commits are kept; callers don't prune then."""
    now = now or datetime.now(UTC)
    keep: dict[uuid.UUID, set[str]] = {}
    projects = select(m.Project).where(m.Project.kind == "git")
    if project_id is not None:
        projects = projects.where(m.Project.id == project_id)
    for p in session.scalars(projects):
        keep[p.id] = set()
        _add(keep[p.id], p.revision, p.content_revision, p.submodules)
    if not keep:
        return keep
    cols = (m.Job.project_id, m.Job.project_revision, m.Job.project_content_revision, m.Job.project_submodules)
    latest = (
        select(*cols)
        .where(
            m.Job.kind == "project_sync",
            m.Job.status == "successful",
            m.Job.project_id.is_not(None),
            m.Job.project_revision.is_not(None),
        )
        .order_by(m.Job.project_id, m.Job.project_branch, m.Job.finished_at.desc())
        .ext(distinct_on(m.Job.project_id, m.Job.project_branch))
    )
    recent = or_(
        m.Job.status.in_(("pending", "running")),
        m.Job.finished_at >= now - timedelta(days=retention_days) if retention_days > 0 else true(),
    )
    used = select(*cols).where(m.Job.project_id.is_not(None), m.Job.project_revision.is_not(None), recent).distinct()
    if project_id is not None:
        latest, used = latest.where(m.Job.project_id == project_id), used.where(m.Job.project_id == project_id)
    for stmt in (latest, used):
        for pid, revision, content, submodules in session.execute(stmt):
            if pid in keep:
                _add(keep[pid], revision, content, submodules)
    return keep


def syncing(session, project_ids) -> set[uuid.UUID]:
    """Projects with a sync pending or running. A worker's sync is running until it reported its commits."""
    return set(
        session.scalars(
            select(m.Job.project_id)
            .where(
                m.Job.kind == "project_sync",
                m.Job.status.in_(("pending", "running")),
                m.Job.project_id.in_(list(project_ids)),
            )
            .distinct()
        )
    )
