# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""OpenTelemetry's metrics as points for Glodrik's metrics store (docs: design/observability.md, "Glodrik's metrics
store"). Kept the same in api/src/glodrik_api/metricpoints.py and worker/src/glodrik_worker/metricpoints.py.

A second reader beside the OTLP one collects every GLODRIK_METRICS_INTERVAL seconds (15) and hands a batch of points
to a sink: the worker's and the API's push it to Valkey, where the API's metrics store takes it. Each point is a
plain value, so the store's rollups treat all alike:

- a gauge or an up-down counter: its value;
- a counter: its rate per second over the interval;
- a histogram: <name>.p50 and <name>.p95 (from its buckets) and <name>.rate.

A gateway label is a gateway's id (bounded by the gateways an admin made).

Labels are bounded: only those in LABELS stay (an HTTP status becomes outcome ok or error); points that become the
same series are added up, or averaged for utilizations (unit 1).
"""

from __future__ import annotations

import logging
import os
import time
from collections.abc import Callable

log = logging.getLogger("glodrik.metrics")

LABELS = (
    "kind",
    "status",
    "state",
    "result",
    "outcome",
    "cpu.mode",
    "system.memory.state",
    "mountpoint",
    "system.filesystem.mountpoint",
    "gateway",
)
_sink: Callable[[dict], None] | None = None


def interval() -> float:
    try:
        return max(1.0, float(os.environ.get("GLODRIK_METRICS_INTERVAL", "15")))
    except ValueError:
        return 15.0


def set_sink(sink: Callable[[dict], None] | None) -> None:
    """Where batches go ({component, instance, at, points}); none: they're dropped."""
    global _sink
    _sink = sink


def _labels(attributes) -> tuple:
    out = {k: str(v) for k, v in (attributes or {}).items() if k in LABELS}
    status = (attributes or {}).get("http.response.status_code", (attributes or {}).get("http.status_code"))
    if status is not None:
        out["outcome"] = "error" if int(status) >= 500 else "ok"
    return tuple(sorted(out.items()))


def quantile(bounds, counts, q: float) -> float | None:
    """The q-quantile of a histogram, interpolated within its bucket (the last bucket at its lower bound)."""
    total = sum(counts)
    if not total:
        return None
    rank, seen = q * total, 0
    for i, c in enumerate(counts):
        if c and seen + c >= rank:
            low = bounds[i - 1] if i > 0 else 0.0
            if i >= len(bounds):
                return float(low)
            return float(low + (bounds[i] - low) * (rank - seen) / c)
        seen += c
    return float(bounds[-1]) if bounds else None


def convert(metrics_data, component: str, instance: str) -> dict:
    """A batch of points: [{n: name, u: unit, l: labels, v: value}], with when it was collected."""
    from opentelemetry.sdk.metrics.export import Histogram, Sum

    values: dict[tuple, list] = {}
    histograms: dict[tuple, list] = {}
    for rm in getattr(metrics_data, "resource_metrics", []):
        for sm in rm.scope_metrics:
            for m in sm.metrics:
                data = m.data
                for p in data.data_points:
                    start = getattr(p, "start_time_unix_nano", None)  # gauges have none
                    seconds = max((p.time_unix_nano - start) / 1e9, 1e-9) if start else interval()
                    key = (m.name, m.unit or "", _labels(p.attributes))
                    if isinstance(data, Histogram):
                        h = histograms.setdefault(
                            key, [list(p.explicit_bounds), [0] * len(p.bucket_counts), 0, seconds]
                        )
                        if len(h[1]) == len(p.bucket_counts):
                            h[1] = [a + b for a, b in zip(h[1], p.bucket_counts, strict=True)]
                        h[2] += p.count
                    elif isinstance(data, Sum) and data.is_monotonic:
                        values.setdefault((key[0], key[1] + "/s", key[2]), []).append(p.value / seconds)
                    else:
                        values.setdefault(key, []).append(p.value)
    points = []
    for (name, unit, labels), vs in values.items():
        v = sum(vs) / len(vs) if unit == "1" else sum(vs)
        points.append({"n": name, "u": unit, "l": dict(labels), "v": v})
    for (name, unit, labels), (bounds, counts, count, seconds) in histograms.items():
        points.append({"n": f"{name}.rate", "u": "{request}/s", "l": dict(labels), "v": count / seconds})
        if count:
            for q in (50, 95):
                points.append(
                    {"n": f"{name}.p{q}", "u": unit, "l": dict(labels), "v": quantile(bounds, counts, q / 100)}
                )
    return {"component": component, "instance": instance, "at": time.time(), "points": points}


def reader(component: str, instance: str):
    """The store's reader: delta counters and histograms (rates, quantiles of the interval), every interval()."""
    from opentelemetry.sdk.metrics import (
        Counter,
        Histogram,
        ObservableCounter,
        ObservableGauge,
        ObservableUpDownCounter,
        UpDownCounter,
    )
    from opentelemetry.sdk.metrics.export import (
        AggregationTemporality,
        MetricExporter,
        MetricExportResult,
        PeriodicExportingMetricReader,
    )

    class StoreExporter(MetricExporter):
        def __init__(self) -> None:
            delta, cumulative = AggregationTemporality.DELTA, AggregationTemporality.CUMULATIVE
            super().__init__(
                preferred_temporality={
                    Counter: delta,
                    ObservableCounter: delta,
                    Histogram: delta,
                    UpDownCounter: cumulative,
                    ObservableUpDownCounter: cumulative,
                    ObservableGauge: cumulative,
                }
            )

        def export(self, metrics_data, timeout_millis: float = 10_000, **kwargs):
            sink = _sink
            if sink is not None:
                try:
                    batch = convert(metrics_data, component, instance)
                    if batch["points"]:
                        sink(batch)
                except Exception:  # noqa: BLE001 - never break the application for its graphs
                    log.exception("metrics for the store couldn't be sent")
            return MetricExportResult.SUCCESS

        def force_flush(self, timeout_millis: float = 10_000) -> bool:
            return True

        def shutdown(self, timeout_millis: float = 30_000, **kwargs) -> None:
            pass

    return PeriodicExportingMetricReader(StoreExporter(), export_interval_millis=interval() * 1000)
