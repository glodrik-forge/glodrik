# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The output of a job that is more than one ansible-runner run: a project sync, whose worker still reads the project
after the playbook, and a Library sync, with a run per batch of downloads and imports.

The runs' events become one play with one recap at the end, and what the worker does itself appears in it as tasks with
their result and duration, as events in ansible-runner's form (so the API, the statistics and the projects' progress
need to know nothing of it).
"""

from __future__ import annotations

import contextlib
import json
import uuid
from collections.abc import Callable, Iterator
from dataclasses import dataclass, field
from datetime import UTC, datetime

from .mask import Masker

HOST = "localhost"
WIDTH = 79
# playbook_on_stats' names, in the recap's order, and the recap's.
COUNTS = {
    "ok": "ok",
    "changed": "changed",
    "dark": "unreachable",
    "failures": "failed",
    "skipped": "skipped",
    "rescued": "rescued",
    "ignored": "ignored",
}


@dataclass
class Task:
    """What a task of the worker's says when it's done."""

    lines: list[str] = field(default_factory=list)
    changed: bool = False
    failed: bool = False  # it didn't work, but the job goes on (Ansible's ignore_errors)


def banner(text: str) -> str:
    return f"\r\n{text} ".ljust(WIDTH + 2, "*")


class Output:
    """Takes the runs' events (already masked) and passes them on; close() ends the output with the recap."""

    def __init__(self, on_event: Callable[[dict], None] | None, masker: Masker) -> None:
        self.on_event, self.masker = on_event, masker
        self.counter = 0
        self.play: dict = {}
        self.stats: dict | None = None  # the last run's recap, held back
        self.counts: dict[str, dict[str, int]] = {k: {} for k in (*COUNTS, "processed")}

    def __call__(self, ev: dict) -> None:
        event, data = ev.get("event"), ev.get("event_data") or {}
        if event == "playbook_on_stats":
            self.stats = ev
            for name, hosts in self.counts.items():
                for host, n in (data.get(name) or {}).items():
                    hosts[host] = hosts.get(host, 0) + n
            return
        if event in ("playbook_on_start", "playbook_on_play_start") and self.stats is not None:
            return  # a later run: its tasks go on in the same play
        if event == "playbook_on_play_start":
            self.play = {
                k: data[k] for k in ("playbook", "playbook_uuid", "play", "play_uuid", "play_pattern") if k in data
            }
        self._pass_on(ev)

    def _pass_on(self, ev: dict) -> None:
        self.counter += 1
        if self.on_event:
            self.on_event({**ev, "counter": self.counter})

    def _own(self, event: str, stdout: str, now: datetime, data: dict) -> None:
        ev = {
            "event": event,
            "uuid": str(uuid.uuid4()),
            "stdout": stdout,
            "created": now.isoformat(),
            "event_data": {**self.play, **data},
        }
        self._pass_on(self.masker.event(ev))

    @contextlib.contextmanager
    def task(self, name: str) -> Iterator[Task]:
        """A step of the worker's as a task of the play; an exception makes it a failed one and goes on up."""
        start = datetime.now(UTC)
        about = {"task": name, "task_uuid": str(uuid.uuid4())}
        self._own("playbook_on_task_start", banner(f"TASK [{name}]"), start, {**about, "name": name})
        task = Task()
        try:
            yield task
        except Exception as e:
            self._result(about, start, Task([str(e) or type(e).__name__], failed=True), ignored=False)
            raise
        self._result(about, start, task, ignored=task.failed)

    def _result(self, about: dict, start: datetime, task: Task, ignored: bool) -> None:
        end = datetime.now(UTC)
        msg = task.lines[0] if len(task.lines) == 1 else task.lines
        res = {"changed": task.changed, "msg": msg}
        if task.failed:
            text = f"fatal: [{HOST}]: FAILED! => {json.dumps(res, ensure_ascii=False)}"
            text += "\r\n...ignoring" if ignored else ""
        else:
            shown = json.dumps({"msg": msg}, indent=4, ensure_ascii=False).replace("\n", "\r\n")
            text = f"{'changed' if task.changed else 'ok'}: [{HOST}] => {shown}"
        timing = {"start": start.isoformat(), "end": end.isoformat(), "duration": (end - start).total_seconds()}
        data = {**about, "host": HOST, "res": res, **timing, **({"ignore_errors": True} if ignored else {})}
        self._own("runner_on_failed" if task.failed else "runner_on_ok", text, end, data)
        for name, counted in (
            ("ok", not task.failed or ignored),
            ("changed", task.changed and not task.failed),
            ("failures", task.failed and not ignored),
            ("ignored", ignored),
            ("processed", True),
        ):
            if counted:
                self.counts[name][HOST] = self.counts[name].get(HOST, 0) + 1

    def close(self) -> None:
        """The recap of everything; none if no run got to its own."""
        if self.stats is None:
            return
        lines = [banner("PLAY RECAP")]
        for host in sorted(self.counts["processed"]):
            tally = " ".join(f"{shown}={self.counts[name].get(host, 0):<4}" for name, shown in COUNTS.items())
            lines.append(f"{host:<26} : {tally}")
        ev, self.stats = self.stats, None
        data = {**(ev.get("event_data") or {}), **self.counts}
        self._pass_on({**ev, "stdout": "\r\n".join(lines), "event_data": data})
