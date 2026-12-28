# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Which of a test run's hosts can't be reached, said before the playbook starts.

The broker connects to the planned hosts at once (for Windows hosts, its relay logs in to them). This waits until each
is up or has failed, and says for the failed ones where and with which credential it was tried, and why it failed. The
playbook runs anyway: it may create the hosts first, or do everything on localhost.
"""

from __future__ import annotations

import json
import time
from collections.abc import Callable
from pathlib import Path

from . import connection
from .spec import JobSpec, connection_settings, resolve

# Longer than the broker tries (30 s); with many hosts, those still connecting then aren't waited for.
TIMEOUT = 60.0
POLL = 0.25
SHOWN = 20


def connects(spec: JobSpec, host: str) -> bool:
    """Whether the broker connects to it: not with a local connection or one that Glodrik doesn't know."""
    kind = connection_settings(spec, host).get("connection", "ssh")
    return isinstance(kind, str) and kind != "local"


def wait(shared: Path, hosts: set[str], stop: Callable[[], bool], timeout: float = TIMEOUT) -> dict[str, str]:
    """The hosts whose connection failed, and why, once the broker has tried them all; stop: asked once a second."""
    deadline, asked = time.monotonic() + timeout, time.monotonic()
    failed: dict[str, str] = {}
    while True:
        try:
            states = json.loads((shared / "status.json").read_text()).get("hosts") or {}
        except OSError, ValueError:
            states = {}
        waiting = False
        for host in hosts - failed.keys():
            if states.get(host) == "connecting":
                waiting = True
            elif states.get(host) == "failed":
                try:
                    failed[host] = (shared / "err" / host).read_text().strip()
                except OSError:
                    waiting = True  # a pod's files come one after the other
        now = time.monotonic()
        if not waiting or now > deadline:
            return failed
        if now - asked >= 1:
            asked = now
            if stop():
                return failed
        time.sleep(POLL)


def refused(spec: JobSpec, hosts: set[str]) -> dict[str, str]:
    """The hosts the broker doesn't even try: a connection variable it can't read."""
    return {h: why for h in hosts if (why := connection.invalid(connection_settings(spec, h)))}


def message(spec: JobSpec, failed: dict[str, str], total: int) -> str:
    lines = [f"Glodrik can't connect to {len(failed)} of {total} host{'' if total == 1 else 's'}:"]
    for host in sorted(failed)[:SHOWN]:
        cred, gateway = resolve(spec, host)
        address, port = spec.hosts[host].address, connection.port(connection_settings(spec, host))
        where = [
            f"[{address}]:{port}" if ":" in address else f"{address}:{port}",
            f"credential {cred.label or cred.name}" if cred is not None else "no credential",
            *([f"gateway {gateway.label or gateway.name}"] if gateway is not None else []),
        ]
        lines.append(f"  {host} ({', '.join(where)}): {failed[host] or 'connection failed'}")
    if len(failed) > SHOWN:
        lines.append(f"  and {len(failed) - SHOWN} more")
    return "\n".join(lines)
