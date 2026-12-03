# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's metrics store (metrics_store.py) and its points (metricpoints.py)."""

from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta

import pytest
from sqlalchemy import text

from glodrik_api import metricpoints, metrics_store
from test_resources import api  # noqa: F401 - fixture

HOUR = datetime(2026, 11, 1, 10, 0, tzinfo=UTC)


def test_quantile():
    bounds, counts = [0.1, 0.5, 1.0], [10, 10, 0, 0]
    assert metricpoints.quantile(bounds, counts, 0.5) == pytest.approx(0.1)
    assert metricpoints.quantile(bounds, counts, 0.75) == pytest.approx(0.3)
    assert metricpoints.quantile(bounds, [0, 0, 0, 4], 0.95) == 1.0  # beyond the last bound: at it
    assert metricpoints.quantile(bounds, [0, 0, 0, 0], 0.5) is None


def test_convert():
    """Counters become rates, histograms their quantiles and rate, utilizations are averaged, labels bounded."""
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import InMemoryMetricReader

    store = metricpoints.reader("api", "a1")
    reader = InMemoryMetricReader(preferred_temporality=store._exporter._preferred_temporality)
    meter = MeterProvider(metric_readers=[reader]).get_meter("t")
    meter.create_counter("jobs", unit="{job}").add(30, {"kind": "playbook", "job.id": "x"})
    meter.create_counter("jobs", unit="{job}").add(15, {"kind": "playbook", "job.id": "y"})
    h = meter.create_histogram("http.server.request.duration", unit="s")
    for v, code in ((0.05, 200), (0.2, 200), (0.3, 503)):
        h.record(v, {"http.response.status_code": code, "http.route": "/api/x"})
    meter.create_up_down_counter("running").add(2)

    def cpu(_options):
        from opentelemetry.metrics import Observation

        yield Observation(0.2, {"cpu": "0", "cpu.mode": "user"})
        yield Observation(0.4, {"cpu": "1", "cpu.mode": "user"})

    meter.create_observable_gauge("system.cpu.utilization", [cpu], unit="1")
    batch = metricpoints.convert(reader.get_metrics_data(), "api", "a1")
    got = {(p["n"], json.dumps(p["l"], sort_keys=True)): p for p in batch["points"]}
    jobs = got[("jobs", '{"kind": "playbook"}')]  # job.id dropped, the two added up
    assert jobs["u"] == "{job}/s" and jobs["v"] > 0
    assert got[("running", "{}")]["v"] == 2
    assert got[("system.cpu.utilization", '{"cpu.mode": "user"}')]["v"] == pytest.approx(0.3)  # averaged
    assert ("http.server.request.duration.rate", '{"outcome": "error"}') in got
    assert ("http.server.request.duration.p95", '{"outcome": "ok"}') in got
    assert not any("http.route" in p["l"] for p in batch["points"])


@pytest.fixture
def store(client):
    s = metrics_store.Store(client.app.state.metrics_engine)
    metrics_store.ensure_schema(s.engine)
    return s


def batch(component, at: datetime, value, name="cpu"):
    return {
        "component": component,
        "instance": "i1",
        "at": at.timestamp(),
        "points": [{"n": name, "u": "1", "l": {"state": "user"}, "v": value}],
    }


def test_write_roll_up_query_and_expire(store):
    c = f"test-{uuid.uuid4().hex[:6]}"
    # Four values in the first minute, two in the third; a second write to a slot replaces its value.
    for sec, v in ((0, 1.0), (15, 2.0), (30, 3.0), (45, 6.0), (120, 10.0), (135, 20.0), (135, 30.0)):
        store.write([batch(c, HOUR + timedelta(seconds=sec), v)])
    end = HOUR + timedelta(minutes=5)
    fine = store.query(c, "i1", "cpu", HOUR, end)
    assert fine[0]["resolution"] == "15s" and fine[0]["labels"] == {"state": "user"}
    assert [p[1] for p in fine[0]["points"]] == [1.0, 2.0, 3.0, 6.0, 10.0, 30.0]
    assert fine[0]["points"][4][0] == (HOUR + timedelta(minutes=2)).isoformat()

    store.roll_up_minutes(HOUR)
    week = store.query(c, "i1", "cpu", HOUR - timedelta(days=6), end)
    assert week[0]["resolution"] == "1m"
    assert [p[1:] for p in week[0]["points"]] == [[3.0, 1.0, 6.0], [20.0, 10.0, 30.0]]

    store.roll_up_hours(HOUR.replace(hour=0))
    season = store.query(c, "i1", "cpu", HOUR - timedelta(days=60), end)
    assert season[0]["resolution"] == "1h"
    # The hour's average weighs each minute by its values: (1+2+3+6+10+30) / 6.
    assert season[0]["points"][0][0] == HOUR.isoformat()
    assert season[0]["points"][0][1:] == [pytest.approx(52 / 6), 1.0, 30.0]

    assert any(s["component"] == c and s["name"] == "cpu" for s in store.list_series(c))
    # Expiry drops whole days: the 15 s values after 3 days, minutes after 7, hours after 90.
    dropped = metrics_store.drop_expired(store.engine, {"s15": 3, "m1": 7, "h1": 90}, date(2026, 11, 10))
    assert "s15_20261101" in dropped and "m1_20261101" in dropped and "h1_20261101" not in dropped
    with store.engine.connect() as conn:
        assert conn.execute(text("SELECT to_regclass('metrics.h1_20261101')")).scalar() is not None


def test_keeper_samples_postgresql_and_valkey(store, client, settings, valkey_client):
    """The lock holder samples PostgreSQL and Valkey into the stream; a second instance doesn't hold the lock."""
    prefix = settings.valkey_prefix
    keeper = metrics_store.Keeper(
        store, valkey_client, prefix, "test-a", lambda: {"s15": 3, "m1": 7, "h1": 90}, client.app.state.engine
    )
    other = metrics_store.Keeper(store, valkey_client, prefix, "test-b", lambda: {}, client.app.state.engine)
    valkey_client.delete(f"{prefix}:metrics:lock")
    assert keeper.holds_lock() and not other.holds_lock() and keeper.holds_lock()
    before = valkey_client.xlen(f"{prefix}:metrics")
    now = datetime.now(UTC).timestamp()
    keeper.sample(now)
    keeper.sample(now + 15)
    entries = valkey_client.xrange(f"{prefix}:metrics")[before:]
    batches = [json.loads(f[b"batch"]) for _id, f in entries]
    pg = [b for b in batches if b["component"] == "postgresql"]
    names = {p["n"] for b in pg for p in b["points"]}
    assert {"postgresql.connections", "postgresql.size", "postgresql.transactions"} <= names
    vk = {p["n"] for b in batches if b["component"] == "valkey" for p in b["points"]}
    assert {"valkey.memory.used", "valkey.operations", "glodrik.stream.waiting"} <= vk


def test_writer_and_endpoints(api, store, client, settings, valkey_client, admin):
    """Batches pushed to the stream (as every component's are) are written; admins read them."""
    c = f"test-{uuid.uuid4().hex[:6]}"
    push = metrics_store.push(valkey_client, settings.valkey_prefix)
    now = datetime.now(UTC)
    push(batch(c, now - timedelta(seconds=30), 0.5))
    push(batch(c, now - timedelta(seconds=15), 0.7))
    import time

    deadline = time.monotonic() + 15
    while (
        not store.query(c, "i1", "cpu", now - timedelta(minutes=5), now)[:1]
        or len(store.query(c, "i1", "cpu", now - timedelta(minutes=5), now)[0]["points"]) < 2
    ):
        assert time.monotonic() < deadline, "not written"
        time.sleep(0.3)
    series = client.get(f"/api/metrics/series?component={c}", headers=admin).json()
    assert [(s["instance"], s["name"], s["labels"]) for s in series] == [("i1", "cpu", {"state": "user"})]
    got = client.get(
        "/api/metrics", params={"component": c, "instance": "i1", "name": "cpu", "period": "1h"}, headers=admin
    ).json()
    assert [p[1] for p in got[0]["points"]][-2:] == [0.5, 0.7]
    assert (
        client.get(
            "/api/metrics", params={"component": c, "instance": "i1", "name": "cpu", "period": "2y"}, headers=admin
        ).status_code
        == 422
    )
    # Every instance's, narrowed by a label.
    got = client.get(
        "/api/metrics", params={"component": c, "name": "cpu", "label": "state=user"}, headers=admin
    ).json()
    assert [s["instance"] for s in got] == ["i1"]
    assert (
        client.get("/api/metrics", params={"component": c, "name": "cpu", "label": "state=idle"}, headers=admin).json()
        == []
    )


def test_metricpoints_kept_the_same_in_the_worker():
    """metricpoints.py exists twice, once per package; they must not drift apart."""
    from pathlib import Path

    here = Path(metricpoints.__file__)
    worker = here.parents[3] / "worker" / "src" / "glodrik_worker" / "metricpoints.py"
    assert worker.read_text() == here.read_text()


def test_frontend_reports(store, client, admin, valkey_client, settings):
    """A frontend's reporter sends through its nginx, which names it; only known figures are taken, and the
    frontend shows on the topology."""
    name = f"web-{uuid.uuid4().hex[:6]}"
    report = {
        "version": "1.2.3",
        "points": [
            {"n": "container.cpu.utilization", "u": "1", "l": {}, "v": 0.25},
            {"n": "container.memory.usage", "u": "By", "l": {}, "v": 4_000_000},
            {"n": "nginx.connections", "l": {"state": "writing"}, "v": 3},
            {"n": "nginx.connections", "l": {"state": "waiting"}, "v": 5},
            {"n": "nginx.requests", "l": {}, "v": 12.5},
            {"n": "made.up", "l": {}, "v": 1},  # not a frontend's figure
            {"n": "nginx.connections", "l": {"state": "other"}, "v": 1},  # not one of its labels
        ],
    }
    assert client.post("/api/frontends/report", json=report).status_code == 403  # not through a frontend's nginx
    assert client.post("/api/frontends/report", json=report, headers={"X-Glodrik-Frontend": "../x"}).status_code == 403
    assert client.post("/api/frontends/report", json=report, headers={"X-Glodrik-Frontend": name}).status_code == 204
    import time

    deadline = time.monotonic() + 15
    while len([x for x in store.list_series("frontend") if x["instance"] == name]) < 5:
        assert time.monotonic() < deadline, "not written"
        time.sleep(0.3)
    got = {(x["name"], json.dumps(x["labels"])) for x in store.list_series("frontend") if x["instance"] == name}
    assert got == {
        ("container.cpu.utilization", "{}"),
        ("container.memory.usage", "{}"),
        ("nginx.requests", "{}"),
        ("nginx.connections", '{"state": "writing"}'),
        ("nginx.connections", '{"state": "waiting"}'),
    }
    front = next(f for f in client.get("/api/topology", headers=admin).json()["frontends"] if f["name"] == name)
    assert front["details"]["version"] == "1.2.3" and front["details"]["connections"] == 8
    assert front["details"]["cpu"] == 0.25 and front["details"]["requests"] == 12.5
    valkey_client.delete(f"{settings.valkey_prefix}:frontend:{name}")


def test_browser_reports(client, admin):
    """Signed-in browsers report what they saw; the figures are the API's (telemetry.py)."""
    body = {"page_loads": [1.2], "calls": [0.05, 0.3], "failed": 1}
    assert client.post("/api/browser", json=body).status_code == 401
    assert client.post("/api/browser", json=body, headers=admin).status_code == 204
    assert client.post("/api/browser", json={**body, "failed": -1}, headers=admin).status_code == 422
    assert client.post("/api/browser", json={"calls": [0.1] * 501}, headers=admin).status_code == 422
