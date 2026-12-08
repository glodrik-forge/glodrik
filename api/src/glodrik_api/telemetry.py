# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry: metrics, traces and logs over OTLP (docs: design/observability.md).

The providers are set up at start (setup); where they send is set while running (configure): the settings page's
OTLP endpoint and headers, or the standard variables, which win and lock those fields (OTEL_EXPORTER_OTLP_ENDPOINT,
OTEL_EXPORTER_OTLP_HEADERS). Without an endpoint nothing is sent. A signal's own endpoint
(OTEL_EXPORTER_OTLP_TRACES_ENDPOINT and so on) is used as the SDK reads it. OTEL_SDK_DISABLED=true leaves
OpenTelemetry out altogether; OTEL_TRACES_EXPORTER, OTEL_METRICS_EXPORTER or OTEL_LOGS_EXPORTER set to none leave
out that signal. OTEL_RESOURCE_ATTRIBUTES, OTEL_SERVICE_NAME, OTEL_METRIC_EXPORT_INTERVAL and the rest work as usual.

Glodrik's own metrics are made through opentelemetry's API wherever they're measured (METER below); without the SDK
set up they cost nothing. Labels stay bounded: never a host, a job or a user. The worker's telemetry.py works the
same way, with the endpoint from the API's heartbeat answer.
"""

from __future__ import annotations

import logging
import os
import socket
import threading

from opentelemetry import metrics

METER = metrics.get_meter("glodrik.api")
log = logging.getLogger("glodrik.telemetry")

# The API's own measurements; requests, the database pool and the process come from the instrumentations.
EVENTS_STORED = METER.create_counter(
    "glodrik.events.stored", unit="{event}", description="Job events the API stored from the event stream"
)
JOB_WAIT = METER.create_histogram(
    "glodrik.job.wait", unit="s", description="From a job's launch until a worker started it, by kind"
)
JOBS_FINISHED = METER.create_counter(
    "glodrik.jobs.finished", unit="{job}", description="Jobs that finished, by kind and status"
)
# What browsers saw (POST /api/browser): their page loads, their API calls, and calls that failed.
_SECONDS = [0.025, 0.05, 0.1, 0.25, 0.5, 1.0, 2.5, 5.0, 10.0, 30.0]
BROWSER_PAGE_LOAD = METER.create_histogram(
    "glodrik.browser.page.load",
    unit="s",
    description="Full page loads in browsers, until the page was usable",
    explicit_bucket_boundaries_advisory=_SECONDS,
)
BROWSER_CALLS = METER.create_histogram(
    "glodrik.browser.api.duration",
    unit="s",
    description="The UI's API calls as browsers timed them",
    explicit_bucket_boundaries_advisory=_SECONDS,
)
BROWSER_FAILED = METER.create_counter(
    "glodrik.browser.api.failed",
    unit="{call}",
    description="The UI's API calls that failed: a server error or no answer",
)
# Not traced: health checks and the live streams, which stay open as long as someone watches.
EXCLUDED_URLS = "/api/health,/api/jobs/[^/]+/events/stream"
SIGNALS = ("traces", "metrics", "logs")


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


def resource(service: str, version: str, instance: str):
    from opentelemetry.sdk.resources import Resource

    attributes = {"service.version": version, "service.instance.id": instance, "host.name": socket.gethostname()}
    if not os.environ.get("OTEL_SERVICE_NAME"):
        attributes["service.name"] = service
    return Resource.create(attributes)


def setup(service: str, version: str, instance: str, system_metrics: dict | None = None) -> bool:
    """The providers with switchable exporters, the logging handler and process metrics, sending to the
    environment's endpoint if it has one; False with OTEL_SDK_DISABLED."""
    if disabled() or _State.installed:
        return _State.installed
    from opentelemetry import trace
    from opentelemetry.instrumentation.logging.handler import LoggingHandler
    from opentelemetry.instrumentation.system_metrics import SystemMetricsInstrumentor
    from opentelemetry.logs import set_logger_provider
    from opentelemetry.sdk.logs import LoggerProvider
    from opentelemetry.sdk.logs.export import BatchLogRecordProcessor
    from opentelemetry.sdk.metrics import MeterProvider
    from opentelemetry.sdk.metrics.export import PeriodicExportingMetricReader
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    res = resource(service, version, instance)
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
                metricpoints.reader("api", instance),
            ],
        )
    )  # Glodrik's metrics store
    SystemMetricsInstrumentor(config=system_metrics or PROCESS_METRICS).instrument()
    logger_provider = LoggerProvider(resource=res)
    logger_provider.add_log_record_processor(BatchLogRecordProcessor(_State.switches["logs"]))
    set_logger_provider(logger_provider)
    root = logging.getLogger()
    if not root.handlers:  # what Python's last resort printed (warnings and errors) still goes to stderr
        stderr = logging.StreamHandler()
        stderr.setLevel(logging.WARNING)
        root.addHandler(stderr)
    root.addHandler(LoggingHandler(level=logging.INFO, logger_provider=logger_provider))
    if logging.getLogger("glodrik").level == logging.NOTSET:
        logging.getLogger("glodrik").setLevel(logging.INFO)  # Glodrik's own information goes out too
    _State.installed = True
    EVENTS_STORED.add(0)  # graphed from the start, not only after the first job's output
    configure(os.environ.get("OTEL_EXPORTER_OTLP_ENDPOINT"), os.environ.get("OTEL_EXPORTER_OTLP_HEADERS"))
    return True


# The process's own figures (the API runs beside others on its host).
PROCESS_METRICS = {
    "process.cpu.time": ["user", "system"],
    "process.cpu.utilization": None,
    "process.memory.usage": None,
    "process.memory.virtual": None,
    "process.thread.count": None,
    "process.open_file_descriptor.count": None,
}


def instrument_app(app, engine) -> None:
    """Requests (their spans and http.server.* metrics) and the database (a span per statement, the connection
    pool's use), once setup() has set the providers; without them, nothing."""
    if not _State.installed:
        return
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor

    FastAPIInstrumentor.instrument_app(app, excluded_urls=EXCLUDED_URLS)
    instrument_engine(engine)


def instrument_engine(engine) -> None:
    """OpenTelemetry's SQLAlchemy instrumentation doesn't support SQLAlchemy 2.1 yet: a span per statement named by
    its operation (SELECT, INSERT, …, without the statement or its values), and the pool's connections in use."""
    from opentelemetry import trace
    from sqlalchemy import event

    tracer = trace.get_tracer("glodrik.api.db")

    @event.listens_for(engine, "before_cursor_execute")
    def before(conn, cursor, statement, parameters, context, executemany):
        operation = statement.lstrip().split(None, 1)[0].upper() if statement.strip() else "SQL"
        span = tracer.start_span(
            operation,
            kind=trace.SpanKind.CLIENT,
            attributes={"db.system.name": engine.dialect.name, "db.operation.name": operation},
        )
        conn.info.setdefault("glodrik_spans", []).append(span)

    def end(conn, error=None):
        spans = conn.info.get("glodrik_spans")
        if spans:
            span = spans.pop()
            if error is not None:
                span.set_status(trace.Status(trace.StatusCode.ERROR, type(error).__name__))
            span.end()

    event.listen(engine, "after_cursor_execute", lambda conn, *args: end(conn))
    event.listen(
        engine,
        "handle_error",
        lambda ctx: end(ctx.connection, ctx.original_exception) if ctx.connection is not None else None,
    )

    pool = engine.pool

    def used(_options):
        checked_out = getattr(pool, "checkedout", None)
        size = getattr(pool, "size", None)
        if callable(checked_out) and callable(size):
            yield metrics.Observation(checked_out(), {"state": "used"})
            yield metrics.Observation(max(size() - checked_out(), 0), {"state": "idle"})

    METER.create_observable_up_down_counter(
        "glodrik.db.connections", [used], unit="{connection}", description="The API's database connections, by state"
    )
