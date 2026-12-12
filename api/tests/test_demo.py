# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The demo data (demo.py): loaded once, removed with what it ran, refused while something else uses it."""

from __future__ import annotations

import uuid

import pytest

from glodrik_api import demo, environments, survey
from glodrik_api import models as m
from test_resources import api, uid  # noqa: F401 - a fixture


def _run(client, organization: str, removing: bool = False) -> list[str]:
    state = client.app.state
    with state.sessions() as session:
        session.info["reason"] = demo.REASON
        place = demo._place(session, organization, "Ops")
        done = demo.remove(session, place) if removing else demo.load(session, state.settings, place)
        session.commit()
    return done


@pytest.fixture
def org(api, client):  # noqa: F811 - the fixture
    o = api.post("/organizations", {"name": f"Demo {uid()}"})
    api.post("/teams", {"organization_id": o["id"], "name": "Ops"})
    with client.app.state.sessions() as session:
        environments.ensure_built_in(session, "localhost/glodrik-ee:1", uuid.UUID(o["id"]))
        session.commit()
    return o


def test_load_and_remove(api, client, org):  # noqa: F811 - the fixture
    made = _run(client, org["name"])
    assert len(made) == 5 and made[1] == "project Demo Project (syncing)"
    assert _run(client, org["name"]) == []  # loading again leaves what's there

    (t,) = [t for t in api.get(f"/templates?organization={org['id']}") if t["name"] == demo.TEMPLATE]
    assert t["playbook"] == "hello.yml"
    (d,) = [t for t in api.get(f"/templates?organization={org['id']}") if t["name"] == demo.DEPLOYMENT]
    d = api.get(f"/templates/{d['id']}")
    assert d["playbook"] == "deploy.yml" and d["survey_source"] == demo.SURVEY_SOURCE
    assert [p["title"] for p in d["survey"]["pages"]] == ["Release", "Production", "Rollout"]
    (p,) = [p for p in api.get(f"/projects?organization={org['id']}") if p["name"] == demo.PROJECT]
    assert (p["url"], p["team_id"], p["sync_status"]) == (demo.REPOSITORY, None, "pending")
    log = api.get(f"/audit?organization={org['id']}&action=project.created")["items"]
    assert log and log[0]["actor_name"] == "demo data"

    gone = _run(client, org["name"], removing=True)
    assert [g.split()[0] for g in gone] == ["template", "template", "project", "inventory", "credential"]
    with client.app.state.sessions() as session:
        assert session.query(m.Job).filter_by(project_id=uuid.UUID(p["id"])).count() == 0
    assert _run(client, org["name"], removing=True) == []


def test_remove_refused_while_used(api, client, org):  # noqa: F811 - the fixture
    _run(client, org["name"])
    (p,) = [p for p in api.get(f"/projects?organization={org['id']}") if p["name"] == demo.PROJECT]
    (i,) = [i for i in api.get(f"/inventories?organization={org['id']}") if i["name"] == demo.INVENTORY]
    (t,) = [t for t in api.get(f"/templates?organization={org['id']}") if t["name"] == demo.TEMPLATE]
    mine = api.post(
        "/templates",
        {
            "name": "Mine",
            "team_id": t["team_id"],
            "project_id": p["id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": i["id"],
            "execution_environment_id": t["execution_environment_id"],
        },
    )
    with pytest.raises(SystemExit, match="still uses the demo data"):
        _run(client, org["name"], removing=True)
    assert api.get(f"/templates/{t['id']}")["name"] == demo.TEMPLATE  # nothing was removed
    api.delete(f"/templates/{mine['id']}")
    assert len(_run(client, org["name"], removing=True)) == 5


def test_deployment_survey():
    """The Production page and "All at once" depend on the environment, the batch size on the rollout."""
    spec = survey.check(demo.SURVEY)
    values, _ = survey.answer(spec, {})
    assert values == {
        "app_version": "1.0.0",
        "target_env": "staging",
        "rollout": "rolling",
        "batch_size": 2,
        "smoke_tests": True,
    }
    values, _ = survey.answer(spec, {"target_env": "development", "rollout": "all_at_once"})
    assert "batch_size" not in values and "change_ticket" not in values
    production = {"target_env": "production", "change_ticket": "CHG0012345"}
    assert survey.answer(spec, production)[0]["maintenance_window"] == "now"
    for answers, problem in (
        ({"target_env": "production"}, "change_ticket: required"),
        ({**production, "change_ticket": "CHG1"}, "change_ticket: doesn't match"),
        ({**production, "rollout": "all_at_once"}, "rollout: not one of the choices"),
    ):
        with pytest.raises(survey.SurveyError, match=problem):
            survey.answer(spec, answers)
