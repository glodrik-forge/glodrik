# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The frontend container's first process (docs: design/observability.md, "Glodrik's metrics store"): starts nginx,
passes signals on to it, ends with it, and every GLODRIK_METRICS_INTERVAL seconds (15) reports the container's CPU
and memory (its cgroup) and nginx's connections and requests (stub_status) to the API.

Both go through nginx's internal server on 127.0.0.1:8081 (nginx/nginx.conf): /status is stub_status, /report is
forwarded to the API's POST /api/frontends/report with this frontend's host name. Only the standard library.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import threading
import time
import urllib.request

CGROUP = "/sys/fs/cgroup"
STATUS = os.environ.get("GLODRIK_FRONTEND_STATUS_URL", "http://127.0.0.1:8081")
VERSION = "/opt/glodrik-frontend/version"  # written by the image's build
NGINX = ["nginx", "-c", "/etc/nginx/nginx.conf", "-e", "/dev/stderr", "-g", "daemon off;"]


def interval() -> float:
    try:
        return max(1.0, float(os.environ.get("GLODRIK_METRICS_INTERVAL", "15")))
    except ValueError:
        return 15.0


def parse_status(text: str) -> dict:
    """nginx's stub_status: active, reading, writing, waiting and the requests counted since it started."""
    lines = text.splitlines()
    counts = lines[2].split()
    rww = lines[3].split()
    return {
        "active": int(lines[0].split(":")[1]),
        "requests": int(counts[2]),
        "reading": int(rww[1]),
        "writing": int(rww[3]),
        "waiting": int(rww[5]),
    }


def cpus(cpu_max: str | None) -> float:
    """The CPUs the container may use: its quota (cpu.max), otherwise those it may run on."""
    if cpu_max:
        quota, _, period = cpu_max.strip().partition(" ")
        if quota != "max" and period:
            return max(int(quota) / int(period), 0.01)
    try:
        return float(len(os.sched_getaffinity(0)))
    except AttributeError:
        return float(os.cpu_count() or 1)


def memory(current: str, stat: str) -> int:
    """The working set: memory in use less inactive file cache, which the kernel takes back first."""
    inactive = next((int(line.split()[1]) for line in stat.splitlines() if line.startswith("inactive_file ")), 0)
    return max(int(current) - inactive, 0)


def _read(path: str) -> str | None:
    try:
        with open(path) as f:
            return f.read()
    except OSError:
        return None


class Reporter:
    def __init__(self) -> None:
        self.previous: dict[str, tuple[float, float]] = {}  # counter: (value, when)

    def rate(self, key: str, value: float, now: float) -> float | None:
        before = self.previous.get(key)
        self.previous[key] = (value, now)
        if before is None or now <= before[1] or value < before[0]:
            return None
        return (value - before[0]) / (now - before[1])

    def points(self, now: float, status: str | None, cgroup: dict[str, str | None]) -> list[dict]:
        out = []
        stat = cgroup.get("cpu.stat")
        usage = next(
            (int(line.split()[1]) for line in (stat or "").splitlines() if line.startswith("usage_usec ")), None
        )
        if usage is not None:
            seconds = self.rate("cpu", usage / 1e6, now)
            if seconds is not None:
                out.append(
                    {"n": "container.cpu.utilization", "u": "1", "l": {}, "v": seconds / cpus(cgroup.get("cpu.max"))}
                )
        if cgroup.get("memory.current"):
            out.append(
                {
                    "n": "container.memory.usage",
                    "u": "By",
                    "l": {},
                    "v": memory(cgroup["memory.current"] or "0", cgroup.get("memory.stat") or ""),
                }
            )
        if status:
            s = parse_status(status)
            for state in ("reading", "writing", "waiting"):
                out.append({"n": "nginx.connections", "u": "{connection}", "l": {"state": state}, "v": s[state]})
            requests = self.rate("requests", s["requests"], now)
            if requests is not None:
                out.append({"n": "nginx.requests", "u": "{request}/s", "l": {}, "v": requests})
        return out

    def report(self) -> None:
        now = time.time()
        try:
            with urllib.request.urlopen(f"{STATUS}/status", timeout=5) as r:  # noqa: S310
                status = r.read().decode()
        except OSError:
            status = None
        cgroup = {name: _read(f"{CGROUP}/{name}") for name in ("cpu.stat", "cpu.max", "memory.current", "memory.stat")}
        body = json.dumps(
            {"at": now, "version": (_read(VERSION) or "").strip(), "points": self.points(now, status, cgroup)}
        ).encode()
        req = urllib.request.Request(  # noqa: S310
            f"{STATUS}/report", data=body, method="POST", headers={"Content-Type": "application/json"}
        )
        with urllib.request.urlopen(req, timeout=10):  # noqa: S310
            pass


def report_forever(stopping: threading.Event) -> None:
    reporter, failing = Reporter(), False
    while not stopping.wait(interval()):
        try:
            reporter.report()
            failing = False
        except Exception as e:  # noqa: BLE001 - the API may be away for a while; never stop serving for graphs
            if not failing:
                print(f"glodrik-frontend: figures not reported ({e}), retrying", file=sys.stderr, flush=True)
            failing = True


def main() -> int:
    nginx = subprocess.Popen(NGINX + sys.argv[1:])
    for sig in (signal.SIGTERM, signal.SIGINT, signal.SIGQUIT, signal.SIGHUP):
        signal.signal(sig, lambda signum, _frame: nginx.send_signal(signum))
    stopping = threading.Event()
    threading.Thread(target=report_forever, args=(stopping,), daemon=True, name="report").start()
    code = nginx.wait()
    stopping.set()
    return code


if __name__ == "__main__":
    sys.exit(main())
