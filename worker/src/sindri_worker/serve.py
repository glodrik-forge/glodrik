"""Worker loop: take jobs from the queue, run them, stream their events.

    python -m sindri_worker serve

For each job:
1. POST /api/internal/jobs/{id}/start; the API refuses unless the job is pending.
2. GET  /api/internal/jobs/{id}/spec; the job spec v1 with credentials.
3. Run it (runner.run). Each ansible-runner event, masked (mask.py), goes to the Valkey event
   stream as soon as it exists; the API stores them.
4. POST /api/internal/jobs/{id}/finish with status, rc, scope and how many
   events were sent.
5. Acknowledge the queue entry.

Settings: SINDRI_API_URL, SINDRI_WORKER_TOKEN, SINDRI_VALKEY_URL,
SINDRI_VALKEY_PREFIX (default "sindri"), SINDRI_WORKER_NAME (default
<hostname>-<pid>), SINDRI_WORKER_JOBS ("all", "syncs" or "playbooks",
default "all"), plus the runner's container settings and, for git projects,
SINDRI_SYNC_EE, SINDRI_PROJECT_CACHE, SINDRI_PROJECT_SOURCE,
SINDRI_PROJECT_SSH_KEY and SINDRI_PROJECT_PULL_TIMEOUT (projects.py). Gateway
certificates come from the API; SINDRI_DEV_CA is only for `run`.

Playbook jobs come from <prefix>:jobs, syncs from <prefix>:syncs. A worker
that doesn't take syncs also follows <prefix>:synced and copies each synced
project's clone from the sync worker (Copier).
"""

from __future__ import annotations

import json
import logging
import os
import signal
import socket
import threading
import urllib.error
import urllib.request
from dataclasses import asdict, dataclass

from pathlib import Path

import valkey

from . import projects, runner
from .mask import Masker
from .spec import SyncSpec, parse_any

log = logging.getLogger("sindri.worker")

JOB_GROUP = "workers"
STATUS = {"successful": "successful", "failed": "failed", "canceled": "canceled"}


class ApiError(RuntimeError):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(f"API answered {status}: {detail}")
        self.status = status


@dataclass
class Api:
    url: str
    token: str

    def _call(self, method: str, path: str, body: dict | None = None) -> dict:
        req = urllib.request.Request(
            f"{self.url.rstrip('/')}/api/internal{path}", method=method,
            data=json.dumps(body).encode() if body is not None else None,
            headers={"Authorization": f"Bearer {self.token}", "Content-Type": "application/json"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                return json.loads(r.read() or b"{}")
        except urllib.error.HTTPError as e:
            raise ApiError(e.code, e.read().decode(errors="replace")[:500]) from None

    def start(self, job_id: str, worker: str) -> bool:
        try:
            self._call("POST", f"/jobs/{job_id}/start", {"worker": worker})
            return True
        except ApiError as e:
            if e.status in (404, 409):
                return False
            raise

    def spec(self, job_id: str) -> dict:
        return self._call("GET", f"/jobs/{job_id}/spec")

    def finish(self, job_id: str, **fields) -> None:
        self._call("POST", f"/jobs/{job_id}/finish", fields)

    def certificate(self, job_id: str, public_key: str, destinations: list[str]) -> str:
        return self._call("POST", f"/jobs/{job_id}/certificate",
                          {"public_key": public_key, "destinations": destinations})["certificate"]


@dataclass
class ApiIssuer:
    """Has the API sign the job's gateway key; the CA never leaves the API."""
    api: Api

    def sign(self, public_key: Path, job_id: str, destinations: list[str]) -> Path:
        cert = public_key.with_name(public_key.name.removesuffix(".pub") + "-cert.pub")
        cert.write_text(self.api.certificate(job_id, public_key.read_text(), destinations))
        return cert


ROLES = {"all": ("jobs", "syncs"), "syncs": ("syncs",), "playbooks": ("jobs",)}


class Worker:
    def __init__(self, api: Api, v: valkey.Valkey, prefix: str, name: str, role: str = "all") -> None:
        if role not in ROLES:
            raise ValueError(f"SINDRI_WORKER_JOBS: one of {sorted(ROLES)}, not {role!r}")
        self.api, self.v, self.name, self.role = api, v, name, role
        self.queues = [f"{prefix}:{q}" for q in ROLES[role]]
        self.events = f"{prefix}:events"
        self.stopping = False

    def ensure_group(self) -> None:
        for stream in self.queues:
            try:
                self.v.xgroup_create(stream, JOB_GROUP, id="0", mkstream=True)
            except valkey.ResponseError as e:
                if "BUSYGROUP" not in str(e):
                    raise

    def run_job(self, job_id: str) -> None:
        if not self.api.start(job_id, self.name):
            log.info("job %s: not pending any more, skipped", job_id)
            return
        log.info("job %s: started", job_id)
        sent = 0
        masker = Masker([])

        def on_event(ev: dict) -> None:
            nonlocal sent
            self.v.xadd(self.events, {"job_id": job_id, "event": json.dumps(ev)},
                        maxlen=1_000_000, approximate=True)
            sent += 1

        try:
            spec = parse_any(self.api.spec(job_id))
            masker = Masker(spec.secrets())
            if isinstance(spec, SyncSpec):
                synced = runner.run_sync(spec, on_event=on_event)
                status = STATUS.get(synced.status, "error")
                self.api.finish(job_id, status=status, rc=synced.rc, ee_digest=synced.ee_digest,
                                event_count=sent, project_revision=synced.revision,
                                playbooks=synced.playbooks, error=synced.error,
                                project_submodules=[asdict(sm) for sm in synced.submodules],
                                project_source=projects.own_source())
                log.info("job %s: sync %s (%s, %d playbooks)", job_id, status, synced.revision,
                         len(synced.playbooks))
                return
            result = runner.run(spec, on_event=on_event, issuer=ApiIssuer(self.api))
            status = STATUS.get(result.status, "error")
            self.api.finish(job_id, status=status, rc=result.rc, ee_digest=result.ee_digest,
                            scope=result.scope, event_count=sent, error=result.error)
            log.info("job %s: %s (rc %s, %d events)", job_id, status, result.rc, sent)
        except Exception as e:  # noqa: BLE001 - reported to the API
            error = masker.text(f"{type(e).__name__}: {e}")
            log.error("job %s: %s", job_id, error)
            try:
                self.api.finish(job_id, status="error", error=error[:10000],
                                event_count=sent)
            except ApiError:
                log.exception("job %s: could not report the error", job_id)

    def serve(self) -> None:
        self.ensure_group()
        # Entries this worker read before a crash come first; their jobs are
        # running or finished by now, so start() refuses them and they're acknowledged.
        cursors = {q: "0" for q in self.queues}
        while not self.stopping:
            resp = self.v.xreadgroup(JOB_GROUP, self.name, cursors, count=1, block=2000)
            got = {s.decode() if isinstance(s, bytes) else s: e for s, e in (resp or [])}
            for stream in self.queues:
                entries = got.get(stream, [])
                if cursors[stream] == "0" and not entries:
                    cursors[stream] = ">"
                for entry_id, fields in entries:
                    self.run_job(fields[b"job_id"].decode())
                    self.v.xack(stream, JOB_GROUP, entry_id)


class Copier(threading.Thread):
    """Copies each synced project's clone from the sync worker right after the sync, so this worker
    has it without the sync worker later (docs: design/projects.md, "Several workers")."""

    def __init__(self, v: valkey.Valkey, prefix: str) -> None:
        super().__init__(name="sindri-copier", daemon=True)
        self.v, self.stream = v, f"{prefix}:synced"
        self.stopping = threading.Event()

    def run(self) -> None:
        last = "$"  # only syncs from now on; a commit missing later is copied at job start
        while not self.stopping.is_set():
            try:
                resp = self.v.xread({self.stream: last}, count=10, block=2000)
                for _stream, entries in resp or []:
                    for entry_id, fields in entries:
                        last = entry_id
                        self.copy({k.decode(): v.decode() for k, v in fields.items()})
            except Exception:  # noqa: BLE001 - keep copying later syncs
                log.exception("copier failed, retrying")
                self.stopping.wait(5)

    def copy(self, synced: dict) -> None:
        source, project_id = synced.get("source"), synced.get("project_id", "")
        if not source or source == projects.own_source():
            return
        try:
            projects.pull(project_id, source)
            log.info("project %s: copied commit %s from %s", project_id, synced.get("revision", "")[:12], source)
        except (projects.ProjectError, OSError) as e:
            log.warning("project %s: %s (jobs copy it when they need it)", project_id, e)

    def stop(self) -> None:
        self.stopping.set()


def main() -> None:
    logging.basicConfig(level=logging.INFO, format="%(asctime)s %(name)s: %(message)s")
    env = os.environ
    prefix = env.get("SINDRI_VALKEY_PREFIX", "sindri")
    worker = Worker(
        Api(env["SINDRI_API_URL"], env["SINDRI_WORKER_TOKEN"]),
        valkey.Valkey.from_url(env["SINDRI_VALKEY_URL"]),
        prefix,
        env.get("SINDRI_WORKER_NAME") or f"{socket.gethostname()}-{os.getpid()}",
        env.get("SINDRI_WORKER_JOBS", "all"),
    )
    if worker.role == "playbooks":
        Copier(valkey.Valkey.from_url(env["SINDRI_VALKEY_URL"]), prefix).start()

    def stop(_signum, _frame):
        log.info("stopping after the current job")
        worker.stopping = True

    signal.signal(signal.SIGTERM, stop)
    signal.signal(signal.SIGINT, stop)
    log.info("worker %s (%s) waiting for jobs", worker.name, worker.role)
    worker.serve()
