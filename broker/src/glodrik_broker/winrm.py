# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""WinRM for the job's Windows hosts: the execution environment never gets their logins.

Ansible's psrp or winrm connection in the EE talks plain WSMan (SOAP over HTTP) to this relay on the loopback of the
network namespace both containers share, at /<host>/wsman. The relay logs in to the host with its credential (basic,
certificate, NTLM, Kerberos, Negotiate or CredSSP), encrypts as that login does, and passes each message on. A login
counts for one TCP connection, so every connection from the EE gets one of its own to the host.

Behind a gateway, the connection goes through a Unix socket ssh forwards to the host (the EE can't reach it).
"""

from __future__ import annotations

import http.server
import re
import socket
import ssl
import threading
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any
from urllib.parse import unquote

import requests
import urllib3
from pypsrp.exceptions import AuthenticationError, WinRMTransportError
from pypsrp.wsman import _TransportHTTP
from urllib3.util.ssl_ import create_urllib3_context

MAX_MESSAGE = 4 * 1024 * 1024  # WinRM's own limit is 500 KB by default
TO = re.compile(rb"(<(?:\w+:)?To(?:\s[^>]*)?>)[^<]*(</(?:\w+:)?To>)")


@dataclass
class Target:
    """How a host is logged in to. options: pypsrp's (auth, cert_validation, credssp_..., negotiate_...)."""

    address: str
    port: int = 5986
    ssl: bool = True
    path: str = "wsman"
    username: str | None = None
    password_file: str | None = None
    options: dict[str, Any] = field(default_factory=dict)
    socket: str | None = None  # a Unix socket that leads to address:port

    def password(self) -> str | None:
        if self.password_file is None:
            return None
        with open(self.password_file) as f:
            return f.read()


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
            no_proxy=True,
            **target.options,
        )
        self.through = target.socket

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


class Relay(http.server.ThreadingHTTPServer):
    """find(host): its Target, or Refused."""

    daemon_threads = True
    request_queue_size = 128

    def __init__(self, find: Callable[[str], Target], port: int = 0) -> None:
        self.find = find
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
        self.transports: dict[str, Transport] = {}

    def finish(self) -> None:
        for t in self.transports.values():
            t.close()
        super().finish()

    def log_message(self, format: str, *args: Any) -> None:
        pass

    def answer(self, status: int, body: bytes, kind: str = "application/soap+xml;charset=UTF-8") -> None:
        self.send_response(status)
        self.send_header("Content-Type", kind)
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def explain(self, why: str) -> None:
        """Ansible shows the body of an answer that isn't 200; not 401, which it would call a wrong login here."""
        self.answer(502, f"glodrik: {why}".encode(), "text/plain;charset=UTF-8")

    def do_POST(self) -> None:
        length = int(self.headers.get("Content-Length") or 0)
        if not 0 <= length <= MAX_MESSAGE:
            self.close_connection = True
            return self.explain("message too long")
        message = self.rfile.read(length)
        host = unquote(self.path.strip("/").split("/", 1)[0])
        try:
            t = self.transports.get(host)
            if t is None:
                t = self.transports[host] = Transport(self.server.find(host))
            if not message:  # pywinrm's first, empty message, for its own login
                return self.answer(200, b"")
            endpoint = t.endpoint.encode()
            self.answer(200, t.send(TO.sub(lambda m: m[1] + endpoint + m[2], message, count=1)))
        except WinRMTransportError as e:  # a WSMan fault: for Ansible, as the host sent it
            self.answer(e.code, (e.response_text or "").encode())
        except Refused as e:
            self.explain(str(e))
        except AuthenticationError as e:
            self.explain(f"no connection to {host}: {e}")
            self.drop(host)
        except (requests.RequestException, OSError, ValueError) as e:
            self.explain(f"no connection to {host}: {type(e).__name__}: {e}")
            self.drop(host)
        except Exception as e:  # noqa: BLE001 - the auth libraries' own kinds (spnego, credssp)
            self.explain(f"no connection to {host}: {type(e).__name__}: {e}")
            self.drop(host)

    def drop(self, host: str) -> None:
        t = self.transports.pop(host, None)
        if t is not None:
            t.close()
