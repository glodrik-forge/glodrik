# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comparing two runs (compare.py): tasks matched by play and name, results per host, launch differences."""

from __future__ import annotations

from conftest import sign_in
from test_jobs import send_events, wait_for
from test_resources import api, setup  # noqa: F401 - fixtures
from test_summaries import EVENTS, ev, finish
from test_users import PASSWORD, make_user  # noqa: F401 - fixture

CMD, SVC = "ansible.builtin.command", "ansible.builtin.service"
# The second run: other task uuids; Restart now works on web2, "Only web1" is gone, a new task follows Install,
# Install took much longer on web1.
SECOND = [
    ev(1, "playbook_on_start"),
    ev(2, "playbook_on_play_start"),
    ev(3, "playbook_on_task_start", task="Install", uuid="v1"),
    ev(4, "runner_on_ok", "web1", "Install", "v1", CMD, at=0, took=20.0, res={"changed": True}),
    ev(5, "runner_on_ok", "web2", "Install", "v1", CMD, at=0, took=3.0, res={"changed": False}),
    ev(6, "playbook_on_task_start", task="Configure", uuid="v9"),
    ev(7, "runner_on_ok", "web2", "Configure", "v9", CMD, at=1, took=1.0, res={"changed": True}),
    ev(8, "playbook_on_task_start", task="Restart", uuid="v2"),
    ev(9, "runner_on_ok", "web2", "Restart", "v2", SVC, at=3, took=1.0, res={"changed": True}),
    ev(10, "runner_on_skipped", "web1", "Restart", "v2", SVC, at=3, took=0.0),
    {
        "counter": 11,
        "event": "playbook_on_stats",
        "stdout": "PLAY RECAP",
        "event_data": {
            "ok": {"web1": 1, "web2": 3},
            "changed": {"web1": 1, "web2": 2},
            "failures": {},
            "skipped": {"web1": 1},
            "dark": {},
            "ignored": {},
            "rescued": {},
            "processed": {},
        },
    },
]


def run_with(api, setup, client, worker, valkey_client, settings, events, extra_vars):
    job = api.post(f"/templates/{setup['template']['id']}/launch", {"extra_vars": extra_vars})
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], events)
    wait_for(lambda: len(api.get(f"/jobs/{job['id']}/events")) == len(events))
    finish(client, worker, job, len(events))
    return job


def test_compare(api, setup, client, worker, valkey_client, settings, make_user):
    a = run_with(api, setup, client, worker, valkey_client, settings, EVENTS, {"region": "eu", "size": 1})
    b = run_with(api, setup, client, worker, valkey_client, settings, SECOND, {"region": "us", "size": 1})
    assert api.get(f"/jobs/{b['id']}/previous") == {"id": a["id"], "number": a["number"]}

    got = api.get(f"/jobs/compare?a={a['id']}&b={b['id']}")
    assert [(t["task"], bool(t["a"]), bool(t["b"])) for t in got["tasks"]] == [
        ("Install", True, True),
        ("Configure", False, True),
        ("Restart", True, True),
        ("Only web1", True, False),
    ]
    hosts = [h["host"] for h in got["hosts"]]
    assert hosts == ["web1", "web2"]
    cells = {(got["tasks"][t]["task"], hosts[h]): (sa, da, sb, db) for t, h, sa, da, sb, db in got["cells"]}
    assert cells[("Install", "web1")] == ("changed", 2.0, "changed", 20.0)
    assert cells[("Restart", "web2")] == ("failed", 1.0, "changed", 1.0)
    assert cells[("Configure", "web2")] == (None, None, "changed", 1.0)
    assert cells[("Only web1", "web1")] == ("ok", 0.5, None, None)
    assert {d["field"]: (d["a"], d["b"]) for d in got["differences"]} == {"extra_vars.region": ("eu", "us")}
    assert got["hosts"][1]["a"]["failed"] == 1 and got["hosts"][1]["b"]["failed"] == 0

    # One task's output, by the uuid compare names.
    restart_b = got["tasks"][2]["b"]
    assert [e["counter"] for e in api.get(f"/jobs/{b['id']}/events?host=web2&task_uuid={restart_b}")] == [
        1,
        2,
        8,
        9,
        11,
    ]

    # Both runs must be visible.
    user = make_user()
    headers = sign_in(client, user["username"], PASSWORD)
    assert client.get(f"/api/jobs/compare?a={a['id']}&b={b['id']}", headers=headers).status_code == 404
