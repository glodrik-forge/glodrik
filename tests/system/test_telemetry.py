# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry over OTLP: the settings page's endpoint is a test receiver (conftest.py); the API sends at once, the
worker after its next heartbeat. A job is one trace from the worker's "job" span through the API's handling of the
worker's calls; metrics and logs of both arrive."""

from __future__ import annotations

import time
import uuid

from conftest import EE, HERE


def wait_for(check, seconds=30):
    deadline = time.monotonic() + seconds
    while True:
        found = check()
        if found:
            return found
        assert time.monotonic() < deadline, "not received in time"
        time.sleep(0.5)


def test_a_job_is_one_trace(api, stack):
    rx = stack["otlp"]
    api.call("PATCH", "/settings", {"otlp_endpoint": rx.url, "otlp_headers": "x-glodrik-test=yes"})
    try:
        run_job_and_check(api, rx)
    finally:
        api.call("PATCH", "/settings", {"otlp_endpoint": "", "otlp_headers": ""})


def run_job_and_check(api, rx):
    def worker_sends():  # the stack's worker (test_projects.py runs a second one), after its next heartbeat (15 s)
        with rx.lock:
            return any(
                m["resource"]["service.name"] == "glodrik-worker"
                and m["resource"]["service.instance.id"] == "system-test"
                for m in rx.metrics
            )

    wait_for(worker_sends, 40)
    n = uuid.uuid4().hex[:6]
    inv = api.call("POST", "/inventories", {"name": f"otel-{n}"})
    proj = api.call("POST", "/projects", {"name": f"otel-{n}", "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"otel-{n}",
            "project_id": proj["id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "successful", job

    def job_span():
        with rx.lock:
            return next(
                (
                    s
                    for s in rx.spans
                    if s["name"] == "job" and s["attributes"]["glodrik.job.id"].string_value == job["id"]
                ),
                None,
            )

    span = wait_for(job_span)
    assert span["resource"]["service.name"] == "glodrik-worker"
    assert span["attributes"]["glodrik.job.status"].string_value == "successful"

    # The API's spans of the worker's calls (start, spec, finish) are children of the job's span.
    def api_spans():  # the API exports its own spans on its own schedule
        with rx.lock:
            spans = [
                s for s in rx.spans if s["trace"] == span["trace"] and s["resource"]["service.name"] == "glodrik-api"
            ]
        names = {s["name"] for s in spans}
        return (
            spans
            if {
                "POST /api/internal/jobs/{id}/start",
                "GET /api/internal/jobs/{id}/spec",
                "POST /api/internal/jobs/{id}/finish",
            }
            <= names
            else None
        )

    api_spans = wait_for(api_spans)
    assert any(s["name"] in ("SELECT", "UPDATE", "INSERT") for s in api_spans)  # the database, inside them

    def metric_names():
        with rx.lock:
            got = {(m["resource"]["service.name"], m["name"]) for m in rx.metrics}
        want = {
            ("glodrik-api", "glodrik.job.wait"),
            ("glodrik-api", "glodrik.jobs.finished"),
            ("glodrik-api", "glodrik.events.stored"),
            ("glodrik-api", "glodrik.db.connections"),
            ("glodrik-worker", "glodrik.worker.job.duration"),
            ("glodrik-worker", "system.cpu.utilization"),
        }
        return want <= got

    wait_for(metric_names)

    def worker_log():
        with rx.lock:
            return next((lg for lg in rx.logs if lg["body"].startswith(f"job {job['id']}: successful")), None)

    assert wait_for(worker_log)["trace"] == span["trace"]
    with rx.lock:
        assert all(h.get("x-glodrik-test") == "yes" for h in rx.headers)


def test_metrics_store(api, stack):
    """Every component's figures reach the metrics store: the API's and the worker's through Valkey, PostgreSQL's
    and Valkey's sampled by the API; admins read them."""

    def components():
        return {s["component"] for s in api.call("GET", "/metrics/series")}

    wait_for(lambda: {"api", "worker", "postgresql", "valkey"} <= components(), 60)
    # The stack's worker by its name (test_projects.py runs a second one).
    assert any(
        s["instance"] == "system-test" and s["name"] == "system.cpu.utilization"
        for s in api.call("GET", "/metrics/series?component=worker")
    )
    got = api.call("GET", "/metrics?component=worker&instance=system-test&name=system.cpu.utilization&period=1h")
    assert got and got[0]["resolution"] == "15s" and got[0]["points"]
    pg = next(s for s in api.call("GET", "/metrics/series?component=postgresql") if s["name"] == "postgresql.size")
    assert api.call("GET", f"/metrics?component=postgresql&instance={pg['instance']}&name=postgresql.size")[0]["points"]
