# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A git project's commits for the workers that didn't sync them: they get a job's commit from the API, as a tar.gz
of what the job's directory gets. Workers in zones (GLODRIK_WORKER_ZONE) get every commit this way.

The worker that synced the commit makes the archive when the API asks in its heartbeat's answer (Maker: archives,
one at a time in a thread), from its clone as a job's extraction would (projects.extract), and sends it. A worker
without the commit downloads it for each job (runner.fetch_commit), checks its SHA-256 and unpacks it with tarfile's
"data" filter."""

from __future__ import annotations

import hashlib
import logging
import shutil
import tarfile
import tempfile
import threading
import time
from collections.abc import Callable
from pathlib import Path
from typing import Any

from . import projects
from .spec import parse_submodules

log = logging.getLogger("glodrik.archives")

RETRY_SECONDS = 600  # a commit this worker couldn't send: asked again after this


class ArchiveError(Exception):
    pass


def _reset(info: tarfile.TarInfo) -> tarfile.TarInfo:
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def pack(src: Path, dest: Path) -> str:
    """src's content as a tar.gz at dest; returns its SHA-256."""
    with tarfile.open(dest, "x:gz", compresslevel=6) as tar:
        for child in sorted(src.iterdir()):
            tar.add(child, arcname=child.name, filter=_reset)
    digest = hashlib.sha256()
    with dest.open("rb") as f:
        while chunk := f.read(1024 * 1024):
            digest.update(chunk)
    return digest.hexdigest()


def unpack(archive: Path, dest: Path) -> None:
    """The archive into dest (which must not exist yet)."""
    dest.mkdir(mode=0o700)
    try:
        with tarfile.open(archive, "r:gz") as tar:
            tar.extractall(dest, filter="data")
    except (tarfile.TarError, OSError) as e:
        raise ArchiveError(f"the project's archive from the API can't be unpacked: {e}") from None


def make(item: dict, ee_uid: int, send: Callable[[str, str, str, Path], None]) -> None:
    """Extracts the commit as a job would and sends it with send(project_id, revision, sha256, path)."""
    project_id, revision = str(item["project_id"]), item["revision"]
    # Beside the clones, on disk: the job root is a tmpfs, and archives may hold large LFS files.
    projects.cache_root().mkdir(parents=True, exist_ok=True)
    tmp = Path(tempfile.mkdtemp(prefix="archive-", dir=projects.cache_root()))
    try:
        content = tmp / "content"
        missing = projects.extract(
            project_id,
            revision,
            content,
            ee_uid,
            parse_submodules(item.get("submodules") or [], "submodules"),
            bool(item.get("lfs")),
        )
        if missing:
            log.warning("project %s: %d LFS files of %s stay pointer files", project_id, len(missing), revision[:12])
        path = tmp / "archive.tar.gz"
        sha = pack(content, path)
        send(project_id, revision, sha, path)
        log.info(
            "project %s: sent commit %s for other workers (%d bytes)", project_id, revision[:12], path.stat().st_size
        )
    finally:
        shutil.rmtree(tmp, ignore_errors=True)


class Maker(threading.Thread):
    """Makes and sends the archives the heartbeat's answer asks for, one at a time."""

    def __init__(self, ee_uid: int, send: Callable[[str, str, str, Path], None]) -> None:
        super().__init__(name="glodrik-archives", daemon=True)
        self.ee_uid, self.send = ee_uid, send
        self.lock = threading.Lock()
        self.wake = threading.Event()
        self.stopping = threading.Event()
        self.queue: dict[tuple[str, str], dict] = {}
        self.failed: dict[tuple[str, str], float] = {}  # monotonic time of the last failure

    def request(self, items: list[dict[str, Any]]) -> None:
        now = time.monotonic()
        with self.lock:
            for item in items:
                key = (str(item["project_id"]), item["revision"])
                if now - self.failed.get(key, -RETRY_SECONDS) >= RETRY_SECONDS:
                    self.queue.setdefault(key, item)
        if self.queue:
            self.wake.set()

    def run(self) -> None:
        for leftover in projects.cache_root().glob("archive-*"):  # of a worker stopped while it made one
            shutil.rmtree(leftover, ignore_errors=True)
        while not self.stopping.is_set():
            self.wake.wait(30)
            self.wake.clear()
            while not self.stopping.is_set():
                with self.lock:
                    if not self.queue:
                        break
                    key = next(iter(self.queue))
                    item = self.queue[key]
                try:
                    make(item, self.ee_uid, self.send)
                except Exception as e:  # noqa: BLE001 - the API asks again; a failure waits RETRY_SECONDS
                    log.warning("project %s: couldn't send commit %s for other workers: %s", key[0], key[1][:12], e)
                    self.failed[key] = time.monotonic()
                with self.lock:
                    self.queue.pop(key, None)

    def stop(self) -> None:
        self.stopping.set()
        self.wake.set()
