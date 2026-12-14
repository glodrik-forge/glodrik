# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's metrics store (docs: design/observability.md, "Glodrik's metrics store"): performance figures of every
component for the topology's graphs, in PostgreSQL, in three resolutions.

- **Where:** the schema "metrics" of Glodrik's database, or of GLODRIK_METRICS_DATABASE_URL's (a database of its own,
  for large setups). The store creates its tables itself (ensure_schema), so a separate database needs no migrations.
- **Rows:** one per series and hour with the hour's 240 values of 15 s (s15), one per series and hour with its 60
  minutes (m1: average, minimum, maximum and count each), one per series and day with its 24 hours (h1). Each table
  is partitioned by day; expiry drops whole partitions.
- **Writes:** only the API writes. Every component's points (metricpoints.py) come through the Valkey stream
  <prefix>:metrics, so the API instances share the writing (Writer, a consumer group like the events').
- **Upkeep:** one API instance at a time (a lock in Valkey, Keeper) samples PostgreSQL and Valkey, rolls 15 s up into
  minutes and minutes into hours, creates the coming days' partitions and drops expired ones.
"""

from __future__ import annotations

import json
import logging
import os
import socket
import threading
import time
from datetime import UTC, date, datetime, timedelta
from typing import Any

import valkey
from sqlalchemy import create_engine, text
from sqlalchemy.engine import Engine, make_url

from .settings import secret_env

log = logging.getLogger("glodrik.metrics")

SLOTS = 240  # 15 s values in an hour
METRICS_GROUP = "store"
MAXLEN = 200_000  # stream entries kept for a writer that's behind (a batch per component and interval)
LOCK_SECONDS = 60
TABLES = ("s15", "m1", "h1")

DDL = [
    "CREATE SCHEMA IF NOT EXISTS metrics",
    """CREATE TABLE IF NOT EXISTS metrics.series (
        id bigserial PRIMARY KEY, component text NOT NULL, instance text NOT NULL, name text NOT NULL,
        labels jsonb NOT NULL DEFAULT '{}', unit text NOT NULL DEFAULT '',
        last_seen timestamptz NOT NULL DEFAULT now(), UNIQUE (component, instance, name, labels))""",
    """CREATE TABLE IF NOT EXISTS metrics.s15 (
        series_id bigint NOT NULL, hour timestamptz NOT NULL, vals float8[] NOT NULL,
        PRIMARY KEY (series_id, hour)) PARTITION BY RANGE (hour)""",
    """CREATE TABLE IF NOT EXISTS metrics.m1 (
        series_id bigint NOT NULL, hour timestamptz NOT NULL, avg float8[] NOT NULL, min float8[] NOT NULL,
        max float8[] NOT NULL, cnt int[] NOT NULL, PRIMARY KEY (series_id, hour)) PARTITION BY RANGE (hour)""",
    """CREATE TABLE IF NOT EXISTS metrics.h1 (
        series_id bigint NOT NULL, day timestamptz NOT NULL, avg float8[] NOT NULL, min float8[] NOT NULL,
        max float8[] NOT NULL, cnt int[] NOT NULL, PRIMARY KEY (series_id, day)) PARTITION BY RANGE (day)""",
]
SCHEMA_LOCK = 734_412_001  # pg_advisory_xact_lock: one instance creates the schema

WRITE_SQL = text(f"""
    INSERT INTO metrics.s15 AS t (series_id, hour, vals)
    VALUES (:s, :h, (SELECT array_agg(CASE WHEN i = :slot THEN CAST(:v AS float8) END ORDER BY i)
                     FROM generate_series(1, {SLOTS}) i))
    ON CONFLICT (series_id, hour) DO UPDATE SET vals[:slot] = CAST(:v AS float8)
""")  # noqa: S608
MINUTES_SQL = text("""
    INSERT INTO metrics.m1 (series_id, hour, avg, min, max, cnt)
    SELECT series_id, hour, array_agg(a ORDER BY m), array_agg(mn ORDER BY m), array_agg(mx ORDER BY m),
           array_agg(c ORDER BY m)
    FROM (SELECT s.series_id, s.hour, g.m, avg(v) AS a, min(v) AS mn, max(v) AS mx, count(v)::int AS c
          FROM metrics.s15 s CROSS JOIN generate_series(0, 59) g(m)
          LEFT JOIN LATERAL unnest(s.vals[g.m * 4 + 1 : g.m * 4 + 4]) v ON true
          WHERE s.hour = :hour GROUP BY s.series_id, s.hour, g.m) x
    GROUP BY series_id, hour
    ON CONFLICT (series_id, hour) DO UPDATE SET avg = excluded.avg, min = excluded.min, max = excluded.max,
                                                cnt = excluded.cnt
""")
HOURS_SQL = text("""
    WITH s AS (SELECT DISTINCT series_id FROM metrics.m1 WHERE hour >= :day AND hour < :day + interval '1 day')
    INSERT INTO metrics.h1 (series_id, day, avg, min, max, cnt)
    SELECT series_id, :day, array_agg(a ORDER BY h), array_agg(mn ORDER BY h), array_agg(mx ORDER BY h),
           array_agg(c ORDER BY h)
    FROM (SELECT s.series_id, g.h, sum(u.a * u.c) / nullif(sum(u.c), 0) AS a, min(u.mn) AS mn, max(u.mx) AS mx,
                 coalesce(sum(u.c), 0)::int AS c
          FROM s CROSS JOIN generate_series(0, 23) g(h)
          LEFT JOIN metrics.m1 m ON m.series_id = s.series_id AND m.hour = :day + g.h * interval '1 hour'
          LEFT JOIN LATERAL unnest(m.avg, m.min, m.max, m.cnt) u(a, mn, mx, c) ON true
          GROUP BY s.series_id, g.h) x
    GROUP BY series_id
    ON CONFLICT (series_id, day) DO UPDATE SET avg = excluded.avg, min = excluded.min, max = excluded.max,
                                               cnt = excluded.cnt
""")


def engine_for(main: Engine) -> Engine:
    """GLODRIK_METRICS_DATABASE_URL's engine, or Glodrik's own."""
    url = secret_env("GLODRIK_METRICS_DATABASE_URL")
    return create_engine(url, pool_pre_ping=True, pool_size=3) if url else main


def ensure_schema(engine: Engine) -> None:
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SCHEMA_LOCK})
        for statement in DDL:
            c.execute(text(statement))


def _day(d: date) -> datetime:
    return datetime(d.year, d.month, d.day, tzinfo=UTC)


def ensure_partitions(engine: Engine, days: list[date]) -> None:
    with engine.begin() as c:
        c.execute(text("SELECT pg_advisory_xact_lock(:k)"), {"k": SCHEMA_LOCK})  # writers and the keeper alike
        for d in days:
            start, end = _day(d), _day(d) + timedelta(days=1)
            for table in TABLES:
                c.execute(
                    text(
                        f"CREATE TABLE IF NOT EXISTS metrics.{table}_{d:%Y%m%d} PARTITION OF metrics.{table} "
                        f"FOR VALUES FROM ('{start.isoformat()}') TO ('{end.isoformat()}')"
                    )
                )


def drop_expired(engine: Engine, keep_days: dict[str, int], today: date) -> list[str]:
    """Drops each table's partitions of days older than its retention; the names dropped."""
    dropped = []
    with engine.begin() as c:
        rows = (
            c.execute(
                text("""SELECT c.relname FROM pg_inherits i JOIN pg_class c ON c.oid = i.inhrelid
                                 JOIN pg_class p ON p.oid = i.inhparent JOIN pg_namespace n ON n.oid = p.relnamespace
                                 WHERE n.nspname = 'metrics'""")
            )
            .scalars()
            .all()
        )
        for name in rows:
            table, _, day = name.rpartition("_")
            if table not in keep_days or not day.isdigit():
                continue
            if datetime.strptime(day, "%Y%m%d").date() < today - timedelta(days=keep_days[table]):
                c.execute(text(f"DROP TABLE metrics.{name}"))
                dropped.append(name)
    return dropped


class Store:
    """Writes batches of points and rolls them up; answers the graphs' queries."""

    def __init__(self, engine: Engine) -> None:
        self.engine = engine
        self.series: dict[tuple, int] = {}
        self.partitions: set[date] = set()
        self.seen_at = 0.0  # when last_seen was last brought up to date
        self.seen: set[int] = set()  # the series written since

    def _series_ids(self, c, batch: dict) -> list[int]:
        ids = []
        for p in batch["points"]:
            labels = json.dumps(p.get("l") or {}, sort_keys=True)
            key = (batch["component"], batch["instance"], p["n"], labels)
            sid = self.series.get(key)
            if sid is None:
                sid = c.execute(
                    text("""
                    INSERT INTO metrics.series (component, instance, name, labels, unit)
                    VALUES (:c, :i, :n, CAST(:l AS jsonb), :u)
                    ON CONFLICT (component, instance, name, labels) DO UPDATE SET last_seen = now(), unit = :u
                    RETURNING id"""),
                    {"c": key[0], "i": key[1], "n": key[2], "l": labels, "u": p.get("u") or ""},
                ).scalar_one()
                self.series[key] = sid
            ids.append(sid)
        return ids

    def write(self, batches: list[dict]) -> int:
        """Stores each point in its 15 s slot (by when the batch was collected); the points written."""
        rows: list[dict[str, Any]] = []
        days = set()
        with self.engine.begin() as c:
            for batch in batches:
                at = datetime.fromtimestamp(batch["at"], UTC)
                hour = at.replace(minute=0, second=0, microsecond=0)
                slot = int((at - hour).total_seconds() // 15) + 1
                days.add(hour.date())
                for sid, p in zip(self._series_ids(c, batch), batch["points"], strict=True):
                    if p.get("v") is not None:
                        rows.append({"s": sid, "h": hour, "slot": slot, "v": float(p["v"])})
        if days - self.partitions:
            ensure_partitions(self.engine, sorted(days - self.partitions))
            self.partitions |= days
        if rows:
            with self.engine.begin() as c:
                c.execute(WRITE_SQL, rows)
                self.seen |= {r["s"] for r in rows}
                if time.time() - self.seen_at >= 60:  # the graphs offer what reported lately
                    c.execute(
                        text("UPDATE metrics.series SET last_seen = now() WHERE id = ANY(:ids)"),
                        {"ids": sorted(self.seen)},
                    )
                    self.seen, self.seen_at = set(), time.time()
        return len(rows)

    def roll_up_minutes(self, hour: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(MINUTES_SQL, {"hour": hour})

    def roll_up_hours(self, day: datetime) -> None:
        with self.engine.begin() as c:
            c.execute(HOURS_SQL, {"day": day})

    def connections(self, since: datetime) -> dict[str, dict]:
        """The brokers' connections per gateway (its id, or "direct") since then, from every worker's figures:
        {gateway: {result: count, ..., "last": when}}. A 15 s slot holds a rate per second, so 15 times it is
        about the slot's count."""
        with self.engine.connect() as c:
            rows = c.execute(
                text("""
                SELECT s.labels->>'gateway' AS gateway, s.labels->>'result' AS result, sum(u.v) AS rate,
                       max(t.hour + (u.i - 1) * interval '15 seconds') AS last
                FROM metrics.series s JOIN metrics.s15 t ON t.series_id = s.id,
                     unnest(t.vals) WITH ORDINALITY u(v, i)
                WHERE s.component = 'worker' AND s.name = 'glodrik.broker.connections'
                  AND t.hour >= :since - interval '1 hour' AND u.v > 0
                  AND t.hour + (u.i - 1) * interval '15 seconds' >= :since
                GROUP BY 1, 2"""),
                {"since": since},
            ).all()
        out: dict[str, dict] = {}
        for gateway, result, rate, last in rows:
            g = out.setdefault(gateway or "direct", {"last": None})
            g[result] = g.get(result, 0) + max(1, round(rate * 15))
            g["last"] = max(filter(None, (g["last"], last)), default=None)
        return out

    def list_series(self, component: str | None = None) -> list[dict]:
        with self.engine.connect() as c:
            rows = (
                c.execute(
                    text("""SELECT component, instance, name, labels, unit, last_seen FROM metrics.series
                                     WHERE CAST(:c AS text) IS NULL OR component = :c
                                     ORDER BY component, instance, name"""),
                    {"c": component},
                )
                .mappings()
                .all()
            )
        return [dict(r) for r in rows]

    def query(
        self,
        component: str,
        instance: str | None,
        names: str | list[str],
        start: datetime,
        end: datetime,
        labels: dict[str, str] | None = None,
    ) -> list[dict]:
        """The series of figures between start and end, at the resolution the span calls for: 15 s up to a day,
        minutes up to a week, hours beyond. instance None: every instance's (a gateway's figures from all workers);
        labels: only series with these. Each: {name, instance, labels, unit, resolution, points: [[time, avg, min,
        max]]}."""
        names = [names] if isinstance(names, str) else list(names)
        span = end - start
        resolution = (
            "15s" if span <= timedelta(days=1, minutes=5) else "1m" if span <= timedelta(days=7, hours=1) else "1h"
        )
        with self.engine.connect() as c:
            series = (
                c.execute(
                    text("""SELECT id, name, instance, labels, unit FROM metrics.series
                                       WHERE component = :c AND (CAST(:i AS text) IS NULL OR instance = :i)
                                         AND name = ANY(:n) AND labels @> CAST(:l AS jsonb)
                                       ORDER BY name, instance, labels::text"""),
                    {"c": component, "i": instance, "n": names, "l": json.dumps(labels or {})},
                )
                .mappings()
                .all()
            )
            out = []
            for s in series:
                if resolution == "15s":
                    rows = c.execute(
                        text("""
                        SELECT t.hour + (u.i - 1) * interval '15 seconds' AS at, u.v, u.v, u.v
                        FROM metrics.s15 t, unnest(t.vals) WITH ORDINALITY u(v, i)
                        WHERE t.series_id = :s AND t.hour >= :start - interval '1 hour' AND t.hour < :end
                          AND u.v IS NOT NULL ORDER BY 1"""),
                        {"s": s["id"], "start": start, "end": end},
                    ).all()
                else:
                    table, col, step = ("m1", "hour", "1 minute") if resolution == "1m" else ("h1", "day", "1 hour")
                    rows = c.execute(
                        text(f"""
                        SELECT t.{col} + (u.i - 1) * interval '{step}' AS at, u.a, u.mn, u.mx
                        FROM metrics.{table} t, unnest(t.avg, t.min, t.max, t.cnt) WITH ORDINALITY u(a, mn, mx, c, i)
                        WHERE t.series_id = :s AND t.{col} >= :start - interval '1 day' AND t.{col} < :end
                          AND u.c > 0 ORDER BY 1"""),  # noqa: S608
                        {"s": s["id"], "start": start, "end": end},
                    ).all()
                points = [[r[0].isoformat(), r[1], r[2], r[3]] for r in rows if start <= r[0] <= end]
                out.append(
                    {
                        "name": s["name"],
                        "instance": s["instance"],
                        "labels": s["labels"],
                        "unit": s["unit"],
                        "resolution": resolution,
                        "points": points,
                    }
                )
        return out


def push(v: valkey.Valkey, prefix: str):
    """A metricpoints sink: each batch onto <prefix>:metrics for the store's writers."""
    stream = f"{prefix}:metrics"

    def sink(batch: dict) -> None:
        v.xadd(stream, {"batch": json.dumps(batch)}, maxlen=MAXLEN, approximate=True)

    return sink


class Writer(threading.Thread):
    """Takes batches from <prefix>:metrics and writes them; API instances share them as a consumer group."""

    def __init__(self, store: Store, v: valkey.Valkey, prefix: str) -> None:
        super().__init__(name="glodrik-metrics-writer", daemon=True)
        self.store, self.v, self.stream = store, v, f"{prefix}:metrics"
        self.consumer = f"{socket.gethostname()}-{os.getpid()}"
        self.stopping = threading.Event()

    def ensure_group(self) -> None:
        try:
            self.v.xgroup_create(self.stream, METRICS_GROUP, id="0", mkstream=True)
        except valkey.ResponseError as e:
            if "BUSYGROUP" not in str(e):
                raise

    def run(self) -> None:
        while not self.stopping.is_set():
            try:
                self.ensure_group()
                _, claimed, _ = self.v.xautoclaim(
                    self.stream, METRICS_GROUP, self.consumer, min_idle_time=60_000, count=200
                )
                batches = [claimed] if claimed else []
                resp = self.v.xreadgroup(METRICS_GROUP, self.consumer, {self.stream: ">"}, count=200, block=1000)
                batches += [entries for _stream, entries in resp or []]
                for entries in batches:
                    self.store.write([json.loads(f[b"batch"]) for _id, f in entries])
                    self.v.xack(self.stream, METRICS_GROUP, *[eid for eid, _ in entries])
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("the metrics store's writer failed, retrying")
                self.stopping.wait(5)

    def stop(self) -> None:
        self.stopping.set()


class Keeper(threading.Thread):
    """The store's upkeep, by the API instance holding <prefix>:metrics:lock: PostgreSQL and Valkey sampled every
    interval, minutes rolled up every minute, hours every ten minutes, partitions and expiry every hour."""

    def __init__(
        self,
        store: Store,
        v: valkey.Valkey,
        prefix: str,
        instance: str,
        retention,
        sample_engine: Engine,
        interval: float = 15.0,
    ) -> None:
        super().__init__(name="glodrik-metrics-keeper", daemon=True)
        self.store, self.v, self.prefix, self.instance = store, v, prefix, instance
        self.retention = retention  # () -> {"s15": days, "m1": days, "h1": days}: the settings' current values
        self.sample_engine, self.interval = sample_engine, interval
        self.lock = f"{prefix}:metrics:lock"
        self.sink = push(v, prefix)
        self.stopping = threading.Event()
        self.last = {"minutes": 0.0, "hours": 0.0, "upkeep": 0.0}
        self.previous: dict = {}

    def holds_lock(self) -> bool:
        if self.v.set(self.lock, self.instance, nx=True, ex=LOCK_SECONDS):
            return True
        if (self.v.get(self.lock) or b"").decode() == self.instance:
            self.v.expire(self.lock, LOCK_SECONDS)
            return True
        return False

    def run(self) -> None:
        while not self.stopping.wait(0 if not any(self.last.values()) else self.interval):
            try:
                if self.holds_lock():
                    self.tick(time.time())
            except Exception:  # noqa: BLE001 - keep the thread alive, retry
                log.exception("the metrics store's upkeep failed, retrying")

    def tick(self, now: float) -> None:
        self.sample(now)
        at = datetime.fromtimestamp(now, UTC)
        hour = at.replace(minute=0, second=0, microsecond=0)
        if now - self.last["upkeep"] >= 3600:
            today = at.date()
            ensure_partitions(self.store.engine, [today, today + timedelta(days=1), today + timedelta(days=2)])
            self.store.partitions |= {today, today + timedelta(days=1), today + timedelta(days=2)}
            for name in drop_expired(self.store.engine, self.retention(), today):
                log.info("metrics: dropped %s", name)
            self.last["upkeep"] = now
        if now - self.last["minutes"] >= 60:
            self.store.roll_up_minutes(hour)
            if at.minute < 2:  # the hour just closed, complete
                self.store.roll_up_minutes(hour - timedelta(hours=1))
            self.last["minutes"] = now
        if now - self.last["hours"] >= 600:
            day = hour.replace(hour=0)
            self.store.roll_up_hours(day)
            if at.hour == 0 and at.minute < 15:
                self.store.roll_up_hours(day - timedelta(days=1))
            self.last["hours"] = now

    def _rate(self, key: str, value: float, now: float) -> float | None:
        before = self.previous.get(key)
        self.previous[key] = (value, now)
        if before is None or now <= before[1] or value < before[0]:
            return None
        return (value - before[0]) / (now - before[1])

    def sample(self, now: float) -> None:
        """PostgreSQL's and Valkey's figures, as points of their components."""
        with self.sample_engine.connect() as c:
            db = (
                c.execute(
                    text("""
                SELECT (SELECT count(*) FROM pg_stat_activity WHERE datname = current_database()) AS connections,
                       xact_commit + xact_rollback AS transactions, blks_hit, blks_read,
                       pg_database_size(current_database()) AS size
                FROM pg_stat_database WHERE datname = current_database()""")
                )
                .mappings()
                .one()
            )
        url = self.sample_engine.url
        pg = [
            {"n": "postgresql.connections", "u": "{connection}", "l": {}, "v": db["connections"]},
            {"n": "postgresql.size", "u": "By", "l": {}, "v": db["size"]},
        ]
        tps = self._rate("transactions", db["transactions"], now)
        if tps is not None:
            pg.append({"n": "postgresql.transactions", "u": "{transaction}/s", "l": {}, "v": tps})
        hit, read = self._rate("hit", db["blks_hit"], now), self._rate("read", db["blks_read"], now)
        if hit is not None and read is not None and hit + read > 0:
            pg.append({"n": "postgresql.cache_hit_ratio", "u": "1", "l": {}, "v": hit / (hit + read)})
        self.sink(
            {"component": "postgresql", "instance": f"{url.host or 'local'}/{url.database}", "at": now, "points": pg}
        )

        info = self.v.info()
        vk = [
            {"n": "valkey.memory.used", "u": "By", "l": {}, "v": info.get("used_memory", 0)},
            {"n": "valkey.operations", "u": "{operation}/s", "l": {}, "v": info.get("instantaneous_ops_per_sec", 0)},
            {"n": "valkey.clients", "u": "{client}", "l": {}, "v": info.get("connected_clients", 0)},
        ]
        for stream, label in ((f"{self.prefix}:events", "events"), (f"{self.prefix}:metrics", "metrics")):
            try:
                waiting = sum(g.get("lag") or 0 for g in self.v.xinfo_groups(stream))
            except valkey.ResponseError:
                continue
            vk.append({"n": "glodrik.stream.waiting", "u": "{entry}", "l": {"stream": label}, "v": waiting})
        conn = self.v.connection_pool.connection_kwargs
        self.sink(
            {
                "component": "valkey",
                "instance": f"{conn.get('host', 'local')}:{conn.get('port', 6379)}",
                "at": now,
                "points": vk,
            }
        )

    def stop(self) -> None:
        self.stopping.set()


def safe_url(engine: Engine) -> str:
    """Where the store is, without the password."""
    return make_url(str(engine.url)).render_as_string(hide_password=True)
