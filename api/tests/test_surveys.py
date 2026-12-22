# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Surveys on templates, launches with answers, secret answers and relaunches."""

from __future__ import annotations

import pytest

from test_access import world  # noqa: F401 - fixture
from test_resources import api, setup  # noqa: F401 - fixtures

SURVEY = {
    "pages": [
        {
            "title": "Platform",
            "questions": [{"variable": "platform", "type": "choice", "required": True, "choices": ["aws", "vmware"]}],
        },
        {
            "title": "AWS",
            "when": 'platform == "aws"',
            "questions": [
                {
                    "variable": "region",
                    "type": "choice",
                    "default": "eu-central-1",
                    "choices": ["eu-central-1", "us-east-1"],
                }
            ],
        },
        {"title": "VMware", "when": 'platform == "vmware"', "questions": [{"variable": "datastore", "required": True}]},
        {"title": "Access", "questions": [{"variable": "root_password", "type": "password", "min": 8}]},
    ]
}
SOURCE = "pages:\n  - title: Platform  # the YAML the form made it from\n"


@pytest.fixture
def template(api, setup):
    t = setup["template"]["id"]
    api.patch(f"/templates/{t}", {"extra_vars": {"keep": 1, "platform": "template"}})
    return api.patch(f"/templates/{t}", {"survey": SURVEY, "survey_source": SOURCE})


def test_check_gives_the_normal_form_or_the_problems(api):
    out = api.post("/surveys/check", {"survey": {"questions": [{"variable": "env"}]}}, expect=200)
    assert out["problems"] == [] and out["survey"]["pages"][0]["questions"][0]["type"] == "text"
    out = api.post(
        "/surveys/check", {"survey": {"pages": [{"when": "x ==", "questions": [{"variable": "1"}]}]}}, expect=200
    )
    assert out["survey"] is None
    assert {p["path"] for p in out["problems"]} == {"pages[0].when", "pages[0].questions[0].variable"}


def test_template_keeps_the_survey_and_its_source(api, template):
    assert template["survey"]["pages"][1]["when"] == 'platform == "aws"'
    assert template["survey"]["pages"][0]["questions"][0]["choices"][0] == {
        "value": "aws",
        "label": "aws",
        "when": None,
    }
    assert template["survey_source"] == SOURCE
    # Invalid surveys aren't saved; a survey set without its YAML drops the old YAML.
    api.patch(f"/templates/{template['id']}", {"survey": {"pages": []}}, expect=422)
    t = api.patch(f"/templates/{template['id']}", {"survey": {"questions": [{"variable": "a"}]}})
    assert t["survey_source"] is None
    t = api.patch(f"/templates/{template['id']}", {"survey": None})
    assert t["survey"] is None and t["survey_source"] is None
    api.patch(f"/templates/{template['id']}", {"survey_source": "x: 1"}, expect=422)


def test_launch_with_answers(api, template):
    t = template["id"]
    job = api.post(
        f"/templates/{t}/launch", {"survey": {"platform": "aws", "datastore": "ignored", "root_password": "s3cret-pw"}}
    )
    # Answers win over the template's variables; hidden questions' answers are dropped; secrets apart.
    assert job["extra_vars"] == {"keep": 1, "platform": "aws", "region": "eu-central-1"}
    assert job["secret_var_names"] == ["root_password"]
    assert "s3cret-pw" not in str(api.get(f"/jobs/{job['id']}"))
    assert "s3cret-pw" not in str(api.get(f"/templates/{t}/history"))

    api.post(f"/templates/{t}/launch", {"survey": {"platform": "vmware"}}, expect=422)  # datastore required
    api.post(f"/templates/{t}/launch", {"survey": {"platform": "aws", "root_password": "short"}}, expect=422)
    # Without a secret answer the variable is unset, not the template's.
    job = api.post(f"/templates/{t}/launch", {"survey": {"platform": "vmware", "datastore": "ds1"}})
    assert job["extra_vars"] == {"keep": 1, "platform": "vmware", "datastore": "ds1"} and job["secret_var_names"] == []


def test_the_worker_gets_secret_answers_and_relaunch_keeps_them(api, template, client, worker):
    job = api.post(f"/templates/{template['id']}/launch", {"survey": {"platform": "aws", "root_password": "s3cret-pw"}})
    again = api.post(f"/jobs/{job['id']}/relaunch", {})
    assert again["extra_vars"] == job["extra_vars"] and again["secret_var_names"] == ["root_password"]
    for j in (job, again):
        spec = client.get(f"/api/internal/jobs/{j['id']}/spec", headers=worker).json()
        assert spec["secret_vars"] == {"root_password": "s3cret-pw"}
        assert "root_password" not in spec["extra_vars"]


def test_no_survey_no_answers(api, setup):
    api.patch(f"/templates/{setup['template']['id']}", {"survey": None})
    api.post(f"/templates/{setup['template']['id']}/launch", {"survey": {"a": 1}}, expect=422)


def test_extra_vars_at_launch_need_the_prompt_even_with_a_survey(world, api):
    t = world["t_top"]
    api.patch(f"/templates/{t}", {"survey": {"questions": [{"variable": "env", "type": "choice", "choices": ["dev"]}]}})
    op, rw = world["as"]["op"], world["as"]["rw"]
    assert op("POST", f"/templates/{t}/launch", {"survey": {"env": "dev"}})[0] == 201
    code, body = rw("POST", f"/templates/{t}/launch", {"survey": {"env": "dev"}, "extra_vars": {"x": 1}})
    assert code == 422 and body["detail"] == "extra_vars: the template doesn't prompt for them"
    api.patch(f"/templates/{t}", {"prompts": ["extra_vars"]})
    code, job = op("POST", f"/templates/{t}/launch", {"survey": {"env": "dev"}, "extra_vars": {"env": "prod", "x": 1}})
    assert code == 201 and job["extra_vars"] == {"x": 1, "env": "dev"}  # the survey's answers win


def test_password_defaults(api, template, client, worker):
    t = template["id"]
    path = f"/templates/{t}/survey/password-defaults"
    api.patch(path, {"defaults": {"platform": "x"}}, expect=422)  # only password questions
    api.patch(path, {"defaults": {"root_password": "short"}}, expect=422)  # checked as an answer: min 8
    api.patch(path, {"defaults": {"root_password": ""}}, expect=422)
    assert api.patch(path, {"defaults": {"root_password": "default-pw"}}, expect=200) == {"names": ["root_password"]}
    assert api.get(f"/templates/{t}")["survey_password_defaults"] == ["root_password"]
    assert "default-pw" not in str(api.get(f"/templates/{t}")) + str(api.get(f"/templates/{t}/history"))

    # Left out or empty, the question gets its default; an answer wins.
    for answers in ({"platform": "aws"}, {"platform": "aws", "root_password": ""}):
        job = api.post(f"/templates/{t}/launch", {"survey": answers})
        assert job["secret_var_names"] == ["root_password"]
        spec = client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()
        assert spec["secret_vars"] == {"root_password": "default-pw"}
    job = api.post(f"/templates/{t}/launch", {"survey": {"platform": "aws", "root_password": "own-pw-1"}})
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["secret_vars"] == {
        "root_password": "own-pw-1"
    }

    # A copy has it; a survey without the question drops it; null removes it.
    copy = api.post(f"/templates/{t}/copy", {"name": "Survey copy"})
    assert copy["survey_password_defaults"] == ["root_password"]
    job = api.post(f"/templates/{copy['id']}/launch", {"survey": {"platform": "aws"}})
    assert client.get(f"/api/internal/jobs/{job['id']}/spec", headers=worker).json()["secret_vars"] == {
        "root_password": "default-pw"
    }
    assert api.patch(f"/templates/{copy['id']}/survey/password-defaults", {"defaults": {"root_password": None}}) == {
        "names": []
    }
    changed = {"pages": [p for p in SURVEY["pages"] if p["title"] != "Access"]}
    assert api.patch(f"/templates/{t}", {"survey": changed})["survey_password_defaults"] == []
    # The survey itself still can't hold one.
    api.patch(
        f"/templates/{t}",
        {"survey": {"questions": [{"variable": "pw", "type": "password", "default": "x"}]}},
        expect=422,
    )


def test_survey_off(api, template):
    t = template["id"]
    off = api.patch(f"/templates/{t}", {"survey_enabled": False})
    assert off["survey_enabled"] is False and off["survey"] == template["survey"]  # kept as it is
    job = api.post(f"/templates/{t}/launch", {})  # platform is required, but not asked
    assert job["extra_vars"] == {"keep": 1, "platform": "template"} and job["secret_var_names"] == []
    code = api.post(f"/templates/{t}/launch", {"survey": {"platform": "aws"}}, expect=422)
    assert code["detail"] == "survey: the template's survey is off"
    api.patch(f"/templates/{t}", {"survey_enabled": None}, expect=422)
    assert api.patch(f"/templates/{t}", {"survey_enabled": True})["survey_enabled"] is True
    api.post(f"/templates/{t}/launch", {}, expect=422)  # asked again: platform is required
