# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Run commands: a module (ping, setup, command or shell) on an inventory's hosts.

Not AAP's ad hoc commands but a template that comes with Glodrik: every team has one (Template.built_in
"run_commands"), made with the team and at the API's start for teams from before. Its project is the organization's
built-in one (kind "built_in": the playbook comes with the worker, glodrik_worker/built_in/), and its project,
playbook, name and survey can't be changed; inventory and limit are always prompted. Everything else (credentials,
execution environment, run options, more prompts, schedules, notifications, grants) is the team's to set, as for
any template. It can't be copied or deleted, and the built-in project can't be changed, synced, copied, deleted or
used by other templates.

Running it needs run on it, as for any template, and run or use on the inventory the launch chooses.
"""

from __future__ import annotations

import uuid

from fastapi import HTTPException, status
from sqlalchemy import func, select

from . import models as m
from . import survey as survey_mod

RUN_COMMANDS = "run_commands"
UPDATE = "update_glodrik"  # updates.py's, one for the installation
NAME = "Run commands"
PLAYBOOK = "run_commands.yml"
PROJECT_NAME = "Glodrik built-in"
PROJECT_DESCRIPTION = "Playbooks for pre-defined templates"
# What the API refuses to change on a built-in template; prompts may grow but keep these.
LOCKED = ("name", "project_id", "playbook", "branch", "team_id", "survey", "survey_source", "survey_enabled")
PROMPTS = ("inventory", "limit")
# On the update template also its inventory (Glodrik's machines) and its prompts.
LOCKED_UPDATE = (*LOCKED, "inventory_id", "prompts")
MODULES = ("ping", "setup", "command", "shell")
SURVEY: dict = {
    "pages": [
        {
            "title": "Command",
            "questions": [
                {
                    "variable": "run_module",
                    "label": "Module",
                    "type": "choice",
                    "required": True,
                    "default": "command",
                    "choices": [{"value": module, "label": module} for module in MODULES],
                },
                {
                    "variable": "run_arguments",
                    "label": "Command",
                    "type": "text",
                    "required": True,
                    "when": 'run_module in ["command", "shell"]',
                },
                {
                    "variable": "run_filter",
                    "label": "Facts",
                    "help": "Names or patterns, separated by commas; empty for all.",
                    "type": "text",
                    "when": 'run_module == "setup"',
                },
            ],
        }
    ]
}


def free_name(taken: set[str], name: str) -> str:
    out, n = name, 2
    while out in taken:
        out, n = f"{name} {n}", n + 1
    return out


def ensure_project(session, organization_id: uuid.UUID) -> m.Project:
    """The organization's built-in project, made if missing."""
    P = m.Project
    project = session.scalars(select(P).where(P.organization_id == organization_id, P.kind == "built_in")).first()
    if project is None:
        taken = set(session.scalars(select(P.name).where(P.organization_id == organization_id, P.team_id.is_(None))))
        project = P(
            id=uuid.uuid4(),
            organization_id=organization_id,
            name=free_name(taken, PROJECT_NAME),
            description=PROJECT_DESCRIPTION,
            kind="built_in",
            playbooks=[PLAYBOOK],
        )
        session.add(project)
        session.flush()
    project.description = PROJECT_DESCRIPTION  # can't be edited: kept as it is now
    return project


def ensure_team(session, team: m.Team) -> None:
    """The team's Run commands template, made if missing, at the team's top level."""
    T = m.Template
    if team.system:
        return
    if session.scalars(select(T.id).where(T.team_id == team.id, T.built_in == RUN_COMMANDS)).first():
        return
    project = ensure_project(session, team.organization_id)
    taken = set(session.scalars(select(T.name).where(T.team_id == team.id, T.folder_id.is_(None))))
    session.add(
        T(
            id=uuid.uuid4(),
            team_id=team.id,
            name=free_name(taken, NAME),
            description="Run ping, setup, command or shell on hosts.",
            project_id=project.id,
            playbook=PLAYBOOK,
            built_in=RUN_COMMANDS,
            limit="all",
            prompts=list(PROMPTS),
            survey=survey_mod.check(SURVEY),
        )
    )
    session.flush()


def ensure_all(sessions) -> None:
    """At the API's start, for teams from before. One instance at a time: several may start together."""
    with sessions() as session:
        session.execute(select(func.pg_advisory_xact_lock(func.hashtext("glodrik.run_commands"))))
        for organization_id in session.scalars(select(m.Organization.id)).all():
            ensure_project(session, organization_id)
        for team in session.scalars(select(m.Team)).all():
            ensure_team(session, team)
        session.commit()


def check_change(t: m.Template, before: dict) -> None:
    """Refuses a change of a built-in template's locked fields (before: their values before it), and prompts without
    the inventory and the limit."""
    if t.built_in is None:
        return
    if changed := [f for f in (LOCKED_UPDATE if t.built_in == UPDATE else LOCKED) if getattr(t, f) != before[f]]:
        raise HTTPException(
            status.HTTP_409_CONFLICT, f"{', '.join(changed)}: can't be changed on a pre-defined template"
        )
    if t.built_in == UPDATE:
        return
    if missing := [p for p in PROMPTS if p not in t.prompts]:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_CONTENT, f"prompts: {NAME} always prompts for {' and '.join(missing)}"
        )


def unchangeable(obj: m.Template | m.Project, what: str) -> None:
    """Refuses copying, deleting (and for the project changing or syncing) what comes with Glodrik."""
    if getattr(obj, "built_in", None) is not None or getattr(obj, "kind", None) == "built_in":
        what_it_is = "a pre-defined template" if isinstance(obj, m.Template) else "the project of pre-defined templates"
        raise HTTPException(status.HTTP_409_CONFLICT, f"{what_it_is} can't be {what}")
