# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The frontend container's reporter: python3 -m pytest reporter (any Python 3.12+ with pytest)."""

from __future__ import annotations

import pytest

import glodrik_frontend_reporter as r

STATUS = """Active connections: 7
server accepts handled requests
 100 100 2500
Reading: 1 Writing: 2 Waiting: 4
"""


def test_parse_status():
    assert r.parse_status(STATUS) == {"active": 7, "requests": 2500, "reading": 1, "writing": 2, "waiting": 4}


def test_cpus():
    assert r.cpus("50000 100000") == 0.5
    assert r.cpus("max 100000") >= 1  # no quota: the CPUs it may run on
    assert r.cpus(None) >= 1


def test_memory_leaves_out_inactive_cache():
    assert r.memory("10000\n", "anon 6000\ninactive_file 3000\nactive_file 1000\n") == 7000


def test_points_rates_from_the_second_report():
    rep = r.Reporter()
    cgroup = {
        "cpu.stat": "usage_usec 1000000\n",
        "cpu.max": "200000 100000\n",
        "memory.current": "5000\n",
        "memory.stat": "",
    }
    first = {p["n"] for p in rep.points(100.0, STATUS, cgroup)}
    assert first == {"container.memory.usage", "nginx.connections"}  # nothing to compare the counters with yet
    cgroup["cpu.stat"] = "usage_usec 4000000\n"  # 3 s of CPU in 15 s, on 2 CPUs
    later = rep.points(115.0, STATUS.replace("2500", "2800"), cgroup)
    got = {p["n"]: p["v"] for p in later if not p["l"]}
    assert got["container.cpu.utilization"] == pytest.approx(0.1)
    assert got["nginx.requests"] == pytest.approx(20.0)
    assert {p["l"]["state"]: p["v"] for p in later if p["n"] == "nginx.connections"} == {
        "reading": 1,
        "writing": 2,
        "waiting": 4,
    }
