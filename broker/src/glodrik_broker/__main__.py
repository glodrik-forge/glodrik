# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik connection broker.

Runs next to a job's execution environment (EE) and holds the job's SSH
credentials. It opens an authenticated OpenSSH master connection per host when
the EE first needs one (connections on demand), with its control socket in a
directory shared with the EE. Ansible in the EE only reuses these connections,
so the EE never needs an SSH key or password. For Windows hosts it runs a
WinRM relay (winrm.py) on the loopback of the network the EE shares with it.

Input, /broker/broker.json:

    {"ssh_config": "/broker/ssh/config",
     "scope": "inventory",                  # or "strict"
     "hosts": {"target9": {}, "delegate": {"password_file": "/broker/pw/ops"}},
     "prewarm": ["target9"],
     "runtime": {...},                      # hosts added at run time, see Runtime
     "winrm_port": 5985,                    # run the WinRM relay here
     "check_winrm": true}                   # log in to the prewarm hosts over WinRM too (test runs)

"hosts" are the inventory hosts the job may reach: every host of the
inventory, or with strict scope only the hosts the plays match and the
declared delegates. They have an entry in ssh_config, or "winrm" with how the
relay logs in ("address", "connection": the worker's settings, "username", ...),
or "error": why they can't be connected to. "prewarm" are opened at once, the
others on request. "runtime" (not with strict scope) says how hosts
the playbook adds with add_host get their credential.

Output, in the shared directory (/cp, read-only for the EE):

    broker.sock    requests from the EE's ssh wrapper, one JSON line each:
                   {"host": "<ssh's %n>", "address": "...", "port": 22, "groups": [...]}
                   answered once the master is up or has failed:
                   {"ok": true} or {"error": "why"}
                   Glodrik's sudo and su become plugins add "become": true and get the
                   become password of the host's credential with the answer:
                   {"ok": true, "become_password": "..." or null}
    m/<host>       control socket of the host's master
    err/<host>     why the last connection attempt failed
    hosts          the inventory hosts the job may reach, one per line
    status.json    {"ready": bool, "hosts": {"<host>": "up" | "connecting" | "failed"}}

And in its own log directory (/broker/log, the worker's to read, not the EE's):

    connections.jsonl  one line per connection attempt, for the worker's figures:
                   {"gateway": "<gateway id>" or null, "result": "ok" | "auth_failed" | "unreachable" |
                    "failed", "seconds": <until up or given up>}

"ready" turns true once the request socket listens. Masters that die or are
stopped (ssh -O stop, as Ansible's reset_connection does) are reopened. A
failed host is tried again on the next request, after a backoff.
"""

from __future__ import annotations

import json
import os
import re
import selectors
import signal
import socket
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field
from pathlib import Path
from typing import TYPE_CHECKING, Any, cast

if TYPE_CHECKING:
    from .winrm import Kerberos, Target

KRB5_CONFIG = "/tmp/krb5.conf"  # noqa: S108 - the broker's own container
CONTROLLERS = "domain_controllers"  # a credential's setting, for Kerberos
CONFIG = Path(os.environ.get("GLODRIK_BROKER_CONFIG", "/broker/broker.json"))
SHARED = Path(os.environ.get("GLODRIK_BROKER_SHARED", "/cp"))
LOGS = Path(os.environ.get("GLODRIK_BROKER_LOGS", "/broker/log"))
ASKPASS = os.environ.get("GLODRIK_ASKPASS", "/usr/local/libexec/glodrik-askpass")
SSH = os.environ.get("GLODRIK_SSH", "ssh")

POLL = 0.1
CONNECT_TIMEOUT = 30.0
CERT_TIMEOUT = 60.0  # waiting for the worker to get a runtime host's gateway certificate signed
MAX_BACKOFF = 30.0
# Logins running at once: a playbook touching many new hosts at once shouldn't flood a gateway.
MAX_CONNECTING = int(os.environ.get("GLODRIK_BROKER_MAX_CONNECTING", "20"))
MAX_REQUEST = 8192

# A runtime host's name as ssh's %n and its address: what Ansible can pass, nothing a shell or ssh config
# would read as more than a name.
NAME_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.:-]{0,252}$")
ADDRESS_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.:-]{0,252}$")


def log(msg: str) -> None:
    print(f"{time.strftime('%H:%M:%S')} broker: {msg}", file=sys.stderr, flush=True)


@dataclass
class Master:
    host: str
    password_file: str | None = None
    become_file: str | None = None
    # ssh options for a runtime host (address, port, login); inventory hosts have theirs in ssh_config.
    options: list[str] = field(default_factory=list)
    ssh_config: str | None = None  # a runtime host's, if its login needs one of its own
    gateway: str | None = None  # the gateway it's reached through (its id), for the figures
    winrm: bool = False  # the relay connects to it; here only for its become password
    proc: subprocess.Popen | None = None
    started: float = 0.0
    up: bool = False
    state: str = "connecting"
    attempted: bool = False
    failures: int = 0
    next_try: float = 0.0
    wanted: bool = True  # start (again) when its turn comes; a failed master waits for the next request
    # A runtime host behind a gateway: its certificate request (number, destination, certificate path), and
    # when it was asked for (0: not yet).
    cert: tuple[int, str, str] | None = None
    cert_asked: float = 0.0
    # Requests waiting for the master, and whether each asked for the become password.
    waiters: list[tuple[socket.socket, bool]] = field(default_factory=list)
    log_file: Path = field(init=False)

    def __post_init__(self) -> None:
        self.log_file = LOGS / f"{self.host}.log"

    @property
    def socket(self) -> Path:
        return SHARED / "m" / self.host


class RequestError(Exception):
    pass


def is_winrm(settings: dict) -> bool:
    return settings.get("connection") in ("psrp", "winrm")


class Runtime:
    """How a host the playbook added at run time gets its credential and gateway: from the groups add_host put
    it in and their parents, in Ansible's merge order (the worker sends each group's ancestors and sort key),
    else the job's default credential and no gateway. Behind a gateway it needs a certificate naming its
    address, which the job's own doesn't: the broker asks the worker for one (cert_requests), which has the
    API sign it."""

    def __init__(self, config: dict, ssh_config: str) -> None:
        self.groups: dict[str, dict] = config.get("groups") or {}
        self.credentials: dict[str, dict] = config.get("credentials") or {}
        self.default: str | None = config.get("default_credential")
        self.reserved: list[str] = config.get("reserved_prefixes") or []
        self.gateways: dict[str, str] = config.get("gateways") or {}
        self.cert_requests = Path(config.get("cert_requests") or "/broker/certreq")
        self.certificates = Path(config.get("certificates") or "/broker/ssh/runtime")
        self.connection: dict = config.get("connection") or {}
        self.ssh_config = ssh_config
        self.count = 0
        self.lock = threading.Lock()  # the relay's threads ask too

    def lookup(self, host: str, address: str, groups: list[str]) -> tuple[dict, str | None, dict]:
        """The credential, gateway and connection settings a host gets from its groups."""
        if not NAME_RE.match(host) or any(host.startswith(p) for p in self.reserved):
            raise RequestError(f"{host!r} can't be a host's name")
        if not ADDRESS_RE.match(address):
            raise RequestError(f"{address!r} isn't an address")
        member: set[str] = set()
        for g in groups:
            if g in self.groups:
                member.add(g)
                member.update(self.groups[g]["ancestors"])
        cred = gateway = None
        settings = dict(self.connection)
        for g in sorted(member, key=lambda name: self.groups[name]["order"]):
            cred = self.groups[g].get("credential") or cred
            gateway = self.groups[g].get("gateway") or gateway
            settings.update(self.groups[g].get("connection") or {})
        cred = cred or self.default
        if cred is None:
            raise RequestError("no credential: none of its groups has one, and the job has no default")
        if gateway is not None and gateway not in self.gateways:
            raise RequestError(f"unknown gateway {gateway}")
        c = self.credentials[cred]
        return c, gateway, {**(c.get("connection") or {}), **settings}

    def certificate(self, address: str, port: int) -> tuple[int, str, str]:
        with self.lock:
            self.count += 1
            return self.count, f"{address}:{port}", str(self.certificates / f"{self.count}-cert.pub")

    def master(self, host: str, address: str, port: int, groups: list[str]) -> Master:
        c, gateway, settings = self.lookup(host, address, groups)
        if not 0 < port < 65536:
            raise RequestError(f"{port!r} isn't a port")
        m = Master(
            host,
            c.get("password_file"),
            c.get("become_file"),
            [f"HostName={address}", f"Port={port}", *c["options"]],
            ssh_config=c.get("ssh_config"),
            gateway=gateway,
            winrm=is_winrm(settings),
        )
        if gateway is not None and not m.winrm:
            m.cert = self.certificate(address, port)
            # Its own certificate first: the gateway allows what the first one it accepts names.
            m.options.append(
                f"ProxyCommand=setsid ssh -F {self.ssh_config} -o CertificateFile={m.cert[2]} "
                f"-W '[%h]:%p' {self.gateways[gateway]}"
            )
        return m

    def ask_certificate(self, m: Master) -> None:
        if m.cert is None:
            return
        n, destination, _ = m.cert
        tmp = self.cert_requests / f".{n}.json"
        tmp.write_text(json.dumps({"host": m.host, "destination": destination}))
        os.replace(tmp, self.cert_requests / f"{n}.json")

    def certificate_error(self, m: Master) -> str | None:
        if m.cert is None:
            return None
        try:
            return (self.cert_requests / f"{m.cert[0]}.error").read_text().strip() or "no gateway certificate"
        except OSError:
            return None


class Broker:
    def __init__(self, config: dict) -> None:
        self.ssh_config = config["ssh_config"]
        self.strict = config.get("scope") == "strict"
        self.allowed: dict[str, dict] = {h: (opts or {}) for h, opts in config["hosts"].items()}
        self.runtime = (
            Runtime(config["runtime"], self.ssh_config) if config.get("runtime") and not self.strict else None
        )
        self.masters: dict[str, Master] = {}
        for host in config.get("prewarm", list(self.allowed)):
            if host in self.allowed and not {"winrm", "error"} & self.allowed[host].keys():
                self.masters[host] = self.inventory_master(host)
        self.winrm_port: int | None = config.get("winrm_port")
        # The Windows hosts to log in to at once, only to say whether it works: the relay keeps no connection open.
        self.checked: dict[str, str] = {
            h: "connecting"
            for h in (config.get("prewarm") or [] if config.get("check_winrm") else [])
            if "winrm" in self.allowed.get(h, {})
        }
        self.targets: dict[str, Target] = {}  # the relay's hosts, as they're first asked for
        self.targets_lock = threading.Lock()
        if self.winrm_port is not None:
            self.kerberos = self.domain_controllers()
        self.stopping = False
        self._last_status: dict | None = None
        self.selector = selectors.DefaultSelector()
        self.listener: socket.socket | None = None
        self.buffers: dict[socket.socket, bytes] = {}

    def inventory_master(self, host: str) -> Master:
        h = self.allowed[host]
        return Master(host, h.get("password_file"), h.get("become_file"), gateway=h.get("gateway"), winrm="winrm" in h)

    # --- shared directory -----------------------------------------------------

    def prepare_shared(self) -> None:
        for sub in ("m", "err"):
            (SHARED / sub).mkdir(parents=True, exist_ok=True)
        LOGS.mkdir(parents=True, exist_ok=True)
        self._write(SHARED / "hosts", "".join(f"{h}\n" for h in sorted(self.allowed)))
        path = SHARED / "broker.sock"
        path.unlink(missing_ok=True)
        self.listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.listener.bind(str(path))
        os.chmod(path, 0o600)  # the EE's user is the broker's kernel user (keep-id)
        self.listener.listen(64)
        self.listener.setblocking(False)
        self.selector.register(self.listener, selectors.EVENT_READ)
        self.write_status()

    @staticmethod
    def _write(path: Path, content: str) -> None:
        tmp = path.with_name(f".{path.name}.tmp")
        tmp.write_text(content)
        os.replace(tmp, path)

    def write_status(self) -> None:
        status = {
            "ready": self.listener is not None,
            "hosts": dict(sorted({**self.checked, **{h: m.state for h, m in self.masters.items()}}.items())),
        }
        if status != self._last_status:
            self._write(SHARED / "status.json", json.dumps(status))
            self._last_status = status

    # --- requests -------------------------------------------------------------

    def serve(self, timeout: float) -> None:
        for key, _ in self.selector.select(timeout):
            sock = cast(socket.socket, key.fileobj)
            if sock is self.listener:
                try:
                    conn, _ = self.listener.accept()
                except BlockingIOError:
                    continue
                conn.setblocking(False)
                self.buffers[conn] = b""
                self.selector.register(conn, selectors.EVENT_READ)
                continue
            try:
                data = sock.recv(4096)
            except BlockingIOError, InterruptedError:
                continue
            except OSError:
                data = b""
            if not data:
                self.close(sock)
                continue
            self.buffers[sock] += data
            if b"\n" in self.buffers[sock]:
                line = self.buffers.pop(sock).split(b"\n", 1)[0]
                self.selector.unregister(sock)
                self.handle(sock, line)
            elif len(self.buffers[sock]) > MAX_REQUEST:
                self.reply(sock, {"error": "request too long"})

    def close(self, sock: socket.socket) -> None:
        self.buffers.pop(sock, None)
        try:
            self.selector.unregister(sock)
        except KeyError, ValueError:
            pass
        sock.close()

    def reply(self, sock: socket.socket, answer: dict) -> None:
        try:
            sock.setblocking(True)
            sock.settimeout(2)
            sock.sendall(json.dumps(answer).encode() + b"\n")
        except OSError:
            pass
        self.close(sock)

    def handle(self, sock: socket.socket, line: bytes) -> None:
        try:
            req = json.loads(line)
            host = req["host"]
            if not isinstance(host, str):
                raise ValueError
            m = self.master_for(host, req)
            become = req.get("become") is True
        except RequestError as e:
            self.reply(sock, {"error": str(e)})
            return
        except ValueError, KeyError, TypeError:
            self.reply(sock, {"error": "malformed request"})
            return
        if m.winrm:
            self.reply(sock, self.ok(m, True) if become else {"error": "it's connected to over WinRM, not SSH"})
            return
        if m.up and m.socket.exists():
            self.reply(sock, self.ok(m, become))
            return
        if m.state == "failed" and time.monotonic() < m.next_try:
            self.reply(sock, {"error": self._error(m)})
            return
        m.wanted = True
        m.waiters.append((sock, become))

    @staticmethod
    def ok(m: Master, become: bool) -> dict:
        """The answer once the master is up; with the become password if asked (only for a host the job has a
        connection to, so it only gets the passwords of hosts it actually becomes on)."""
        if not become:
            return {"ok": True}
        password = None
        if m.become_file:
            try:
                password = Path(m.become_file).read_text()
            except OSError:
                password = None
        return {"ok": True, "become_password": password}

    def master_for(self, host: str, req: dict) -> Master:
        """The master for a requested host, made on first request."""
        if host in self.masters:
            return self.masters[host]
        if host in self.allowed:
            if "error" in self.allowed[host]:
                raise RequestError(self.allowed[host]["error"])
            m = self.inventory_master(host)
        elif self.runtime is None:
            raise RequestError("not in this job's scope" + (" (strict scope)" if self.strict else ""))
        else:
            groups = req.get("groups") or []
            if not isinstance(groups, list) or not all(isinstance(g, str) for g in groups):
                raise ValueError
            m = self.runtime.master(host, str(req.get("address") or host), int(req.get("port") or 22), groups)
            log(f"{host}: added at run time ({req.get('address')}, groups {', '.join(groups) or 'none'})")
        if not m.winrm:
            self.masters[host] = m
        return m

    def answer(self, m: Master, result: dict) -> None:
        """Answers the waiting requests: result, or with result {"ok": True} each its own (become password)."""
        for sock, become in m.waiters:
            self.reply(sock, self.ok(m, become) if result.get("ok") else result)
        m.waiters = []

    @staticmethod
    def _error(m: Master) -> str:
        try:
            return (SHARED / "err" / m.host).read_text().strip()
        except OSError:
            return "connection failed"

    # --- masters --------------------------------------------------------------

    def start(self, m: Master) -> None:
        m.socket.unlink(missing_ok=True)
        env = dict(os.environ)
        if m.password_file:
            env.update(SSH_ASKPASS=ASKPASS, SSH_ASKPASS_REQUIRE="force", GLODRIK_PASSWORD_FILE=m.password_file)
        cmd = [
            SSH,
            "-F",
            m.ssh_config or self.ssh_config,
            "-N",
            "-o",
            "ControlMaster=yes",
            "-o",
            f"ControlPath={SHARED}/m/%n",
            "-o",
            "ControlPersist=no",
            "-o",
            "ServerAliveInterval=30",
            "-o",
            "LogLevel=ERROR",
            *[x for opt in m.options for x in ("-o", opt)],
            "--",
            m.host,
        ]
        with m.log_file.open("w") as err:
            m.proc = subprocess.Popen(
                cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=err, env=env, start_new_session=True
            )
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

    def record(self, m: Master, result: str) -> None:
        self.record_connection(m.gateway, result, max(time.monotonic() - m.started, 0.0) if m.started else 0.0)

    @staticmethod
    def record_connection(gateway: str | None, result: str, seconds: float) -> None:
        """A connection attempt for the worker's figures (connections.jsonl): no host names, no reasons."""
        line = json.dumps({"gateway": gateway, "result": result, "seconds": round(seconds, 3)})
        try:
            with (LOGS / "connections.jsonl").open("a") as f:
                f.write(line + "\n")
        except OSError:
            pass

    @staticmethod
    def outcome(reason: str) -> str:
        """What a failure says about the way there: a login refused, or the host not reached at all."""
        r = reason.lower()
        if "permission denied" in r or "authentication" in r or "too many authentication failures" in r:
            return "auth_failed"
        if any(
            w in r
            for w in (
                "timed out",
                "no route",
                "connection refused",
                "could not resolve",
                "name or service not known",
                "no connection after",
                "network is unreachable",
                "connection closed",
                "kex_exchange_identification",
                "broken pipe",
            )
        ):
            return "unreachable"
        return "failed"

    def failed(self, m: Master, reason: str) -> None:
        if m.started:
            self.record(m, self.outcome(reason))
        self.stop(m)
        m.started = 0.0  # recorded: a failure before the next start (its certificate) isn't an attempt
        m.failures += 1
        m.attempted = True
        m.state = "failed"
        m.wanted = False
        m.next_try = time.monotonic() + min(MAX_BACKOFF, 2 ** (m.failures - 1))
        self._write(SHARED / "err" / m.host, reason + "\n")
        log(f"{m.host}: failed ({reason})")
        self.answer(m, {"error": reason})

    def connecting(self) -> int:
        return sum(1 for m in self.masters.values() if m.proc is not None and not m.up)

    def certified(self, m: Master, now: float) -> bool:
        """Whether a runtime host behind a gateway has its certificate; asks for it, or fails the host."""
        if m.cert is None or self.runtime is None or os.path.exists(m.cert[2]):
            return True
        if not m.cert_asked:
            self.runtime.ask_certificate(m)
            m.cert_asked = now
            log(f"{m.host}: asked for a gateway certificate for {m.cert[1]}")
        elif (error := self.runtime.certificate_error(m)) is not None:
            self.failed(m, error)
        elif now - m.cert_asked > CERT_TIMEOUT:
            self.failed(m, f"no gateway certificate after {CERT_TIMEOUT:.0f}s")
        return False

    def check(self, m: Master) -> None:
        now = time.monotonic()
        if m.proc is None:
            if m.wanted and now >= m.next_try and self.certified(m, now) and self.connecting() < MAX_CONNECTING:
                self.start(m)
            return

        rc = m.proc.poll()
        alive = rc is None
        has_socket = m.socket.exists()

        if alive and has_socket:
            if not m.up:
                m.up, m.attempted, m.failures, m.state = True, True, 0, "up"
                self.record(m, "ok")
                (SHARED / "err" / m.host).unlink(missing_ok=True)
                log(f"{m.host}: up")
                self.answer(m, {"ok": True})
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
            lines = [line.strip() for line in m.log_file.read_text().splitlines() if line.strip()]
        except OSError:
            return ""
        return lines[-1][:300] if lines else ""

    # --- WinRM -----------------------------------------------------------------

    def domain_controllers(self) -> Kerberos:
        from .winrm import Kerberos

        kerberos = Kerberos([SSH, "-F", self.ssh_config])
        for h in self.allowed.values():
            if w := h.get("winrm"):
                kerberos.add(w.get("username"), w["connection"].get(CONTROLLERS) or [], h.get("gateway_alias"))
        if self.runtime is not None:
            for c in self.runtime.credentials.values():
                for gateway in (None, *self.runtime.gateways.values()):
                    kerberos.add(
                        c.get("winrm", {}).get("username"), c.get("connection", {}).get(CONTROLLERS) or [], gateway
                    )
        return kerberos

    def start_relay(self) -> None:
        if self.winrm_port is None:
            return
        from .winrm import Relay  # its libraries only where there's Windows

        self.kerberos.install(KRB5_CONFIG)
        Relay(self.target, self.winrm_port, self.record_connection).start()

    def check_winrm(self) -> None:
        """Logs in to the hosts to check through the relay, as Ansible will."""
        if not self.checked or self.winrm_port is None:
            return
        from .winrm import login_error

        port = self.winrm_port

        def check(host: str) -> None:
            why = login_error(port, host)
            if why is not None:
                self._write(SHARED / "err" / host, why + "\n")
                log(f"{host}: failed ({why})")
            self.checked[host] = "up" if why is None else "failed"

        def run() -> None:
            with ThreadPoolExecutor(max_workers=MAX_CONNECTING) as pool:
                list(pool.map(check, list(self.checked)))

        threading.Thread(target=run, name="winrm-check", daemon=True).start()

    def target(self, host: str, query: dict[str, str]) -> Target:
        """The relay's question: how a host is logged in to. query: what the EE says of a host added at run time."""
        from .winrm import Refused

        with self.targets_lock:
            if host not in self.targets:
                try:
                    self.targets[host] = self.winrm_target(host, query)
                except RequestError as e:
                    raise Refused(str(e)) from None
            return self.targets[host]

    def winrm_target(self, host: str, query: dict[str, str]) -> Target:
        from .winrm import Target, Tunnel, endpoint

        command = [SSH, "-F", self.ssh_config]

        if host in self.allowed:
            h = self.allowed[host]
            if "error" in h:
                raise RequestError(h["error"])
            if "winrm" not in h:
                raise RequestError("it's connected to over SSH, not WinRM")
            w = h["winrm"]
            t = Target.of(w["address"], w["connection"], w, h.get("password_file"), host)
            if alias := h.get("gateway_alias"):
                t.gateway, t.way = h.get("gateway"), Tunnel(command, alias, endpoint(t.address, t.port)).open
                t.prepare = self.kerberos.way(t.username, alias)
            return t
        runtime = self.runtime
        if runtime is None:
            raise RequestError("not in this job's scope" + (" (strict scope)" if self.strict else ""))
        address = query.get("address") or host
        groups = [g for g in query.get("groups", "").split(",") if g]
        c, gateway, settings = runtime.lookup(host, address, groups)
        own: dict[str, Any] = {"port": int(query["port"])} if query.get("port", "").isdigit() else {}
        t = Target.of(address, {**settings, **own}, c.get("winrm") or {}, c.get("password_file"), host)
        log(f"{host}: added at run time ({address}, groups {', '.join(groups) or 'none'}), over WinRM")
        if gateway is not None:
            m = Master(host, cert=runtime.certificate(t.address, t.port))
            t.gateway = gateway
            t.way = Tunnel(
                command,
                runtime.gateways[gateway],
                endpoint(t.address, t.port),
                lambda: self.wait_for_certificate(runtime, m),
            ).open
            t.prepare = self.kerberos.way(t.username, runtime.gateways[gateway])
        return t

    @staticmethod
    def wait_for_certificate(runtime: Runtime, m: Master) -> list[str]:
        """ssh's option for the gateway certificate of a host added at run time, once the worker had it signed."""
        from .winrm import Unreachable

        assert m.cert is not None  # noqa: S101 - made with one
        if not os.path.exists(m.cert[2]):
            runtime.ask_certificate(m)
            deadline = time.monotonic() + CERT_TIMEOUT
            while not os.path.exists(m.cert[2]):
                if error := runtime.certificate_error(m):
                    raise Unreachable(error)
                if time.monotonic() > deadline:
                    raise Unreachable(f"no gateway certificate after {CERT_TIMEOUT:.0f}s")
                time.sleep(POLL)
        return ["-o", f"CertificateFile={m.cert[2]}"]

    # --- main loop ------------------------------------------------------------

    def run(self) -> None:
        self.start_relay()
        self.prepare_shared()
        self.check_winrm()
        log(
            f"{len(self.allowed)} inventory hosts allowed, {len(self.masters)} opened at once"
            + (", strict scope" if self.strict else ", hosts added at run time allowed" if self.runtime else "")
        )
        while not self.stopping:
            self.serve(POLL)
            for m in list(self.masters.values()):
                self.check(m)
            self.write_status()
        for m in self.masters.values():
            self.answer(m, {"error": "the job is ending"})
            self.stop(m)
        if self.listener is not None:
            self.listener.close()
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
