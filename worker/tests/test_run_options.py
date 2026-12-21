# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A playbook job's run options (tags, check and diff mode, verbosity, forks, start at task, force handlers, become):
read from the spec and passed to ansible-playbook through ansible-runner's env/cmdline."""

from __future__ import annotations

import shlex

import pytest
from test_spec_and_jobdir import project, spec

from glodrik_worker import jobdir
from glodrik_worker.spec import RunOptions, SpecError

ALL = {
    "job_tags": "web,db",
    "skip_tags": "slow",
    "check_mode": True,
    "diff_mode": True,
    "verbosity": 3,
    "forks": 20,
    "start_at_task": "Install the web server's packages",
    "force_handlers": True,
    "become": True,
}


def with_options(tmp_path, options, **more):
    return spec(lambda d: d.update(project_dir=str(project(tmp_path)), options=options, **more))


def test_without_options_ansible_keeps_its_defaults(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    assert s.options == RunOptions() and s.options.args() == []
    (tmp_path / "empty").mkdir()
    assert with_options(tmp_path / "empty", {}).options == RunOptions()


def test_options_become_ansible_playbook_arguments(tmp_path):
    s = with_options(tmp_path, ALL)
    assert s.options.args() == [
        "--tags",
        "web,db",
        "--skip-tags",
        "slow",
        "--check",
        "--diff",
        "-vvv",
        "--forks",
        "20",
        "--start-at-task",
        "Install the web server's packages",
        "--force-handlers",
        "--become",
    ]


def test_options_go_into_the_runners_cmdline_after_the_vaults(tmp_path):
    vaults = [{"id": "prod", "password": "pw-prod-123"}]
    s = with_options(tmp_path, {"job_tags": "web", "start_at_task": "Say 'hi'; rm -rf /"}, vaults=vaults)
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    # ansible-runner splits it as a shell would: a task name stays one argument, whatever it contains.
    assert shlex.split((out / "env/cmdline").read_text()) == [
        "--vault-id",
        "prod@/runner/vault/0",
        "--tags",
        "web",
        "--start-at-task",
        "Say 'hi'; rm -rf /",
    ]


def test_options_alone_write_a_cmdline(tmp_path):
    out = tmp_path / "ee"
    jobdir.render_ee(with_options(tmp_path, {"check_mode": True}), out)
    assert (out / "env/cmdline").read_text() == "--check"


@pytest.mark.parametrize(
    "options",
    [
        [],
        None,
        {"tags": "web"},
        {"job_tags": 1},
        {"job_tags": "a\nb"},
        {"start_at_task": "a\x00b"},
        {"check_mode": "yes"},
        {"verbosity": 6},
        {"verbosity": True},
        {"forks": -1},
        {"forks": 1001},
    ],
)
def test_bad_options(tmp_path, options):
    with pytest.raises(SpecError, match="options"):
        with_options(tmp_path, options)
