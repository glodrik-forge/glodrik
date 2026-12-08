# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry: metrics, traces and logs over OTLP (docs: design/observability.md), as the API's telemetry.py.

The worker sends where the API's settings page says (the heartbeat answer's telemetry, see follow), unless its own
OTEL_EXPORTER_OTLP_ENDPOINT says otherwise; without an endpoint nothing is sent. A signal's own endpoint variable,
OTEL_SDK_DISABLED and OTEL_<SIGNAL>_EXPORTER=none work as in the API.

A job is a span ("job", with its kind and status); the worker's calls to the API carry its trace context, so the
API's spans of them belong to it. Labels stay bounded: never a host, a job or a user.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from contextlib import contextmanager

from opentelemetry import metrics, propagate, trace

METER = metrics.get_meter("glodrik.worker")
TRACER = trace.get_tracer("glodrik.worker")
log = logging.getLogger("glodrik.telemetry")

JOBS_RUNNING = METER.create_up_down_counter(
    "glodrik.worker.jobs.running", unit="{job}", description="Jobs this worker runs now"
)
JOB_DURATION = METER.create_histogram(
    "glodrik.worker.job.duration", unit="s", description="How long the worker ran a job, by kind and status"
)
BROKER_CONNECTIONS = METER.create_counter(
    "glodrik.broker.connections",
    unit="{connection}",
    description="Connections the job's brokers opened, by gateway (its id; direct: none) and result",
)
BROKER_CONNECT = METER.create_histogram(
    "glodrik.broker.connect.duration",
    unit="s",
    description="How long the brokers' connections took to open, by gateway",
)
IMAGE_PULLS = METER.create_counter(
    "glodrik.worker.image.pulls", unit="{pull}", description="Execution environment images pulled, by result"
)
GATEWAY_CHECK = METER.create_histogram(
    "glodrik.gateway.check.duration",
    unit="s",
    description="How long a gateway's sshd took to answer this worker's check, by gateway (its id)",
)
SIGNALS = ("traces", "metrics", "logs")

# The worker's process and its host, which it mostly has to itself: CPU, memory and disk (the project cache).
SYSTEM_METRICS = {
    "system.cpu.utilization": ["idle", "user", "system", "iowait"],
    "system.memory.utilization": ["used", "free", "cached"],
    "process.cpu.utilization": None,
    "process.memory.usage": None,
    "process.thread.count": None,
}


def disabled(env=os.environ) -> bool:
    return env.get("OTEL_SDK_DISABLED", "").strip().lower() == "true"


def signal_off(signal: str, env=os.environ) -> bool:
    return env.get(f"OTEL_{signal.upper()}_EXPORTER", "otlp").strip().lower() == "none"


def parse_headers(text: str | None) -> dict[str, str] | None:
    """OTLP headers as OTEL_EXPORTER_OTLP_HEADERS writes them: key=value pairs, comma-separated, values URL-encoded."""
    if not text:
        return None
    from opentelemetry.util.re import parse_env_headers

    return dict(parse_env_headers(text, liberal=True))


class _State:
    installed = False
    target: tuple[str | None, str | None] | None = None
    switches: dict = {}
    sending: list[str] = []
    lock = threading.Lock()


def _switches():
    """Exporters that pass on to an OTLP exporter, or drop what they get while there is none."""
    from opentelemetry.sdk.logs.export import LogRecordExporter, LogRecordExportResult
    from opentelemetry.sdk.metrics.export import MetricExporter, MetricExportResult
    from opentelemetry.sdk.trace.export import SpanExporter, SpanExportResult

    class Switch:
        inner = None

        def set(self, exporter) -> None:
            old, self.inner = self.inner, exporter
            if old is not None:
                old.shutdown()

        def force_flush(self, timeout_millis: float = 30_000) -> bool:
            inner = self.inner
            return inner.force_flush(timeout_millis) if inner is not None else True

        def shutdown(self, timeout_millis: float = 30_000, **kwargs) -> None:
            self.set(None)

    class Spans(Switch, SpanExporter):
        def export(self, spans):
            inner = self.inner
            return inner.export(spans) if inner is not None else SpanExportResult.SUCCESS

    class Metrics(Switch, MetricExporter):
        def __init__(self) -> None:
            MetricExporter.__init__(self)

        def export(self, metrics_data, timeout_millis: float = 10_000, **kwargs):
            inner = self.inner
            return (
                inner.export(metrics_data, timeout_millis=timeout_millis)
                if inner is not None
                else MetricExportResult.SUCCESS
            )

    class Logs(Switch, LogRecordExporter):
        def export(self, batch):
            inner = self.inner
            return inner.export(batch) if inner is not None else LogRecordExportResult.SUCCESS

    return {"traces": Spans(), "metrics": Metrics(), "logs": Logs()}


def _exporter(signal: str, endpoint: str | None, headers: str | None):
    """An OTLP/HTTP exporter for the signal: to its own endpoint variable if set, else to endpoint/v1/<signal>."""
    own = os.environ.get(f"OTEL_EXPORTER_OTLP_{signal.upper()}_ENDPOINT")
    if signal_off(signal) or not (own or endpoint):
        return None
    if signal == "traces":
        from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter

        exporter: type = OTLPSpanExporter
    elif signal == "metrics":
        from opentelemetry.exporter.otlp.proto.http.metric_exporter import OTLPMetricExporter

        exporter = OTLPMetricExporter
    else:
        from opentelemetry.exporter.otlp.proto.http.log_exporter import OTLPLogExporter

        exporter = OTLPLogExporter

    if own:
        return exporter()
    return exporter(endpoint=f"{(endpoint or '').rstrip('/')}/v1/{signal}", headers=parse_headers(headers))


def configure(endpoint: str | None, headers: str | None = None) -> list[str]:
    """Sends to endpoint (an OTLP/HTTP base address, the settings page's or OTEL_EXPORTER_OTLP_ENDPOINT) from now
    on, or nothing without one; the signals now sent. Nothing before setup()."""
    with _State.lock:
        if not _State.installed:
            return []
        if _State.target == (endpoint, headers):
            return list(_State.sending)
        sending = []
        for signal in SIGNALS:
            exporter = _exporter(signal, endpoint, headers)
            _State.switches[signal].set(exporter)
            if exporter is not None:
                sending.append(signal)
        _State.target, _State.sending = (endpoint, headers), sending
    if sending:
        log.info("OpenTelemetry: sending %s over OTLP", ", ".join(sending))
    elif endpoint is None:
        log.info("OpenTelemetry: no OTLP endpoint, nothing is sent")
    return sending


def setup(service: str, version: str, instance: str) -> bool:
    """The providers with switchable exporters, the logging handler and the system metrics, sending to the
    environment's endpoint if it has one (else to the API's, see follow); False with OTEL_SDK_DISABLED."""
    if disabled() or _State.installed:
        return _State.installed
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.resources import Resource
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    attributes = {"service.version": version, "service.instance.id": instance, "host.name": socket.gethostname()}
    if not os.environ.get("OTEL_SERVICE_NAME"):
        attributes["service.name"] = service
    res = Resource.create(attributes)
    _State.switches = _switches()
    tracer_provider = TracerProvider(resource=res)
    tracer_provider.add_span_processor(BatchSpanProcessor(_State.switches["traces"]))
    trace.set_tracer_provider(tracer_provider)
    from . import metricpoints

    metrics.set_meter_provider(
        MeterProvider(
            resource=res,
            metric_readers=[
                PeriodicExportingMetricReader(_State.switches["metrics"]),
                metricpoints.reader("worker", instance),
            ],
        )
    )  # the API's metrics store
    SystemMetricsInstrumentor(config=SYSTEM_METRICS).instrument()
    logger_provider = LoggerProvider(resource=res)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(_State.switches["logs"]))
    set_logger_provider(logger_provider)
    logging.getLogger().addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))
    _State.installed = True
    JOBS_RUNNING.add(0)  # graphed from the start, not only after the first job or pull
    IMAGE_PULLS.add(0, {"result": "pulled"})
    configure(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"), os.environ.get("OTEL_EXPORTER_OTLP_HEADERS"))
    return True


def follow(given: dict | None) -> list[str]:
    """The endpoint and headers the API's heartbeat answer gives (its settings page's), unless this worker's
    environment names its own endpoint; the signals now sent."""
    if os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"):
        return list(_State.sending)
    given = given or {}
    return configure(given.get("endpoint"), given.get("headers"))


@contextmanager
def job(job_id: str):
    """A job's span and figures; the caller sets outcome["kind"] and outcome["status"] as it learns them."""
    outcome = {"kind": "unknown", "status": "error"}
    start = time.monotonic()
    with TRACER.start_as_current_span("job", attributes={"glodrik.job.id": job_id}) as span:
        JOBS_RUNNING.add(1)
        try:
            yield outcome
        finally:
            JOBS_RUNNING.add(-1)
            labels = {"kind": outcome["kind"], "status": outcome["status"]}
            JOB_DURATION.record(time.monotonic() - start, labels)
            span.set_attributes({"glodrik.job.kind": outcome["kind"], "glodrik.job.status": outcome["status"]})
            if outcome["status"] in ("failed", "error"):
                span.set_status(trace.Status(trace.StatusCode.ERROR, outcome["status"]))


def watch_disk(path) -> None:
    """glodrik.worker.disk.utilization: how full the file system with path is (the project cache); OpenTelemetry's
    system metrics don't measure file systems yet."""
    import shutil

    from opentelemetry.metrics import Observation

    def used(_options):
        try:
            u = shutil.disk_usage(path)
        except OSError:
            return
        yield Observation(u.used / u.total if u.total else 0.0)

    METER.create_observable_gauge(
        "glodrik.worker.disk.utilization",
        [used],
        unit="1",
        description="How full the file system of the project cache is",
    )


class ConnectionLog:
    """The broker's connections.jsonl, read as it grows: each attempt counted by gateway and result, and the
    connect time of those that opened."""

    RESULTS = ("ok", "auth_failed", "unreachable", "failed")

    def __init__(self, path) -> None:
        self.path, self.offset = path, 0

    def poll(self) -> None:
        try:
            with open(self.path, "rb") as f:
                f.seek(self.offset)
                data = f.read()
        except OSError:
            return
        end = data.rfind(b"\n") + 1  # whole lines only; the rest next time
        self.offset += end
        for line in data[:end].splitlines():
            try:
                entry = json.loads(line)
            except ValueError:
                continue
            gateway = str(entry.get("gateway") or "direct")[:64]
            result = entry.get("result") if entry.get("result") in self.RESULTS else "failed"
            BROKER_CONNECTIONS.add(1, {"gateway": gateway, "result": result})
            if result == "ok":
                BROKER_CONNECT.record(float(entry.get("seconds") or 0.0), {"gateway": gateway})


def observe_gateways(latest) -> None:
    """glodrik.gateway.up: 1 if this worker's latest check reached the gateway (its id), else 0. latest() gives
    {gateway id: reached} (gatecheck.Checker)."""
    from opentelemetry.metrics import Observation

    def observe(_options):
        return [Observation(1 if ok else 0, {"gateway": gid[:64]}) for gid, ok in latest().items()]

    METER.create_observable_gauge(
        "glodrik.gateway.up",
        callbacks=[observe],
        unit="1",
        description="Whether this worker's latest check reached the gateway's sshd (1) or not (0), by gateway",
    )


def inject(headers: dict) -> dict:
    """headers with the current trace context (traceparent), for a call to the API."""
    propagate.inject(headers)
    return headers
