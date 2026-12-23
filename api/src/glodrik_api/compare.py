# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Comparing two runs.

Tasks are matched by play, task name and how often that pair ran before in the run, not by task uuid: uuids change
between runs, and names stay when lines move. Each host's result of a task comes from the task's runner_on_* event,
as the recap counts it (summaries.RESULT_EVENTS). What differs in how the runs were launched comes with it.
"""

from __future__ import annotations

import json
from collections import defaultdict
from typing import Any

from sqlalchemy import select, text

from . import models as m
from . import summaries

CELL_SQL = text("""
    SELECT task_uuid, host, status, duration,
           coalesce(task, data->'event_data'->>'task') AS task,
           data->'event_data'->>'play' AS play,
           data->'event_data'->>'task_path' AS task_path,
           action
    FROM job_events
    WHERE job_id = :job_id AND status IS NOT NULL AND event = ANY(:events)
    ORDER BY counter
""")
COUNTS = ("ok", "changed", "failed", "ignored", "unreachable", "skipped")


def _tasks(session, job: m.Job) -> tuple[list[tuple], dict[tuple, dict], dict[tuple, dict[str, tuple]]]:
    """The run's tasks in the order they first reported, by key (play, task, occurrence), with each host's
    (status, duration) per task."""
    order: list[tuple] = []
    info: dict[tuple, dict] = {}
    results: dict[tuple, dict[str, tuple]] = defaultdict(dict)
    key_of: dict[str, tuple] = {}
    seen: dict[tuple, int] = defaultdict(int)
    rows = session.execute(CELL_SQL, {"job_id": job.id, "events": sorted(summaries.RESULT_EVENTS)})
    for r in rows:
        key = key_of.get(r.task_uuid) if r.task_uuid else None
        if key is None:
            pair = (r.play or "", r.task or "")
            key = (*pair, seen[pair])
            seen[pair] += 1
            if r.task_uuid:
                key_of[r.task_uuid] = key
            order.append(key)
            info[key] = {
                "play": r.play,
                "task": r.task,
                "task_path": summaries.task_path(r.task_path),
                "action": r.action,
                "uuid": r.task_uuid,
            }
        if r.host:
            results[key][r.host] = (r.status, r.duration)
    return order, info, results


def _merge(a: list[tuple], b: list[tuple]) -> list[tuple]:
    """A's tasks in their order, each of B's own after the task it followed in B."""
    out = list(a)
    have = set(a)
    previous = None
    for key in b:
        if key not in have:
            at = out.index(previous) + 1 if previous is not None else 0
            out.insert(at, key)
            have.add(key)
        previous = key
    return out


def _host_counts(session, job: m.Job) -> dict[str, dict[str, int]]:
    if job.summarized_at is not None:
        rows = session.scalars(select(m.JobHostSummary).where(m.JobHostSummary.job_id == job.id)).all()
        return {h.host: {c: getattr(h, c) for c in COUNTS} for h in rows}
    return {host: {c: getattr(h, c) for c in COUNTS} for host, h in summaries.compute(session, job.id).hosts.items()}


def _short(value: Any) -> str | None:
    if value is None:
        return None
    return value if isinstance(value, str) else json.dumps(value, sort_keys=True)


def _on(v: bool) -> str | None:
    """An option that's off by default: "on", or None (as the job page leaves it out)."""
    return "on" if v else None


def differences(session, a: m.Job, b: m.Job) -> list[dict]:
    """How the runs were launched differently: [{field, label, a, b}], extra variables one by one."""

    def inventory(j: m.Job) -> str | None:
        inv = session.get(m.Inventory, j.inventory_id) if j.inventory_id else None
        return inv.name if inv else None

    fields = [
        ("template", "Template", lambda j: j.template_name),
        ("playbook", "Playbook", lambda j: j.playbook),
        ("inventory", "Inventory", inventory),
        ("limit", "Limit", lambda j: j.limit),
        ("branch", "Branch", lambda j: j.project_branch),
        ("commit", "Commit", lambda j: j.project_revision),
        ("content", "Content commit", lambda j: j.project_content_revision),
        ("ee_image", "Execution environment", lambda j: j.ee_image),
        ("ee_digest", "Image digest", lambda j: j.ee_digest),
        (
            "strict_scope",
            "Strict scope",
            lambda j: None if j.strict_scope is None else ("on" if j.strict_scope else "off"),
        ),
        ("timeout", "Timeout", lambda j: f"{j.timeout_seconds} s" if j.timeout_seconds else None),
        ("job_tags", "Job tags", lambda j: j.job_tags or None),
        ("skip_tags", "Skip tags", lambda j: j.skip_tags or None),
        ("check_mode", "Job type", lambda j: "check" if j.check_mode else "run"),
        ("diff_mode", "Diff mode", lambda j: _on(j.diff_mode)),
        ("verbosity", "Verbosity", lambda j: f"-{'v' * j.verbosity}" if j.verbosity else None),
        ("forks", "Forks", lambda j: str(j.forks) if j.forks else None),
        ("start_at_task", "Start at task", lambda j: j.start_at_task or None),
        ("force_handlers", "Force handlers", lambda j: _on(j.force_handlers)),
        ("become", "Become", lambda j: _on(j.become)),
        ("fact_cache", "Fact cache", lambda j: _on(j.fact_cache)),
        ("secret_vars", "Secret survey answers", lambda j: ", ".join(sorted(j.secret_var_names or [])) or None),
        ("launched_by", "Launched by", lambda j: j.launched_by),
        ("trigger", "Trigger", lambda j: j.trigger),
        ("worker", "Worker", lambda j: j.worker),
    ]
    out = []
    for field, label, get in fields:
        va, vb = get(a), get(b)
        if va != vb:
            out.append({"field": field, "label": label, "a": va, "b": vb})
    ea, eb = a.extra_vars or {}, b.extra_vars or {}
    for key in sorted(set(ea) | set(eb)):
        if ea.get(key) != eb.get(key) or (key in ea) != (key in eb):
            out.append(
                {
                    "field": f"extra_vars.{key}",
                    "label": key,
                    "a": _short(ea.get(key)) if key in ea else None,
                    "b": _short(eb.get(key)) if key in eb else None,
                }
            )
    return out


def compare(session, a: m.Job, b: m.Job) -> dict:
    """The two runs' results side by side. cells: [task index, host index, A's status, A's duration, B's status,
    B's duration], a missing side null; compact, since a large run has tens of thousands."""
    order_a, info_a, res_a = _tasks(session, a)
    order_b, info_b, res_b = _tasks(session, b)
    order = _merge(order_a, order_b)
    counts_a, counts_b = _host_counts(session, a), _host_counts(session, b)
    hosts = sorted(set(counts_a) | set(counts_b) | {h for r in (*res_a.values(), *res_b.values()) for h in r})
    host_index = {h: i for i, h in enumerate(hosts)}
    tasks, cells = [], []
    for i, key in enumerate(order):
        ia, ib = info_a.get(key), info_b.get(key)
        first = ia or info_b[key]
        tasks.append(
            {
                "play": first["play"],
                "task": first["task"],
                "action": first["action"],
                "task_path": first["task_path"],
                "a": ia["uuid"] if ia else None,
                "b": ib["uuid"] if ib else None,
            }
        )
        ra, rb = res_a.get(key, {}), res_b.get(key, {})
        for host in sorted(set(ra) | set(rb), key=host_index.__getitem__):
            sa, sb = ra.get(host, (None, None)), rb.get(host, (None, None))
            cells.append([i, host_index[host], sa[0], _round(sa[1]), sb[0], _round(sb[1])])
    return {
        "differences": differences(session, a, b),
        "hosts": [{"host": h, "a": counts_a.get(h), "b": counts_b.get(h)} for h in hosts],
        "tasks": tasks,
        "cells": cells,
    }


def _round(d: float | None) -> float | None:
    return None if d is None else round(d, 2)
