# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The hosts a test run can't reach (hostcheck.py), and saying so at the top of the output."""

from __future__ import annotations

import json
import threading
import time

from test_spec_and_jobdir import spec

from glodrik_worker import hostcheck
from glodrik_worker.mask import Masker
from glodrik_worker.runner import EventFollower


def status(shared, **hosts):
    (shared / "err").mkdir(exist_ok=True)
    (shared / "status.json").write_text(json.dumps({"ready": True, "hosts": hosts}))


def test_waits_until_every_host_was_tried(tmp_path):
    status(tmp_path, a="up", b="connecting", c="failed")
    (tmp_path / "err/c").write_text("timed out\n")

    def later():
        time.sleep(0.4)
        status(tmp_path, a="up", b="failed", c="failed")  # its reason comes a moment later, as from a pod
        time.sleep(0.4)
        (tmp_path / "err/b").write_text("refused\n")

    threading.Thread(target=later).start()
    # "d": one the broker doesn't try, so nobody waits for it.
    assert hostcheck.wait(tmp_path, {"a", "b", "c", "d"}, lambda: False) == {"b": "refused", "c": "timed out"}


def test_stops_waiting(tmp_path):
    status(tmp_path, a="connecting")
    started = time.monotonic()
    assert hostcheck.wait(tmp_path, {"a"}, lambda: True) == {}
    assert hostcheck.wait(tmp_path, {"a"}, lambda: False, timeout=0.5) == {}
    assert time.monotonic() - started < 5


def test_says_where_and_with_what():
    s = spec()
    text = hostcheck.message(s, {"b": "Permission denied (password)."}, 2)
    assert text.splitlines() == [
        "Glodrik can't connect to 1 of 2 hosts:",
        "  b (10.2.0.2:22, credential host-cred, gateway outer): Permission denied (password).",
    ]


def test_which_hosts_are_connected_to():
    def change(d):
        d["inventory"]["hosts"]["a"]["vars"] = {"ansible_connection": "local"}
        d["inventory"]["hosts"]["b"]["vars"] = {"ansible_connection": "winrm", "ansible_winrm_port": "{{ port }}"}

    s = spec(change)
    assert [h for h in ("a", "b") if hostcheck.connects(s, h)] == ["b"]
    assert "templates can't be used" in hostcheck.refused(s, {"b"})["b"]


def test_comes_before_the_playbooks_output(tmp_path):
    got = []
    f = EventFollower(tmp_path, got.append, Masker(["secret"]))
    f.say("can't connect: secret")
    (tmp_path / "1-a.json").write_text(json.dumps({"event": "playbook_on_start", "counter": 1, "stdout": ""}))
    f.poll()
    assert [(e["counter"], e["event"]) for e in got] == [(1, "verbose"), (2, "playbook_on_start")]
    assert "secret" not in got[0]["stdout"]
