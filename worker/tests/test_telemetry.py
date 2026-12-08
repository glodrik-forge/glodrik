# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry over OTLP (telemetry.py): a job's span and figures, the trace context for the API, the host's
metrics and the logs. Run in a subprocess, since OpenTelemetry's providers are set once per process."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from otlp import Receiver

SCRIPT = textwrap.dedent("""
    import logging
    from opentelemetry import metrics, trace
    from opentelemetry.logs import get_logger_provider
    from glodrik_worker import telemetry

    import os
    logging.basicConfig(level=logging.INFO)
    telemetry.setup("glodrik-worker", "9.9", "w1")
    # As the heartbeat answer gives it: the API's settings page's endpoint.
    on = telemetry.follow({"endpoint": os.environ.get("FROM_API"), "headers": "x-glodrik-token=s3cret"})
    print(on)
    with telemetry.job("j-1") as outcome:
        headers = telemetry.inject({})
        print(headers.get("traceparent", ""))
        outcome["kind"], outcome["status"] = "playbook", "failed"
        logging.getLogger("glodrik.worker").info("job j-1: failed")
    telemetry.IMAGE_PULLS.add(1, {"result": "pulled"})
    if on:
        trace.get_tracer_provider().force_flush()
        metrics.get_meter_provider().force_flush()
        get_logger_provider().force_flush()
""")


def run(env: dict) -> subprocess.CompletedProcess:
    clean = {k: v for k, v in os.environ.items() if not k.startswith("OTEL_")}
    return subprocess.run(
        [sys.executable, "-W", "default::DeprecationWarning", "-c", SCRIPT],  # shown, for no_deprecated_modules
        env={**clean, **env},
        capture_output=True,
        text=True,
        timeout=60,
    )


def no_deprecated_modules(stderr: str) -> bool:
    """Our code uses none of OpenTelemetry's deprecated modules (opentelemetry._logs, sdk._logs and others since
    1.46); a warning's line starts with the file that imported it, so libraries' own imports don't count."""
    return not [line for line in stderr.splitlines() if "DeprecationWarning" in line and "/glodrik_worker/" in line]


def test_off_without_an_endpoint():
    r = run({})
    assert r.returncode == 0, r.stderr
    assert r.stdout.splitlines()[0] == "[]"


def test_the_apis_endpoint_unless_the_environment_names_one():
    """The heartbeat's endpoint (the API's settings page's) is followed; the worker's own variable wins."""
    rx, own = Receiver(), Receiver()
    try:
        assert run({"FROM_API": rx.url, "OTEL_EXPORTER_OTLP_ENDPOINT": own.url}).returncode == 0
        assert own.spans and not rx.spans
    finally:
        rx.close()
        own.close()


def test_sends_over_otlp():
    rx = Receiver()
    try:
        r = run({"FROM_API": rx.url})
        assert r.returncode == 0, r.stderr
        assert no_deprecated_modules(r.stderr), r.stderr
        traceparent = r.stdout.splitlines()[1]
        job = next(s for s in rx.spans if s["name"] == "job")
        assert traceparent.split("-")[1:3] == [job["trace"], job["span"]]  # the API's spans become the job's
        assert job["attributes"]["glodrik.job.kind"].string_value == "playbook"
        assert job["attributes"]["glodrik.job.status"].string_value == "failed"
        assert job["resource"]["service.name"] == "glodrik-worker" and job["resource"]["service.instance.id"] == "w1"
        names = {m["name"] for m in rx.metrics}
        assert {
            "glodrik.worker.jobs.running",
            "glodrik.worker.job.duration",
            "glodrik.worker.image.pulls",
            "system.cpu.utilization",
            "system.memory.utilization",
        } <= names
        log = next(lg for lg in rx.logs if lg["body"] == "job j-1: failed")
        assert log["trace"] == job["trace"]  # logs carry the job's trace
        assert all(h.get("x-glodrik-token") == "s3cret" for h in rx.headers)
    finally:
        rx.close()


def test_connection_log(tmp_path, monkeypatch):
    """The broker's connections.jsonl becomes figures as it grows, whole lines only."""
    from glodrik_worker import telemetry

    counted, timed = [], []
    monkeypatch.setattr(telemetry.BROKER_CONNECTIONS, "add", lambda n, labels: counted.append(labels))
    monkeypatch.setattr(telemetry.BROKER_CONNECT, "record", lambda v, labels: timed.append((v, labels)))
    path = tmp_path / "connections.jsonl"
    log = telemetry.ConnectionLog(path)
    log.poll()  # not there yet
    path.write_text('{"gateway": "g1", "result": "ok", "seconds": 0.4}\n{"gateway": null, "result": "unreach')
    log.poll()
    assert counted == [{"gateway": "g1", "result": "ok"}] and timed == [(0.4, {"gateway": "g1"})]
    with path.open("a") as f:
        f.write('able", "seconds": 30}\n{"gateway": null, "result": "weird"}\n')
    log.poll()
    assert counted[1:] == [{"gateway": "direct", "result": "unreachable"}, {"gateway": "direct", "result": "failed"}]
