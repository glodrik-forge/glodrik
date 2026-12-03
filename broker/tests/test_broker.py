# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Broker state machine against a fake ssh. No hosts needed."""

from __future__ import annotations

import json
import os
import socket
import stat
import sys
import textwrap
import threading
import time
from pathlib import Path

import pytest

FAKE_SSH = textwrap.dedent("""\
    #!{python}
    # Fake ssh master: binds the control socket and waits. Host "bad" fails
    # like a host key error; host "slowpw" checks the askpass environment.
    import os, socket, sys, time
    args = sys.argv[1:]
    host = args[-1]
    path = next(a.split("=", 1)[1] for a in args if a.startswith("ControlPath="))
    path = path.replace("%n", host)
    if host == "bad":
        print("Host key verification failed.", file=sys.stderr)
        sys.exit(255)
    if host == "pw" and open(os.environ["GLODRIK_PASSWORD_FILE"]).read() != "secret":
        print("Permission denied (password).", file=sys.stderr)
        sys.exit(255)
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    s.listen()
    while os.path.exists(path):
        time.sleep(0.05)
    # Like a real master after -O stop: keeps running without its socket.
    time.sleep(3600)
""")


@pytest.fixture
def env(tmp_path, monkeypatch):
    fake = tmp_path / "ssh"
    fake.write_text(FAKE_SSH.format(python=sys.executable))
    fake.chmod(fake.stat().st_mode | stat.S_IXUSR)
    shared, logs = tmp_path / "cp", tmp_path / "log"
    monkeypatch.setenv("GLODRIK_SSH", str(fake))
    monkeypatch.setenv("GLODRIK_BROKER_SHARED", str(shared))
    monkeypatch.setenv("GLODRIK_BROKER_LOGS", str(logs))
    import importlib
    import glodrik_broker.__main__ as broker_mod

    importlib.reload(broker_mod)
    (tmp_path / "pw").write_text("secret")
    return broker_mod, tmp_path, shared


def start(broker_mod, tmp_path, hosts, **config):
    b = broker_mod.Broker({"ssh_config": str(tmp_path / "cfg"), "hosts": hosts, **config})
    t = threading.Thread(target=b.run, daemon=True)
    t.start()
    return b, t


def wait_for(cond, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return True
        time.sleep(0.05)
    return False


def status(shared):
    try:
        return json.loads((shared / "status.json").read_text())
    except OSError, ValueError:
        return {}


def test_up_failed_and_ready(env):
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}, "bad": {}, "pw": {"password_file": str(tmp / "pw")}})
    try:
        assert wait_for(lambda: status(shared).get("ready"))  # listening; the masters open meanwhile
        assert wait_for(lambda: status(shared)["hosts"] == {"bad": "failed", "good": "up", "pw": "up"})
        assert (shared / "m" / "good").exists()
        assert "Host key verification failed" in (shared / "err" / "bad").read_text()
        assert (shared / "hosts").read_text() == "bad\ngood\npw\n"
    finally:
        b.stopping = True
        t.join(10)
    assert not (shared / "m" / "good").exists()


def test_reconnects_after_socket_removed(env):
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}})
    try:
        assert wait_for(lambda: status(shared).get("hosts", {}).get("good") == "up")
        first = b.masters["good"].proc.pid
        (shared / "m" / "good").unlink()  # what ssh -O stop does
        assert wait_for(
            lambda: b.masters["good"].proc and b.masters["good"].proc.pid != first and (shared / "m" / "good").exists()
        )
    finally:
        b.stopping = True
        t.join(10)


def test_wrong_password_reported(env):
    mod, tmp, shared = env
    (tmp / "pw").write_text("wrong")
    b, t = start(mod, tmp, {"pw": {"password_file": str(tmp / "pw")}})
    try:
        assert wait_for(lambda: status(shared).get("hosts", {}).get("pw") == "failed")
        assert "Permission denied" in (shared / "err" / "pw").read_text()
    finally:
        b.stopping = True
        t.join(10)


def ask(shared, host, **req):
    """What the EE's ssh wrapper does: one request, one answer."""
    assert wait_for(lambda: status(shared).get("ready"))
    with socket.socket(socket.AF_UNIX) as s:
        s.settimeout(15)
        s.connect(str(shared / "broker.sock"))
        s.sendall(json.dumps({"host": host, **req}).encode() + b"\n")
        return json.loads(s.makefile().readline())


RUNTIME = {
    "groups": {
        "new_linux": {"order": [1, 1, "new_linux"], "ancestors": [], "credential": "deploy"},
        "web": {"order": [2, 1, "web"], "ancestors": ["new_linux"], "credential": None},
        "dmz": {"order": [1, 1, "dmz"], "ancestors": [], "gateway": "outer"},
    },
    "credentials": {
        "deploy": {"options": ["User=deploy", "IdentityFile=/broker/ssh/keys/deploy"]},
        "fallback": {"options": ["User=fallback"]},
    },
    "default_credential": "fallback",
    "reserved_prefixes": ["glodrik-gw-"],
}


def test_connections_on_demand(env):
    """Only prewarmed hosts open at once; others when the EE asks, and the answer waits for the master."""
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}, "later": {}, "bad": {}}, prewarm=["good"])
    try:
        assert wait_for(lambda: status(shared).get("hosts") == {"good": "up"})
        assert not (shared / "m" / "later").exists()
        assert ask(shared, "later") == {"ok": True}
        assert (shared / "m" / "later").exists()
        assert ask(shared, "good") == {"ok": True}
        assert "Host key verification failed" in ask(shared, "bad")["error"]
        assert "Host key verification failed" in ask(shared, "bad")["error"]  # in its backoff: at once
        assert ask(shared, "nope", address="10.9.9.9") == {"error": "not in this job's scope"}  # no runtime hosts
    finally:
        b.stopping = True
        t.join(10)


def test_runtime_hosts_get_their_groups_credential(env):
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}}, prewarm=[], runtime=RUNTIME)
    try:
        assert ask(shared, "fresh", address="10.9.9.9", port=2222, groups=["web"]) == {"ok": True}
        opts = b.masters["fresh"].options
        assert opts[:2] == ["HostName=10.9.9.9", "Port=2222"] and "User=deploy" in opts  # from web's parent
        assert ask(shared, "other", address="10.9.9.8", groups=["unknown"]) == {"ok": True}
        assert "User=fallback" in b.masters["other"].options  # the job's default
        assert "can't be a host's name" in ask(shared, "glodrik-gw-x", address="10.9.9.6")["error"]
        assert "isn't an address" in ask(shared, "evil", address="-oProxyCommand=sh")["error"]
        assert ask(shared, "x", nonsense=True, groups="web") == {"error": "malformed request"}
    finally:
        b.stopping = True
        t.join(10)


def test_strict_scope_refuses_others(env):
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}}, scope="strict", runtime=RUNTIME)
    try:
        assert ask(shared, "good") == {"ok": True}
        assert ask(shared, "fresh", address="10.9.9.9", groups=["web"]) == {
            "error": "not in this job's scope (strict scope)"
        }
    finally:
        b.stopping = True
        t.join(10)


def test_become_password_only_with_a_connection(env):
    """Glodrik's become plugins get the host credential's become password once the host is connected; a host
    whose credential has none gets null, a host outside the scope nothing."""
    mod, tmp, shared = env
    (tmp / "bpw").write_text("sudo-secret")
    runtime = {
        **RUNTIME,
        "credentials": {
            **RUNTIME["credentials"],
            "deploy": {**RUNTIME["credentials"]["deploy"], "become_file": str(tmp / "bpw")},
        },
    }
    b, t = start(mod, tmp, {"good": {"become_file": str(tmp / "bpw")}, "nobecome": {}}, prewarm=[], runtime=runtime)
    try:
        assert ask(shared, "good", become=True) == {"ok": True, "become_password": "sudo-secret"}
        assert ask(shared, "good") == {"ok": True}  # the ssh wrapper's request: no password
        assert ask(shared, "nobecome", become=True) == {"ok": True, "become_password": None}
        assert ask(shared, "fresh", address="10.9.9.9", groups=["web"], become=True) == {
            "ok": True,
            "become_password": "sudo-secret",
        }  # its group's credential
        assert "error" in ask(shared, "bad", become=True)
    finally:
        b.stopping = True
        t.join(10)


def test_runtime_host_behind_a_gateway_waits_for_its_certificate(env):
    """The broker asks for a certificate naming the host's address, starts its login once the worker put
    the certificate there, and fails the host with the worker's reason otherwise."""
    mod, tmp, shared = env
    (tmp / "certreq").mkdir()
    (tmp / "runtime").mkdir()
    runtime = {
        **RUNTIME,
        "gateways": {"outer": "glodrik-gw-outer"},
        "cert_requests": str(tmp / "certreq"),
        "certificates": str(tmp / "runtime"),
    }
    b, t = start(mod, tmp, {}, prewarm=[], runtime=runtime)

    def worker():  # what the worker's Certifier does
        for _ in range(200):
            for req in (tmp / "certreq").glob("[0-9]*.json"):
                ask_ = json.loads(req.read_text())
                if ask_["host"] == "behind":
                    assert ask_["destination"] == "10.9.9.7:22"
                    (tmp / "runtime" / f"{req.stem}-cert.pub").write_text("cert")
                else:
                    (tmp / "certreq" / f"{req.stem}.error").write_text("strict scope: no hosts added at run time")
                req.rename(req.with_suffix(".done"))
            time.sleep(0.05)

    threading.Thread(target=worker, daemon=True).start()
    try:
        assert ask(shared, "behind", address="10.9.9.7", groups=["dmz"]) == {"ok": True}
        proxy = next(o for o in b.masters["behind"].options if o.startswith("ProxyCommand="))
        assert f"CertificateFile={tmp}/runtime/1-cert.pub" in proxy and proxy.endswith("glodrik-gw-outer")
        assert ask(shared, "refused", address="10.9.9.6", groups=["dmz"]) == {
            "error": "strict scope: no hosts added at run time"
        }
    finally:
        b.stopping = True
        t.join(10)


def test_connection_attempts_recorded(env, tmp_path):
    """Each attempt goes to connections.jsonl with its gateway and outcome, for the worker's figures; no host names."""
    mod, tmp, shared = env
    (tmp / "wrong").write_text("nope")
    b, t = start(mod, tmp, {"good": {"gateway": "gw-1"}, "bad": {}, "pw": {"password_file": str(tmp / "wrong")}})
    try:
        assert wait_for(
            lambda: len(status(shared).get("hosts", {})) == 3 and "connecting" not in status(shared)["hosts"].values()
        )
    finally:
        b.stopping = True
        t.join(10)
    lines = [json.loads(x) for x in (tmp / "log" / "connections.jsonl").read_text().splitlines()]
    got = sorted((x["gateway"] or "", x["result"]) for x in lines)
    assert got == [("", "auth_failed"), ("", "failed"), ("gw-1", "ok")]
    assert all(x["seconds"] >= 0 for x in lines) and "good" not in (tmp / "log" / "connections.jsonl").read_text()


def test_outcomes():
    import glodrik_broker.__main__ as mod

    o = mod.Broker.outcome
    assert o("Permission denied (publickey,password).") == "auth_failed"
    assert o("ssh: connect to host 10.0.0.9 port 22: Connection timed out") == "unreachable"
    assert o("no connection after 30s") == "unreachable"
    assert o("Host key verification failed.") == "failed"
