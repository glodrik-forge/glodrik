# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A minimal OTLP/HTTP receiver for tests: what was sent, decoded (span names, metric names, log bodies)."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from opentelemetry.proto.collector.logs.v1.logs_service_pb2 import ExportLogsServiceRequest
from opentelemetry.proto.collector.metrics.v1.metrics_service_pb2 import ExportMetricsServiceRequest
from opentelemetry.proto.collector.trace.v1.trace_service_pb2 import ExportTraceServiceRequest


class Receiver:
    def __init__(self) -> None:
        self.spans: list[dict] = []
        self.metrics: list[dict] = []
        self.logs: list[dict] = []
        self.headers: list[dict] = []  # each request's
        self.lock = threading.Lock()
        receiver = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):  # noqa: N802 - http.server's name
                body = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                with receiver.lock:
                    receiver.headers.append(dict(self.headers))
                receiver.take(self.path, body)
                self.send_response(200)
                self.send_header("Content-Type", "application/x-protobuf")
                self.end_headers()

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.url = f"http://127.0.0.1:{self.server.server_port}"
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @staticmethod
    def _service(resource) -> dict:
        return {a.key: a.value.string_value for a in resource.attributes}

    def take(self, path: str, body: bytes) -> None:
        with self.lock:
            if path == "/v1/traces":
                req = ExportTraceServiceRequest.FromString(body)
                for rs in req.resource_spans:
                    res = self._service(rs.resource)
                    for ss in rs.scope_spans:
                        for sp in ss.spans:
                            self.spans.append(
                                {
                                    "name": sp.name,
                                    "resource": res,
                                    "trace": sp.trace_id.hex(),
                                    "span": sp.span_id.hex(),
                                    "parent": sp.parent_span_id.hex(),
                                    "attributes": {a.key: a.value for a in sp.attributes},
                                }
                            )
            elif path == "/v1/metrics":
                req = ExportMetricsServiceRequest.FromString(body)
                for rm in req.resource_metrics:
                    res = self._service(rm.resource)
                    for sm in rm.scope_metrics:
                        for mt in sm.metrics:
                            self.metrics.append({"name": mt.name, "resource": res, "metric": mt})
            elif path == "/v1/logs":
                req = ExportLogsServiceRequest.FromString(body)
                for rl in req.resource_logs:
                    res = self._service(rl.resource)
                    for sl in rl.scope_logs:
                        for lr in sl.log_records:
                            self.logs.append(
                                {"body": lr.body.string_value, "resource": res, "trace": lr.trace_id.hex()}
                            )

    def close(self) -> None:
        self.server.shutdown()
