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


def start(broker_mod, tmp_path, hosts):
    b = broker_mod.Broker({"ssh_config": str(tmp_path / "cfg"), "hosts": hosts})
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
    except (OSError, ValueError):
        return {}


def test_up_failed_and_ready(env):
    mod, tmp, shared = env
    b, t = start(mod, tmp, {"good": {}, "bad": {}, "pw": {"password_file": str(tmp / "pw")}})
    try:
        assert wait_for(lambda: status(shared).get("ready"))
        st = status(shared)["hosts"]
        assert st == {"bad": "failed", "good": "up", "pw": "up"}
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
        assert wait_for(lambda: b.masters["good"].proc and b.masters["good"].proc.pid != first
                        and (shared / "m" / "good").exists())
    finally:
        b.stopping = True
        t.join(10)


def test_wrong_password_reported(env):
    mod, tmp, shared = env
    (tmp / "pw").write_text("wrong")
    b, t = start(mod, tmp, {"pw": {"password_file": str(tmp / "pw")}})
    try:
        assert wait_for(lambda: status(shared).get("ready"))
        assert status(shared)["hosts"]["pw"] == "failed"
        assert "Permission denied" in (shared / "err" / "pw").read_text()
    finally:
        b.stopping = True
        t.join(10)
