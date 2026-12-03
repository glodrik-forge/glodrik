# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The survey module on its own: the cases in survey_cases.json are shared with the browser's evaluator
(frontend/src/survey.test.ts), so both read conditions and answers the same way."""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from glodrik_api import survey

CASES = json.loads((Path(__file__).parent / "survey_cases.json").read_text())


@pytest.mark.parametrize("case", CASES["conditions"], ids=lambda c: c["when"])
def test_conditions(case):
    assert survey.truthy(survey.evaluate(survey.parse_condition(case["when"]), case["values"])) is case["result"]


@pytest.mark.parametrize("src", CASES["invalid_conditions"])
def test_invalid_conditions(src):
    with pytest.raises(survey.ConditionError):
        survey.parse_condition(src)


@pytest.mark.parametrize("group", CASES["answers"], ids=lambda g: g["name"])
def test_answers(group):
    spec = survey.check(group["survey"])
    for case in group["cases"]:
        if "problems" in case:
            with pytest.raises(survey.SurveyError) as e:
                survey.answer(spec, case["answers"])
            assert [p for p, _ in e.value.problems] == case["problems"], case
        else:
            assert survey.answer(spec, case["answers"]) == (case["values"], case["secrets"]), case


def problems(raw) -> dict[str, str]:
    with pytest.raises(survey.SurveyError) as e:
        survey.check(raw)
    return dict(e.value.problems)


def test_definition_problems_have_paths():
    p = problems(
        {
            "pages": [
                {
                    "title": "One",
                    "questions": [
                        {"variable": "platform", "type": "choice", "choices": ["aws", "aws"]},
                        {"variable": "pw", "type": "password", "default": "x"},
                        {"variable": "ansible_user"},
                        {"variable": "n", "type": "integer", "min": 5, "max": 1, "colour": "teal"},
                    ],
                },
                {"when": 'platfrom == "aws"', "questions": [{"variable": "x", "when": 'pw == "a"'}]},
                {
                    "questions": [
                        {"variable": "y", "type": "choice", "choices": ["a"], "default": "b"},
                        {"variable": "z", "pattern": "("},
                        {"variable": "1x"},
                        {"variable": "t", "type": "list"},
                    ]
                },
            ]
        }
    )
    assert "twice" in p["pages[0].questions[0].choices[1].value"]
    assert "default" in p["pages[0].questions[1].default"]
    assert "managed" in p["pages[0].questions[2].variable"]
    assert "less than min" in p["pages[0].questions[3].max"]
    assert p["pages[0].questions[3].colour"] == "unknown key"
    assert "platfrom" in p["pages[1].when"]
    assert "pw" in p["pages[1].questions[0].when"]  # secret answers can't steer the survey
    assert "choices" in p["pages[2].questions[0].default"]
    assert "regular expression" in p["pages[2].questions[1].pattern"]
    assert "variable name" in p["pages[2].questions[2].variable"]
    assert "one of" in p["pages[2].questions[3].type"]


def test_conditions_only_use_earlier_answers():
    p = problems({"questions": [{"variable": "a", "when": "b == 1"}, {"variable": "b", "type": "integer"}]})
    assert "earlier" in p["questions[0].when"]


def test_single_page_and_normal_form():
    spec = survey.check(
        {
            "questions": [
                {"variable": "env", "type": "choice", "choices": ["dev", {"value": "prod", "label": "Production"}]}
            ]
        }
    )
    q = spec["pages"][0]["questions"][0]
    assert spec["pages"][0]["title"] == "Page 1" and q["label"] == "env" and q["required"] is False
    assert q["choices"] == [
        {"value": "dev", "label": "dev", "when": None},
        {"value": "prod", "label": "Production", "when": None},
    ]
    assert survey.check(spec) == spec  # normalizing twice changes nothing
