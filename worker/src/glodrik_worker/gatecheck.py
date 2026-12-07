# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Checking gateways (docs: design/workers.md, "Gateway checks").

A check is a TCP connection to the gateway and its sshd's greeting ("SSH-2.0-..."): no login, so it needs no
certificate, and it proves that an sshd answers on that address, from this worker's host. The brokers connect from
the same host, so they take the same way.

With every heartbeat (15 s) the worker checks the gateways the API's last answer named (those it connects to
directly) and sends the results with the heartbeat (Checker); each check is also a metric (telemetry.py:
glodrik.gateway.up, glodrik.gateway.check.duration). Before a job's broker starts, the gateways its hosts use are
checked again (down), and the job doesn't start if one can't be reached.
"""

from __future__ import annotations

import socket
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass

from . import telemetry

TIMEOUT = 5.0  # seconds, for the connection and the greeting together
GREETING_MAX = 255  # an SSH greeting is one line of at most 255 bytes (RFC 4253)


@dataclass(frozen=True)
class Result:
    ok: bool
    error: str | None = None  # why not, in a few words
    seconds: float | None = None  # until the greeting came


def check(address: str, port: int, timeout: float = TIMEOUT) -> Result:
    """Connects to the gateway and reads its sshd's greeting."""
    started = time.monotonic()
    data = b""
    try:
        with socket.create_connection((address, port), timeout=timeout) as sock:
            while b"\n" not in data and len(data) < GREETING_MAX:
                sock.settimeout(max(0.1, timeout - (time.monotonic() - started)))
                chunk = sock.recv(GREETING_MAX)
                if not chunk:
                    break
                data += chunk
    except socket.gaierror:
        return Result(False, "name not resolved")
    except ConnectionRefusedError:
        return Result(False, "connection refused")
    except TimeoutError:
        return Result(False, "no SSH answer" if data else "timed out")
    except OSError as e:
        return Result(False, (e.strerror or str(e) or "connection failed").lower()[:255])
    if not data.startswith(b"SSH-"):
        return Result(False, "no SSH answer")
    return Result(True, seconds=round(time.monotonic() - started, 4))


# The latest check of each gateway (its id), as the glodrik.gateway.up metric reports them: one per process.
_LATEST: dict[str, Result] = {}
telemetry.observe_gateways(lambda: {gid: r.ok for gid, r in _LATEST.items()})


class Checker:
    """The gateways to check (targets: [{id, address, port}], from the heartbeat's answer) and their latest
    results."""

    def __init__(self) -> None:
        self.targets: list[dict] = []
        self.latest: dict[str, Result] = {}

    def run(self) -> list[dict]:
        """Checks every target at once; the results as the heartbeat sends them."""
        targets = [t for t in self.targets if t.get("id") and t.get("address")]
        if not targets:
            self.latest = {}
            _LATEST.clear()
            return []
        with ThreadPoolExecutor(max_workers=min(16, len(targets)), thread_name_prefix="glodrik-gatecheck") as pool:
            results = list(pool.map(lambda t: check(str(t["address"]), int(t.get("port") or 2222)), targets))
        self.latest = {str(t["id"]): r for t, r in zip(targets, results, strict=True)}
        _LATEST.clear()
        _LATEST.update(self.latest)
        for gid, r in self.latest.items():
            if r.ok and r.seconds is not None:
                telemetry.GATEWAY_CHECK.record(r.seconds, {"gateway": gid})
        return [
            {"gateway_id": gid, "ok": r.ok, "error": r.error, "seconds": r.seconds} for gid, r in self.latest.items()
        ]


def down(gateways) -> str | None:
    """Why the first of these gateways (spec.Gateway, those connected to directly) can't be reached, or None."""
    for g in gateways:
        r = check(g.address, g.port)
        if not r.ok:
            return f"gateway {g.label or g.name} ({g.address}:{g.port}) can't be reached from this worker: {r.error}"
    return None
