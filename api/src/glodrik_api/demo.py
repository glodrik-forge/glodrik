# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Demo data, to see how Glodrik is set up: python -m glodrik_api demo-data [--remove].

Few objects, like AAP's: a machine credential, a git project, an inventory, and two templates that run its
playbooks on Ansible's implicit localhost (in the execution environment, no server needed): a hello, and a
pretend deployment with a survey whose page and choices depend on earlier answers. The credential, project
and inventory belong to the organization, the templates to a team of it. Loading syncs the project; loading
again leaves what's there. Removing deletes these objects with the demo templates' jobs and the demo
project's syncs, and nothing else; renamed ones stay. The credential's password is random: no demo playbook logs
in anywhere, but a machine credential needs one.
"""

from __future__ import annotations

import json
import re
import secrets
import uuid
from dataclasses import dataclass

from sqlalchemy import create_engine, delete, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from . import audit, survey
from . import models as m
from .settings import Settings

CREDENTIAL = "Demo Credential"
PROJECT = "Demo Project"
INVENTORY = "Demo Inventory"
TEMPLATE = "Demo Template"
DEPLOYMENT = "Demo Deployment"
REPOSITORY = "https://github.com/glodrik-forge/demo.git"
PLAYBOOK = "hello.yml"
REASON = "demo data"

# The deployment template's survey; the editor shows it as YAML (SURVEY_SOURCE, below).
SURVEY = {
    "pages": [
        {
            "title": "Release",
            "questions": [
                {
                    "variable": "app_version",
                    "label": "Version",
                    "required": True,
                    "default": "1.0.0",
                    "pattern": r"\d+\.\d+\.\d+",
                },
                {
                    "variable": "target_env",
                    "label": "Environment",
                    "type": "choice",
                    "required": True,
                    "default": "staging",
                    "choices": [
                        {"value": "development", "label": "Development"},
                        {"value": "staging", "label": "Staging"},
                        {"value": "production", "label": "Production"},
                    ],
                },
            ],
        },
        {
            "title": "Production",
            "when": 'target_env == "production"',
            "questions": [
                {"variable": "change_ticket", "label": "Change ticket", "required": True, "pattern": r"CHG\d{4,}"},
                {
                    "variable": "maintenance_window",
                    "label": "When",
                    "type": "choice",
                    "required": True,
                    "default": "now",
                    "choices": [
                        {"value": "now", "label": "Right away"},
                        {"value": "tonight", "label": "In tonight's maintenance window"},
                    ],
                },
            ],
        },
        {
            "title": "Rollout",
            "questions": [
                {
                    "variable": "rollout",
                    "label": "Rollout",
                    "type": "choice",
                    "required": True,
                    "default": "rolling",
                    "choices": [
                        {"value": "rolling", "label": "Rolling"},
                        {"value": "all_at_once", "label": "All at once", "when": 'target_env != "production"'},
                    ],
                },
                {
                    "variable": "batch_size",
                    "label": "Servers per batch",
                    "type": "integer",
                    "default": 2,
                    "min": 1,
                    "max": 10,
                    "when": 'rollout == "rolling"',
                },
                {
                    "variable": "smoke_tests",
                    "label": "Run smoke tests",
                    "type": "boolean",
                    "default": True,
                },
            ],
        },
    ]
}


def _scalar(v) -> str:
    """A YAML scalar: plain where that reads back as the same text, else quoted."""
    if isinstance(v, bool):
        return "true" if v else "false"
    if isinstance(v, int | float):
        return str(v)
    if re.fullmatch(r"[A-Za-z][\w .']*", v) and v.lower() not in ("yes", "no", "on", "off", "true", "false", "null"):
        return v
    return f"'{v}'" if "'" not in v else json.dumps(v)


def _yaml(obj: dict, indent: str = "") -> list[str]:
    """Block style, with choices as one flow mapping per line."""
    lines = []
    for k, v in obj.items():
        if not isinstance(v, list):
            lines.append(f"{indent}{k}: {_scalar(v)}")
            continue
        lines.append(f"{indent}{k}:")
        for item in v:
            if k == "choices":
                lines.append(f"{indent}  - {{ " + ", ".join(f"{a}: {_scalar(b)}" for a, b in item.items()) + " }")
            else:
                first, *rest = _yaml(item, indent + "    ")
                lines += [f"{indent}  - {first.lstrip()}", *rest]
    return lines


SURVEY_SOURCE = "\n".join(
    [
        '# The Production page shows only for production, "All at once" only outside it,',
        "# and the batch size only for a rolling deployment.",
        *_yaml(SURVEY),
        "",
    ]
)


@dataclass
class Place:
    organization: m.Organization
    team: m.Team


def _place(session: Session, organization: str, team: str) -> Place:
    org = session.scalars(select(m.Organization).where(m.Organization.name == organization)).first()
    if org is None:
        raise SystemExit(f"demo-data: no organization {organization!r} (--organization)")
    t = session.scalars(select(m.Team).where(m.Team.organization_id == org.id, m.Team.name == team)).first()
    if t is None:
        raise SystemExit(f"demo-data: organization {organization!r} has no team {team!r} (--team)")
    return Place(org, t)


def _owned(session: Session, model, org: m.Organization, name: str):
    """The organization's own object of that name (not a team's)."""
    return session.scalars(
        select(model).where(model.organization_id == org.id, model.team_id.is_(None), model.name == name)
    ).first()


def _template(session: Session, team: m.Team, name: str) -> m.Template | None:
    T = m.Template
    return session.scalars(select(T).where(T.team_id == team.id, T.folder_id.is_(None), T.name == name)).first()


def load(session: Session, settings: Settings, place: Place) -> list[str]:
    """Creates what's missing; returns what it created."""
    from .routes import _store_secrets, _sync_job  # the API's own sync job, which its dispatcher sends to a worker

    org, team, made = place.organization, place.team, []
    ee = session.scalars(
        select(m.ExecutionEnvironment).where(
            m.ExecutionEnvironment.organization_id == org.id, m.ExecutionEnvironment.built_in
        )
    ).first()
    if ee is None:
        raise SystemExit("demo-data: the organization has no built-in execution environment yet; start the API first")

    cred = _owned(session, m.Credential, org, CREDENTIAL)
    if cred is None:
        cred = m.Credential(
            id=uuid.uuid4(), organization_id=org.id, name=CREDENTIAL, kind="ssh", platform="unix", username="demo"
        )
        _store_secrets(cred, settings.secret_key, {"password": secrets.token_urlsafe()})
        session.add(cred)
        made.append(f"credential {CREDENTIAL}")
    elif not (cred.has_password or cred.has_ssh_private_key):  # 0.1.0's, which no job could use
        _store_secrets(cred, settings.secret_key, {"password": secrets.token_urlsafe()})
        made.append(f"password of the credential {CREDENTIAL}")

    project = _owned(session, m.Project, org, PROJECT)
    if project is None:
        project = m.Project(
            id=uuid.uuid4(),
            organization_id=org.id,
            name=PROJECT,
            kind="git",
            url=REPOSITORY,
            description="Glodrik's demo playbook",
        )
        session.add(project)
        session.flush()
        _sync_job(session, project, None, launched_by=REASON)
        made.append(f"project {PROJECT} (syncing)")

    inventory = _owned(session, m.Inventory, org, INVENTORY)
    if inventory is None:
        inventory = m.Inventory(id=uuid.uuid4(), organization_id=org.id, name=INVENTORY)
        session.add(inventory)
        made.append(f"inventory {INVENTORY}")

    session.flush()
    for name, playbook, extra in (
        (TEMPLATE, PLAYBOOK, {}),
        (DEPLOYMENT, "deploy.yml", {"survey": survey.check(SURVEY), "survey_source": SURVEY_SOURCE}),
    ):
        if _template(session, team, name) is None:
            session.add(
                m.Template(
                    id=uuid.uuid4(),
                    team_id=team.id,
                    name=name,
                    project_id=project.id,
                    playbook=playbook,
                    limit="all",
                    inventory_id=inventory.id,
                    credential_id=cred.id,
                    execution_environment_id=ee.id,
                    **extra,
                )
            )
            made.append(f"template {name} (team {team.name})")
    return made


def remove(session: Session, place: Place) -> list[str]:
    """Deletes the demo objects that are still there, with the demo templates' jobs and the project's syncs."""
    try:
        return _remove(session, place)
    except IntegrityError:
        session.rollback()
        raise SystemExit(
            "demo-data: something of your own still uses the demo data (such as a template with the Demo Project); "
            "change or delete it first. Nothing was removed."
        ) from None


def _remove(session: Session, place: Place) -> list[str]:
    org, gone = place.organization, []
    project = _owned(session, m.Project, org, PROJECT)
    for name in (TEMPLATE, DEPLOYMENT):
        if (template := _template(session, place.team, name)) is not None:
            session.execute(delete(m.Job).where(m.Job.template_id == template.id))
            session.delete(template)
            gone.append(f"template {name}")
    if project is not None:
        project.sync_job_id = None
        session.flush()
        session.execute(delete(m.Job).where(m.Job.kind == "project_sync", m.Job.project_id == project.id))
        session.delete(project)
        gone.append(f"project {PROJECT}")
    for model, name, what in ((m.Inventory, INVENTORY, "inventory"), (m.Credential, CREDENTIAL, "credential")):
        if (obj := _owned(session, model, org, name)) is not None:
            session.delete(obj)
            gone.append(f"{what} {name}")
    session.flush()
    return gone


def main(organization: str, team: str, removing: bool) -> None:
    settings = Settings.from_env()
    audit.install()
    engine = create_engine(settings.database_url)
    try:
        with Session(engine) as session:
            session.info["reason"] = REASON
            place = _place(session, organization, team)
            done = remove(session, place) if removing else load(session, settings, place)
            session.commit()
    finally:
        engine.dispose()
    verb = "removed" if removing else "created"
    print(
        "\n".join(f"{verb} {x}" for x in done)
        if done
        else f"nothing to do: the demo data is {'gone' if removing else 'there'}"
    )
