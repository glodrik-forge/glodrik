# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""WinRM for the job's Windows hosts: the execution environment never gets their logins.

Ansible's psrp or winrm connection in the EE talks plain WSMan (SOAP over HTTP) to this relay on the loopback of the
network namespace both containers share, at /<host>/wsman. The relay logs in to the host with its credential (basic,
certificate, NTLM, Kerberos, Negotiate or CredSSP), encrypts as that login does, and passes each message on. A login
counts for one TCP connection, so every connection from the EE gets one of its own to the host.

Behind a gateway, the connection goes through a Unix socket ssh forwards to the host (the EE can't reach it).

What goes wrong is answered as a WSMan fault, the one answer whose text both plugins show.
"""

from __future__ import annotations

import http.server
import os
import re
import socket
import ssl
import subprocess
import tempfile
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import parse_qs, unquote
from xml.sax.saxutils import escape

import requests
import urllib3
from pypsrp.exceptions import AuthenticationError, WinRMTransportError
from pypsrp.wsman import _TransportHTTP
from urllib3.util.ssl_ import create_urllib3_context

MAX_MESSAGE = 4 * 1024 * 1024  # WinRM's own limit is 500 KB by default
TO = re.compile(rb"(<(?:\w+:)?To(?:\s[^>]*)?>)[^<]*(</(?:\w+:)?To>)")


HTTP_PORT, HTTPS_PORT = 5985, 5986
# Shorter than the plugins' own 30 seconds, so that the reason gets there.
CONNECT_TIMEOUT = 20
# After a refused login, the same answer for a while: each further try would count towards locking the account.
REFUSED_FOR = 10.0
# Settings (worker: connection.py) that are pypsrp's own options.
OPTIONS = (
    "connection_timeout",
    "credssp_auth_mechanism",
    "credssp_disable_tlsv1_2",
    "credssp_minimum_version",
    "negotiate_delegate",
    "negotiate_hostname_override",
    "negotiate_send_cbt",
    "negotiate_service",
    "proxy",
    "read_timeout",
    "reconnection_retries",
)
FAULT = (
    '<s:Envelope xmlns:s="http://www.w3.org/2003/05/soap-envelope"><s:Body><s:Fault><s:Code><s:Value>s:Receiver'
    '</s:Value></s:Code><s:Reason><s:Text xml:lang="en-US">{}</s:Text></s:Reason></s:Fault></s:Body></s:Envelope>'
)


@dataclass
class Target:
    """How a host is logged in to. options: pypsrp's (auth, cert_validation, credssp_..., negotiate_...)."""

    address: str
    port: int = HTTPS_PORT
    ssl: bool = True
    path: str = "wsman"
    username: str | None = None
    password_file: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    gateway: str | None = None  # its id, for the figures
    way: Callable[[], str] | None = None  # opens the way through the gateway: a Unix socket leading to address:port

    @classmethod
    def of(cls, address: str, settings: dict[str, Any], login: dict[str, Any], password_file: str | None) -> Target:
        """From the host's settings and its credential's login (worker: jobdir.winrm_login)."""
        if bad := [v["invalid"] for _, v in sorted(settings.items()) if isinstance(v, dict)]:
            raise Refused("; ".join(bad))
        port = settings.get("winrm_port", settings.get("port"))
        protocol = settings.get("protocol") or ("http" if port == HTTP_PORT else "https")
        options = {"connection_timeout": CONNECT_TIMEOUT, **{k: settings[k] for k in OPTIONS if k in settings}}
        options["auth"] = settings.get("auth", "negotiate")
        options["encryption"] = settings.get("message_encryption", "auto")
        if settings.get("connection") == "winrm" and (options["auth"], options["encryption"]) == ("basic", "auto"):
            options["encryption"] = "never"  # as the winrm plugin does; psrp refuses basic without TLS unless told so
        options["no_proxy"] = "proxy" not in settings
        options["cert_validation"] = settings.get("cert_validation", True) and (login.get("ca_file") or True)
        if options["auth"] == "certificate":
            if not login.get("certificate_file"):
                raise Refused("its credential has no client certificate")
            options["certificate_pem"] = options["certificate_key_pem"] = login["certificate_file"]
        elif password_file is None:
            raise Refused(f"its credential has no password, which {options['auth']} logins need")
        return cls(
            address,
            port or (HTTP_PORT if protocol == "http" else HTTPS_PORT),
            protocol == "https",
            str(settings.get("path", "wsman")).lstrip("/"),
            login.get("username"),
            password_file,
            options,
        )

    def password(self) -> str | None:
        if self.password_file is None:
            return None
        with open(self.password_file) as f:
            return f.read()


class Tunnel:
    """The way to a host behind a gateway: ssh forwarding a Unix socket to it, opened when first needed and again after
    it broke. prepare() returns more ssh arguments, once the gateway would let them through (a certificate)."""

    def __init__(
        self, command: list[str], alias: str, destination: str, prepare: Callable[[], list[str]] = lambda: []
    ) -> None:
        self.command, self.alias, self.destination, self.prepare = command, alias, destination, prepare
        self.lock = threading.Lock()
        self.proc: subprocess.Popen | None = None
        self.path = os.path.join(tempfile.mkdtemp(prefix="glodrik-"), "s")  # mode 0700, the broker's alone

    def open(self) -> str:
        with self.lock:
            if self.proc is not None and self.proc.poll() is None and os.path.exists(self.path):
                return self.path
            self.close()
            more = self.prepare()
            with tempfile.TemporaryFile("w+") as err:
                self.proc = subprocess.Popen(
                    [
                        *self.command,
                        "-N",
                        *("-o", "ExitOnForwardFailure=yes", "-o", "ServerAliveInterval=30", "-o", "LogLevel=ERROR"),
                        *more,
                        *("-L", f"{self.path}:{self.destination}", self.alias),
                    ],
                    stdin=subprocess.DEVNULL,
                    stdout=subprocess.DEVNULL,
                    stderr=err,
                    start_new_session=True,
                )
                deadline = time.monotonic() + CONNECT_TIMEOUT
                while self.proc.poll() is None and time.monotonic() < deadline:
                    if os.path.exists(self.path):
                        return self.path
                    time.sleep(0.05)
                err.seek(0)
                lines = [line.strip() for line in err if line.strip()]
            self.close()
            raise Unreachable("its gateway: " + (lines[-1][:300] if lines else "no connection"))

    def close(self) -> None:
        if self.proc is not None:
            self.proc.terminate()
            try:
                self.proc.wait(5)
            except subprocess.TimeoutExpired:
                self.proc.kill()
            self.proc = None
        if os.path.exists(self.path):
            os.unlink(self.path)


def _through(path: str, make_pool: Callable[..., Any]) -> Callable[..., Any]:
    """make_pool, its connections going through the Unix socket; TLS, names and channel binding stay the host's."""

    def connect(conn: Any) -> socket.socket:
        s = socket.socket(socket.AF_UNIX)
        s.settimeout(30)
        try:
            s.connect(path)
        except OSError as e:
            s.close()
            raise urllib3.exceptions.NewConnectionError(conn, f"the way through the gateway is down: {e}") from e
        return s

    def pool(*args: Any, **kwargs: Any) -> Any:
        p = make_pool(*args, **kwargs)
        make_connection = p.ConnectionCls

        def connection(*args: Any, **kwargs: Any) -> Any:
            c = make_connection(*args, **kwargs)
            c._new_conn = lambda: connect(c)
            return c

        p.ConnectionCls = connection
        return p

    return pool


class Transport(_TransportHTTP):
    def __init__(self, target: Target) -> None:
        super().__init__(
            target.address,
            target.port,
            target.username,
            target.password(),
            ssl=target.ssl,
            path=target.path,
            **target.options,
        )
        self.through = target.way() if target.way else None

    def _build_session(self) -> requests.Session:
        session = super()._build_session()
        session.trust_env = False
        # pypsrp's own adapters, kept: they make sure an encrypted message never starts a new connection.
        for adapter in session.adapters.values():
            manager = adapter.poolmanager  # type: ignore[attr-defined]
            if self.ssl:
                # WinRM asks for a client certificate after the handshake, with TLS 1.3 only if the client offers it.
                context = create_urllib3_context(cert_reqs=ssl.CERT_REQUIRED if self.cert_validation else ssl.CERT_NONE)
                context.post_handshake_auth = self.auth == "certificate"
                manager.connection_pool_kw["ssl_context"] = context
            if self.through:
                manager.pool_classes_by_scheme = {
                    scheme: _through(self.through, pool) for scheme, pool in manager.pool_classes_by_scheme.items()
                }
        return session


class Refused(Exception):
    """The relay has no way to the host; the message says why."""


class Unreachable(Refused):
    """Nor did the gateway."""


def reason(e: Exception, target: Target) -> tuple[str, str]:
    """What a failed connection says: the figures' result, and the text for Ansible."""
    where = f"{target.address}:{target.port}"
    if isinstance(e, requests.exceptions.SSLError):
        if untrusted := re.search(r"certificate verify failed: ([^(]+)", str(e)):
            return "failed", f"{where}: its certificate isn't trusted: {untrusted[1].strip()}"
        cause = re.search(r"\[SSL: (\w+)\]", str(e))
        return "failed", f"{where}: TLS: {cause[1] if cause else e}"
    if isinstance(e, requests.exceptions.Timeout):
        return "unreachable", f"{where}: timed out"
    if isinstance(e, requests.exceptions.ConnectionError):
        if target.way:
            return "unreachable", f"its gateway can't reach {where}"
        cause = re.search(r"\[Errno -?\d+\] ([^'\")]+)", str(e))
        return "unreachable", f"{where}: {cause[1] if cause else 'connection closed'}"
    if isinstance(e, AuthenticationError) or type(e).__module__.split(".")[0] in (
        "spnego",
        "requests_credssp",
        "gssapi",
        "krb5",
    ):
        return "auth_failed", f"login refused ({target.options.get('auth')}): {e}"
    return "failed", f"{type(e).__name__}: {e}"


class Relay(http.server.ThreadingHTTPServer):
    """find(host, query): its Target, or Refused. record(gateway, result, seconds): a login, for the figures."""

    daemon_threads = True
    request_queue_size = 128

    def __init__(
        self,
        find: Callable[[str, dict[str, str]], Target],
        port: int = 0,
        record: Callable[[str | None, str, float], None] = lambda *_: None,
    ) -> None:
        self.find, self.record = find, record
        self.refused: dict[str, tuple[float, str]] = {}  # host: until when, and why
        super().__init__(("127.0.0.1", port), Handler)

    @property
    def port(self) -> int:
        return self.server_address[1]

    def start(self) -> None:
        threading.Thread(target=self.serve_forever, name="winrm-relay", daemon=True).start()


class Handler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Relay

    def setup(self) -> None:
        super().setup()
        self.transports: dict[str, tuple[Target, Transport]] = {}
        self.known: set[str] = set()  # logged in to on this connection

    def finish(self) -> None:
        for host in list(self.transports):
            self.drop(host)
        super().finish()

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def answer(self, status: int, body: bytes) -> None:
        self.send_response(status)
        self.send_header("Content-Type", "application/soap+xml;charset=UTF-8")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def fault(self, host: str, why: str) -> None:
        text = "".join(c if c.isprintable() else " " for c in why)[:500]
        self.answer(500, FAULT.format(escape(f"glodrik: no connection to {host}: {text}")).encode())

    def do_POST(self) -> None:
        path, _, query = self.path.partition("?")
        host = unquote(path.strip("/").split("/", 1)[0])
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 <= length <= MAX_MESSAGE:
            self.close_connection = True
            return self.fault(host, "message too long")
        message = self.rfile.read(length)
        until, why = self.server.refused.get(host, (0.0, ""))
        if time.monotonic() < until:
            return self.fault(host, why)
        if not message:  # pywinrm's first, empty message, for a login of its own
            return self.answer(200, b"")
        started = time.monotonic()
        try:
            if host not in self.transports:
                target = self.server.find(host, {k: v[0] for k, v in parse_qs(query).items()})
        except Refused as e:
            return self.fault(host, str(e))
        try:
            if host not in self.transports:
                self.transports[host] = (target, Transport(target))
            target, t = self.transports[host]
            endpoint = t.endpoint.encode()
            body = t.send(TO.sub(lambda m: m[1] + endpoint + m[2], message, count=1))
        except WinRMTransportError as e:
            self.logged_in(host, target, started)
            if (e.response_text or "").lstrip().startswith("<"):  # a WSMan fault: for Ansible, as the host sent it
                return self.answer(e.code, e.response_text.encode())
            self.drop(host)
            return self.fault(host, f"{target.address}:{target.port} answered with HTTP status {e.code}")
        except Unreachable as e:
            self.server.record(target.gateway, "unreachable", time.monotonic() - started)
            return self.fault(host, str(e))
        except Exception as e:  # noqa: BLE001 - requests', pypsrp's and the login libraries' own kinds
            result, why = reason(e, target)
            if host not in self.known:
                self.server.record(target.gateway, result, time.monotonic() - started)
            if result == "auth_failed":
                self.server.refused[host] = (time.monotonic() + REFUSED_FOR, why)
            self.drop(host)
            return self.fault(host, why)
        self.logged_in(host, target, started)
        self.answer(200, body)

    def logged_in(self, host: str, target: Target, started: float) -> None:
        if host not in self.known:
            self.known.add(host)
            self.server.record(target.gateway, "ok", time.monotonic() - started)

    def drop(self, host: str) -> None:
        if host in self.transports:
            self.transports.pop(host)[1].close()
        self.known.discard(host)
