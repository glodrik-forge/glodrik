# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry over OTLP (telemetry.py): nothing sent without an endpoint; the environment's endpoint at start;
the settings page's switched while running. Run in a subprocess, since OpenTelemetry's providers are set once per
process."""

from __future__ import annotations

import os
import subprocess
import sys
import textwrap

from glodrik_api import telemetry
from otlp import Receiver

SCRIPT = textwrap.dedent("""
    import logging, os, sys
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from sqlalchemy import create_engine, text
    from sqlalchemy.pool import QueuePool
    from opentelemetry import metrics, trace
    from opentelemetry.logs import get_logger_provider
    from glodrik_api import telemetry

    print(telemetry.setup("glodrik-api", "9.9", "api-1"), telemetry._State.sending)
    app = FastAPI()
    engine = create_engine("sqlite://", poolclass=QueuePool,  # pooled as PostgreSQL's, used by the threads
                           connect_args={"check_same_thread": False})

    @app.get("/api/things/{n}")
    def things(n: str):
        with engine.connect() as c:
            c.execute(text("SELECT 1"))
        return {}

    @app.get("/api/health")
    def health():
        return {}

    telemetry.instrument_app(app, engine)
    client = TestClient(app)

    def flush():
        trace.get_tracer_provider().force_flush()
        metrics.get_meter_provider().force_flush()
        get_logger_provider().force_flush()

    def send(n):
        client.get(f"/api/things/{n}")
        client.get("/api/health")
        telemetry.EVENTS_STORED.add(3)
        logging.getLogger("glodrik.events").info(f"stored 3 events ({n})")
        logging.getLogger("glodrik.events").warning("a warning")
        flush()

    send("first")
    # As the settings page does: another endpoint with headers, then none.
    if os.environ.get("SWITCH_TO"):
        print(telemetry.configure(os.environ["SWITCH_TO"], "x-glodrik-token=s3cret,x-other=a%20b"))
        send("second")
        print(telemetry.configure(None))
        send("third")
""")


def test_headers_and_signals():
    assert telemetry.parse_headers("Authorization=Bearer%20x,x-a=b") == {"authorization": "Bearer x", "x-a": "b"}
    assert telemetry.parse_headers("") is None
    assert telemetry.signal_off("logs", {"OTEL_LOGS_EXPORTER": "none"})
    assert not telemetry.signal_off("logs", {})
    assert telemetry.disabled({"OTEL_SDK_DISABLED": "true"}) and not telemetry.disabled({})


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
    return not [line for line in stderr.splitlines() if "DeprecationWarning" in line and "/glodrik_api/" in line]


def test_nothing_sent_without_an_endpoint():
    r = run({})
    assert r.returncode == 0, r.stderr
    assert r.stdout.strip().splitlines()[0] == "True []"
    assert run({"OTEL_SDK_DISABLED": "true"}).stdout.strip().splitlines()[0] == "False []"


def test_the_environments_endpoint():
    rx = Receiver()
    try:
        r = run(
            {
                "OTEL_EXPORTER_OTLP_ENDPOINT": rx.url,
                "OTEL_RESOURCE_ATTRIBUTES": "deployment.environment=test",
                "OTEL_LOGS_EXPORTER": "none",
            }
        )
        assert r.returncode == 0, r.stderr
        assert r.stdout.splitlines()[0] == "True ['traces', 'metrics']"
        names = {s["name"] for s in rx.spans}
        assert "GET /api/things/{n}" in names and not any("health" in n for n in names)  # health checks aren't traced
        request = next(s for s in rx.spans if s["name"] == "GET /api/things/{n}")
        query = next(s for s in rx.spans if s["name"] == "SELECT")  # the database, within the request
        assert query["trace"] == request["trace"] and query["parent"] == request["span"]
        res = request["resource"]
        assert (res["service.name"], res["service.version"], res["service.instance.id"]) == (
            "glodrik-api",
            "9.9",
            "api-1",
        )
        assert res["deployment.environment"] == "test"
        metric_names = {m["name"] for m in rx.metrics}
        assert {"glodrik.events.stored", "process.memory.usage", "glodrik.db.connections"} <= metric_names
        assert any(n.startswith("http.server") for n in metric_names)
        assert rx.logs == []  # OTEL_LOGS_EXPORTER=none
        assert "a warning" in r.stderr  # still printed, as without telemetry
    finally:
        rx.close()


def test_switched_while_running():
    """The settings page's endpoint applies at once, with its headers; emptied, nothing more is sent."""
    rx = Receiver()
    try:
        r = run({"SWITCH_TO": rx.url})
        assert r.returncode == 0, r.stderr
        assert no_deprecated_modules(r.stderr), r.stderr
        assert r.stdout.splitlines()[1:] == ["['traces', 'metrics', 'logs']", "[]"]
        bodies = {lg["body"] for lg in rx.logs}
        assert "stored 3 events (second)" in bodies
        assert not bodies & {"stored 3 events (first)", "stored 3 events (third)"}
        assert all(h.get("x-glodrik-token") == "s3cret" and h.get("x-other") == "a b" for h in rx.headers)
        assert len([s for s in rx.spans if s["name"] == "GET /api/things/{n}"]) == 1  # the second only
    finally:
        rx.close()
