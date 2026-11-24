"""Glodrik connection broker.

Runs next to a job's execution environment (EE) and holds the job's SSH
credentials. For every host in the job's scope it keeps one authenticated
OpenSSH master connection, with its control socket in a directory shared with
the EE. Ansible in the EE only reuses these connections, so the EE never needs
an SSH key or password.

Input, /broker/broker.json:

    {"ssh_config": "/broker/ssh/config",
     "hosts": {"target9": {}, "delegate": {"password_file": "/broker/pw/ops"}}}

Output, in the shared directory (/cp, read-only for the EE):

    m/<host>       control socket of the host's master
    err/<host>     why the last connection attempt failed
    hosts          the hosts in scope, one per line
    status.json    {"ready": bool, "hosts": {"<host>": "up" | "connecting" | "failed"}}

"ready" turns true once every host has been tried at least once. Masters that
die or are stopped (ssh -O stop, as Ansible's reset_connection does) are
reopened. Failed hosts are retried with backoff.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from dataclasses import dataclass, field
from pathlib import Path

CONFIG = Path(os.environ.get("GLODRIK_BROKER_CONFIG", "/broker/broker.json"))
SHARED = Path(os.environ.get("GLODRIK_BROKER_SHARED", "/cp"))
LOGS = Path(os.environ.get("GLODRIK_BROKER_LOGS", "/broker/log"))
ASKPASS = os.environ.get("GLODRIK_ASKPASS", "/usr/local/libexec/glodrik-askpass")
SSH = os.environ.get("GLODRIK_SSH", "ssh")

POLL = 0.2
CONNECT_TIMEOUT = 30.0
MAX_BACKOFF = 30.0


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} broker: {msg}", file=sys.stderr, flush=True)


@dataclass
class Master:
    host: str
    password_file: str | None = None
    proc: subprocess.Popen | None = None
    started: float = 0.0
    up: bool = False
    state: str = "connecting"
    attempted: bool = False
    failures: int = 0
    next_try: float = 0.0
    log_file: Path = field(init=False)

    def __post_init__(self) -> None:
        self.log_file = LOGS / f"{self.host}.log"

    @property
    def socket(self) -> Path:
        return SHARED / "m" / self.host


class Broker:
    def __init__(self, config: dict) -> None:
        self.ssh_config = config["ssh_config"]
        self.masters = {
            host: Master(host, (opts or {}).get("password_file"))
            for host, opts in config["hosts"].items()
        }
        self.stopping = False
        self._last_status: dict | None = None

    # --- shared directory -----------------------------------------------------

    def prepare_shared(self) -> None:
        for sub in ("m", "err"):
            (SHARED / sub).mkdir(parents=True, exist_ok=True)
        LOGS.mkdir(parents=True, exist_ok=True)
        self._write(SHARED / "hosts", "".join(f"{h}\n" for h in sorted(self.masters)))
        self.write_status()

    @staticmethod
    def _write(path: Path, content: str) -> None:
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(content)
        os.replace(tmp, path)

    def write_status(self) -> None:
        status = {
            "ready": all(m.attempted for m in self.masters.values()),
            "hosts": {h: m.state for h, m in sorted(self.masters.items())},
        }
        if status != self._last_status:
            self._write(SHARED / "status.json", json.dumps(status))
            self._last_status = status

    # --- masters --------------------------------------------------------------

    def start(self, m: Master) -> None:
        m.socket.unlink(missing_ok=True)
        env = dict(os.environ)
        if m.password_file:
            env.update(SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force",
                       GLODRIK_PASSWORD_FILE=m.password_file)
        cmd = [
            SSH, "-F", self.ssh_config, "-N",
            "-o", "ControlMaster=yes",
            "-o", f"ControlPath={SHARED}/m/%n",
            "-o", "ControlPersist=no",
            "-o", "ServerAliveInterval=30",
            "-o", "LogLevel=ERROR",
            m.host,
        ]
        with m.log_file.open("w") as err:
            m.proc = subprocess.Popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                      stderr=err, env=env, start_new_session=True)
        m.started = time.monotonic()
        m.up = False
        m.state = "connecting"

    def stop(self, m: Master) -> None:
        if m.proc and m.proc.poll() is None:
            m.proc.terminate()
            try:
                m.proc.wait(5)
            except subprocess.TimeoutExpired:
                m.proc.kill()
        m.proc = None
        m.socket.unlink(missing_ok=True)

    def failed(self, m: Master, reason: str) -> None:
        self.stop(m)
        m.failures += 1
        m.attempted = True
        m.state = "failed"
        m.next_try = time.monotonic() + min(MAX_BACKOFF, 2 ** (m.failures - 1))
        self._write(SHARED / "err" / m.host, reason + "\n")
        log(f"{m.host}: failed ({reason}), retry in {m.next_try - time.monotonic():.0f}s")

    def check(self, m: Master) -> None:
        now = time.monotonic()
        if m.proc is None:
            if now >= m.next_try:
                self.start(m)
            return

        rc = m.proc.poll()
        alive = rc is None
        has_socket = m.socket.exists()

        if alive and has_socket:
            if not m.up:
                m.up, m.attempted, m.failures, m.state = True, True, 0, "up"
                (SHARED / "err" / m.host).unlink(missing_ok=True)
                log(f"{m.host}: up")
        elif alive and m.up:
            # The socket is gone but ssh still runs: a client sent -O stop.
            log(f"{m.host}: master stopped by a client, reconnecting")
            self.stop(m)
            self.start(m)
        elif alive and now - m.started > CONNECT_TIMEOUT:
            self.failed(m, f"no connection after {CONNECT_TIMEOUT:.0f}s")
        elif not alive:
            reason = self._reason(m) or f"ssh exited with {rc}"
            if m.up:
                log(f"{m.host}: master exited ({reason}), reconnecting")
                m.proc = None
                self.start(m)
            else:
                self.failed(m, reason)

    @staticmethod
    def _reason(m: Master) -> str:
        try:
            lines = [l.strip() for l in m.log_file.read_text().splitlines() if l.strip()]
        except OSError:
            return ""
        return lines[-1][:300] if lines else ""

    # --- main loop ------------------------------------------------------------

    def run(self) -> None:
        self.prepare_shared()
        log(f"{len(self.masters)} hosts in scope")
        while not self.stopping:
            for m in self.masters.values():
                self.check(m)
            self.write_status()
            time.sleep(POLL)
        for m in self.masters.values():
            self.stop(m)
        log("stopped")


def main() -> None:
    broker = Broker(json.loads(CONFIG.read_text()))

    def on_signal(signum, _frame):
        broker.stopping = True

    signal.signal(signal.SIGTERM, on_signal)
    signal.signal(signal.SIGINT, on_signal)
    broker.run()


if __name__ == "__main__":
    main()
