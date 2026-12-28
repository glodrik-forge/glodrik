# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""One play and one recap from several runs and the worker's own steps (steps.py)."""

from __future__ import annotations

import pytest

from glodrik_worker import projects, tags
from glodrik_worker.mask import Masker
from glodrik_worker.steps import Output

PLAY = {"playbook": "sync.yml", "playbook_uuid": "p", "play": "Sync project", "play_uuid": "q", "play_pattern": "x"}


def run(out: Output, ok: int, changed: int = 0) -> None:
    """What ansible-runner writes for a run, in short."""
    out({"event": "playbook_on_start", "counter": 1, "stdout": "", "event_data": {}})
    out({"event": "playbook_on_play_start", "counter": 2, "stdout": "PLAY", "event_data": {**PLAY, "name": "x"}})
    out({"event": "runner_on_ok", "counter": 3, "stdout": "ok", "event_data": {}})
    counts = {"ok": {"localhost": ok}, "changed": {"localhost": changed} if changed else {}}
    stats = {**counts, "processed": {"localhost": 1}, "artifact_data": {"revision": "abc"}}
    out({"event": "playbook_on_stats", "counter": 4, "stdout": "PLAY RECAP old", "event_data": stats})


def test_own_steps_come_before_the_recap():
    got: list[dict] = []
    out = Output(got.append, Masker(["s3cret"]))
    run(out, ok=5, changed=1)
    with out.task("Read it") as task:
        assert got[-1]["event"] == "playbook_on_task_start"  # shown while it runs
        task.lines = ["2 playbooks", "s3cret"]
    with out.task("List it") as task:
        task.failed, task.lines = True, ["no space"]
    out.close()
    out.close()
    assert [e["counter"] for e in got] == list(range(1, 9))
    start, ok, _, failed, recap = got[3:]
    assert start["stdout"].startswith("\r\nTASK [Read it] ***") and len(start["stdout"].strip()) == 79
    assert start["event_data"]["task_uuid"] == ok["event_data"]["task_uuid"]
    assert ok["event_data"]["play"] == PLAY["play"]
    assert ok["stdout"].startswith('ok: [localhost] => {\r\n    "msg": [\r\n        "2 playbooks",')
    assert ok["event_data"]["duration"] >= 0 and "s3cret" not in str(got)
    assert failed["event"] == "runner_on_failed" and failed["event_data"]["ignore_errors"] is True
    assert failed["stdout"].endswith("...ignoring")
    assert recap["stdout"].splitlines()[-1] == (
        "localhost                  : ok=7    changed=1    unreachable=0    failed=0    skipped=0    rescued=0"
        "    ignored=1   "
    )
    assert recap["event_data"]["ok"] == {"localhost": 7} and recap["event_data"]["artifact_data"]


def test_several_runs_are_one_play():
    got: list[dict] = []
    out = Output(got.append, Masker([]))
    run(out, ok=2)
    run(out, ok=3, changed=2)
    out.close()
    assert [e["event"].removeprefix("playbook_on_") for e in got] == [
        "start",
        "play_start",
        "runner_on_ok",
        "runner_on_ok",
        "stats",
    ]
    assert "ok=5    changed=2 " in got[-1]["stdout"]


def test_a_step_that_breaks_fails():
    got: list[dict] = []
    out = Output(got.append, Masker([]))
    run(out, ok=1)
    with pytest.raises(OSError, match="gone"), out.task("Send it"):
        raise OSError("gone")
    out.close()
    assert got[-2]["event"] == "runner_on_failed" and "ignore_errors" not in got[-2]["event_data"]
    assert " failed=1 " in got[-1]["stdout"] and "ok=1 " in got[-1]["stdout"]


def test_no_recap_without_a_run_that_ended():
    got: list[dict] = []
    out = Output(got.append, Masker([]))
    out({"event": "verbose", "counter": 1, "stdout": "broken"})
    out.close()
    assert [e["event"] for e in got] == ["verbose"]


def test_a_project_syncs_steps(tmp_path, monkeypatch):
    (tmp_path / "repo").mkdir()
    for name in ("a", "b", "c"):
        (tmp_path / "repo" / f"{name}.yml").write_text("- hosts: all\n  tasks: []\n")

    def add(books, *_):
        books[0]["tags"] = []
        books[1]["tags_error"] = "the role 'web' was not found"

    monkeypatch.setattr(tags, "add", add)
    got: list[dict] = []
    out = Output(got.append, Masker([]))
    run(out, ok=1)
    found = projects.read_content(out, tmp_path, 1000, False, "j1")
    assert [pb["path"] for pb in found["playbooks"]] == ["a.yml", "b.yml", "c.yml"]
    said = [e["event_data"]["res"]["msg"] for e in got if (e.get("event_data") or {}).get("res")]
    assert said == [
        ["3 playbooks", "0 roles", "0 collections"],
        ["Tags listed for 1 of 3 playbooks", "b.yml: the role 'web' was not found", "1 playbook not listed in time"],
    ]
