# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway checks (gatecheck.py): against small local servers standing in for a gateway's sshd."""

from __future__ import annotations

import socket
import threading

import pytest

from glodrik_worker import gatecheck
from glodrik_worker.spec import Gateway
from test_projects import FakeApi


@pytest.fixture
def server():
    """A server on 127.0.0.1 that sends greeting (bytes, or None: nothing) to every connection; its port."""
    sockets = []

    def start(greeting: bytes | None) -> int:
        srv = socket.socket()
        srv.bind(("127.0.0.1", 0))
        srv.listen()
        sockets.append(srv)

        def serve():
            while True:
                try:
                    conn, _ = srv.accept()
                except OSError:
                    return
                if greeting is not None:
                    conn.sendall(greeting)
                sockets.append(conn)

        threading.Thread(target=serve, daemon=True).start()
        return srv.getsockname()[1]

    yield start
    for s in sockets:
        s.close()


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def test_check(server):
    ok = gatecheck.check("127.0.0.1", server(b"SSH-2.0-OpenSSH_9.9\r\n"))
    assert ok.ok and ok.error is None and 0 <= ok.seconds < 5
    assert gatecheck.check("127.0.0.1", server(b"HTTP/1.1 400 Bad Request\r\n")) == gatecheck.Result(
        False, "no SSH answer"
    )
    assert gatecheck.check("127.0.0.1", server(None), timeout=0.3) == gatecheck.Result(False, "timed out")
    assert gatecheck.check("127.0.0.1", closed_port()) == gatecheck.Result(False, "connection refused")
    assert gatecheck.check("no-such-host.invalid", 22) == gatecheck.Result(False, "name not resolved")


def test_checker_and_heartbeat(server):
    """The heartbeat's answer names the gateways; the next heartbeat brings their checks."""
    from glodrik_worker.serve import Heartbeat, Worker

    up, down = server(b"SSH-2.0-x\n"), closed_port()
    targets = [
        {"id": "g-up", "address": "127.0.0.1", "port": up},
        {"id": "g-down", "address": "127.0.0.1", "port": down},
    ]
    api = FakeApi({"state": "online", "resync": False, "self_heal": False, "self_heal_minutes": 5, "gateways": targets})
    hb = Heartbeat(Worker(api, None, "p", "w1", "playbooks"), None)
    hb.beat()
    assert "gateway_checks" not in api.beats[0][1]  # nothing named yet
    hb.beat()
    checks = {c["gateway_id"]: c for c in api.beats[1][1]["gateway_checks"]}
    assert checks["g-up"]["ok"] and checks["g-up"]["error"] is None and checks["g-up"]["seconds"] is not None
    assert checks["g-down"] == {"gateway_id": "g-down", "ok": False, "error": "connection refused", "seconds": None}
    assert gatecheck._LATEST["g-up"].ok and not gatecheck._LATEST["g-down"].ok
    # Nothing to check any more: none sent, none reported as a metric.
    api.answer = {**api.answer, "gateways": []}
    hb.beat()
    hb.beat()
    assert "gateway_checks" not in api.beats[3][1] and gatecheck._LATEST == {}


def test_down_names_the_gateway(server):
    up = Gateway(name="g1", address="127.0.0.1", port=server(b"SSH-2.0-x\n"), gateway=None, label="dmz")
    assert gatecheck.down([up]) is None
    gone = Gateway(name="g2", address="127.0.0.1", port=closed_port(), gateway=None, label="vienna gateway")
    assert gatecheck.down([up, gone]) == (
        f"gateway vienna gateway (127.0.0.1:{gone.port}) can't be reached from this worker: connection refused"
    )
    unnamed = Gateway(name="g3", address="127.0.0.1", port=gone.port, gateway=None)
    assert gatecheck.down([unnamed]).startswith("gateway g3 (")
