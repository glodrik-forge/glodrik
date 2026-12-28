# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The WinRM relay against a fake Windows host: an HTTP server that takes basic logins. Real logins (NTLM, CredSSP, ...)
need a Windows."""

from __future__ import annotations

import base64
import http.server
import os
import socket
import sys
import textwrap
import threading
import time
import urllib.error
import urllib.request

import pytest

from glodrik_broker import winrm
from glodrik_broker.__main__ import Broker

MESSAGE = b'<s:Envelope xmlns:s="x"><s:Header><a:To xmlns:a="y">http://127.0.0.1:5985/win/wsman</a:To></s:Header></s:Envelope>'


class Windows(http.server.ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self):
        self.seen: list[tuple[str, bytes]] = []
        self.status, self.answer = 200, b"<ok/>"
        super().__init__(("127.0.0.1", 0), WindowsHandler)
        threading.Thread(target=self.serve_forever, daemon=True).start()


class WindowsHandler(http.server.BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server: Windows

    def log_message(self, *args):
        pass

    def do_POST(self):
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        login = base64.b64decode(self.headers.get("Authorization", "Basic ").split(" ", 1)[1]).decode()
        self.server.seen.append((login, body))
        status, answer = (self.server.status, self.server.answer) if login == "LAB\\ops:secret" else (401, b"")
        self.send_response(status)
        if status == 401:
            self.send_header("WWW-Authenticate", 'Basic realm="WSMAN"')
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)


@pytest.fixture
def windows():
    server = Windows()
    yield server
    server.shutdown()


@pytest.fixture
def login(tmp_path):
    (tmp_path / "pw").write_text("secret")
    (tmp_path / "wrong").write_text("nope")
    return tmp_path


def settings(windows, **more):
    return {"connection": "winrm", "auth": "basic", "protocol": "http", "port": windows.server_address[1], **more}


def host(windows, login, password="pw", **more):
    return {
        "password_file": str(login / password),
        "become_file": str(login / "pw"),
        "winrm": {"address": "127.0.0.1", "connection": settings(windows, **more), "username": "LAB\\ops"},
    }


def relay(hosts, **config):
    broker = Broker({"ssh_config": "/dev/null", "hosts": hosts, "winrm_port": 1, **config})
    figures: list = []
    r = winrm.Relay(broker.target, 0, lambda *a: figures.append(a[:2]))
    r.start()
    return broker, r, figures


def post(r, path, body=MESSAGE):
    """As an Ansible plugin does: the relay's answer, with a dummy login."""
    req = urllib.request.Request(  # noqa: S310
        f"http://127.0.0.1:{r.port}/{path}", data=body, headers={"Authorization": "Basic eDp4"}
    )
    try:
        with urllib.request.urlopen(req, timeout=10) as answer:  # noqa: S310
            return answer.status, answer.read().decode()
    except urllib.error.HTTPError as e:
        return e.code, e.read().decode()


def test_logs_in_for_the_ee(windows, login):
    """The host gets the credential's login, not the EE's dummy, and a message addressed to itself."""
    _, r, figures = relay({"win": host(windows, login)})
    assert post(r, "win/wsman") == (200, "<ok/>")
    who, body = windows.seen[-1]
    assert who == "LAB\\ops:secret"
    assert f"http://127.0.0.1:{windows.server_address[1]}/wsman".encode() in body and b"/win/wsman" not in body
    assert figures == [(None, "ok")]
    assert post(r, "win/wsman", b"") == (200, "")  # pywinrm's first message


def test_passes_windows_faults_on(windows, login):
    _, r, _ = relay({"win": host(windows, login)})
    windows.status, windows.answer = 500, b"<fault/>"
    assert post(r, "win/wsman") == (500, "<fault/>")
    windows.status, windows.answer = 503, b""
    status, text = post(r, "win/wsman")
    assert status == 500 and "answered with HTTP status 503" in text


def test_a_refused_login_isnt_repeated(windows, login):
    """Another try right away would count towards locking the account."""
    _, r, figures = relay({"win": host(windows, login, "wrong")})
    for _ in range(3):
        status, text = post(r, "win/wsman")
        assert status == 500 and "no connection to win: login refused (basic)" in text
    assert len(windows.seen) == 1 and figures == [(None, "auth_failed")]


def test_says_why_there_is_no_connection(windows, login):
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        free = s.getsockname()[1]
    hosts = {
        "down": host(windows, login, port=free),
        "template": host(windows, login, auth={"invalid": "ansible_psrp_auth: '{{ x }}': <why>"}),
        "error": {"error": "ansible_port: 'x': not a value for it"},
        "nocert": host(windows, login, auth="certificate"),
        "psrp": host(windows, login, connection="psrp"),
        "linux": {},
    }
    _, r, figures = relay(hosts, scope="strict")
    assert "Connection refused" in post(r, "down/wsman")[1]
    assert "&lt;why&gt;" in post(r, "template/wsman")[1]
    assert "not a value for it" in post(r, "error/wsman")[1]
    assert "no client certificate" in post(r, "nocert/wsman")[1]
    assert "Cannot use message encryption with auth" in post(r, "psrp/wsman")[1]  # unencrypted, unless told so
    assert "over SSH, not WinRM" in post(r, "linux/wsman")[1]
    assert "scope (strict scope)" in post(r, "other/wsman")[1]
    assert figures == [(None, "unreachable"), (None, "failed")] and not windows.seen


def test_checks_the_logins_at_once(windows, login, monkeypatch):
    """For a test run: which of the planned Windows hosts don't take the login."""
    hosts = {
        "win": host(windows, login),
        "odd": host(windows, login),
        "wrong <1>": host(windows, login, "wrong"),
        "later": host(windows, login, "wrong"),
    }
    broker, r, _ = relay(hosts, prewarm=["win", "wrong <1>"], check_winrm=True)
    shared = login / "cp"
    (shared / "err").mkdir(parents=True)
    monkeypatch.setattr(sys.modules[Broker.__module__], "SHARED", shared)
    broker.winrm_port = r.port
    assert broker.checked == {"win": "connecting", "wrong <1>": "connecting"}
    broker.check_winrm()
    deadline = time.monotonic() + 10
    while "connecting" in broker.checked.values() and time.monotonic() < deadline:
        time.sleep(0.05)
    assert broker.checked == {"win": "up", "wrong <1>": "failed"}
    assert (shared / "err" / "wrong <1>").read_text().startswith("login refused (basic)")
    # A host that answers with a fault of its own was reached.
    windows.status, windows.answer = 500, b"<fault/>"
    assert winrm.login_error(r.port, "odd") is None


def test_hosts_added_at_run_time(windows, login):
    """Their login comes from their groups, the closest in Ansible's order winning."""
    runtime = {
        "groups": {
            "parent": {"order": [1, 1, "parent"], "ancestors": [], "credential": "c", "connection": {"port": 1}},
            "child": {
                "order": [2, 1, "child"],
                "ancestors": ["parent"],
                "connection": {"port": windows.server_address[1]},
            },
        },
        "credentials": {
            "c": {
                "options": [],
                "password_file": str(login / "pw"),
                "become_file": str(login / "pw"),
                "winrm": {"username": "LAB\\ops"},
                "connection": {"connection": "winrm", "auth": "basic", "protocol": "http"},
            }
        },
    }
    broker, r, _ = relay({}, runtime=runtime)
    assert post(r, "new/wsman?address=127.0.0.1&port=&groups=child") == (200, "<ok/>")
    assert "no credential" in post(r, "lost/wsman?address=127.0.0.1&groups=")[1]
    assert "isn't an address" in post(r, "odd/wsman?address=-oProxyCommand&groups=child")[1]
    m = broker.master_for("new", {"host": "new", "address": "127.0.0.1", "port": 22, "groups": ["child"]})
    assert m.winrm and "new" not in broker.masters  # no SSH connection for it


def ask(broker, request):
    a, b = socket.socketpair()
    with b:
        broker.buffers[a] = b""
        broker.handle(a, request)
        return b.recv(4096).decode()


def test_become_password_without_ssh(windows, login):
    broker, _, _ = relay({"win": host(windows, login)})
    assert "win" not in broker.masters  # nothing to open at once
    assert ask(broker, b'{"host": "win", "become": true}') == '{"ok": true, "become_password": "secret"}\n'
    assert "over WinRM, not SSH" in ask(broker, b'{"host": "win"}')


FAKE_SSH = textwrap.dedent("""\
    #!{python}
    # ssh -L <socket>:<host>:<port>: forwards for the destination the gateway allows, else fails as ssh does.
    import socket, sys, threading
    path, host, port = sys.argv[sys.argv.index("-L") + 1].split(":")
    if sys.argv[-1] == "down":
        print("ssh: connect to host gw port 2222: Connection refused", file=sys.stderr)
        sys.exit(255)
    s = socket.socket(socket.AF_UNIX)
    s.bind(path)
    s.listen()
    def copy(a, b):
        while data := a.recv(65536):
            b.sendall(data)
    while True:
        here = s.accept()[0]
        there = socket.create_connection((host, int(port)))
        for pair in ((here, there), (there, here)):
            threading.Thread(target=copy, args=pair, daemon=True).start()
""")


def test_through_a_gateway(windows, login, tmp_path, monkeypatch):
    fake = tmp_path / "ssh"
    fake.write_text(FAKE_SSH.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setattr("glodrik_broker.__main__.SSH", str(fake))
    up, down = host(windows, login), host(windows, login)
    up |= {"gateway": "id", "gateway_alias": "up"}
    down |= {"gateway": "id", "gateway_alias": "down"}
    broker, r, figures = relay({"up": up, "down": down})
    assert post(r, "up/wsman") == (200, "<ok/>")
    assert "its gateway: ssh: connect to host gw port 2222: Connection refused" in post(r, "down/wsman")[1]
    assert figures == [("id", "ok"), ("id", "unreachable")]
    broker.targets["up"].way.__self__.close()  # it broke: opened again
    assert post(r, "up/wsman") == (200, "<ok/>")


def test_kerberos(tmp_path, monkeypatch):
    """The domain controllers credentials name: a krb5.conf, behind gateways through tunnels."""
    fake = tmp_path / "ssh"
    fake.write_text(FAKE_SSH.format(python=sys.executable))
    fake.chmod(0o755)
    monkeypatch.setattr("glodrik_broker.__main__.SSH", str(fake))
    monkeypatch.setenv("KRB5_CONFIG", "/etc/krb5.conf")
    (tmp_path / "pw").write_text("x")

    def entry(address, username="ops@lab.test", auth="kerberos", **more):
        connection = {"connection": "psrp", "auth": auth, "domain_controllers": ["dc1.lab.test", "fd00::1"]}
        login = {"address": address, "connection": connection, "username": username}
        return {"password_file": str(tmp_path / "pw"), "winrm": login, **more}

    broker, r, _ = relay(
        {
            "web.lab.test": entry("10.0.0.1"),
            "named": entry("10.0.0.2"),
            "behind": entry("web2.lab.test", gateway="id", gateway_alias="up"),
            "local": entry("10.0.0.3", username="LAB\\ops"),
        }
    )
    tunnels = broker.kerberos.tunnels["LAB.TEST", "up"]
    assert [t.destination for t in tunnels] == ["dc1.lab.test:88", "[fd00::1]:88"]
    broker.kerberos.install(str(tmp_path / "krb5.conf"))
    assert (tmp_path / "krb5.conf").read_text().split() == [
        *("[realms]", "LAB.TEST", "=", "{"),
        *(w for t in tunnels for w in ("kdc", "=", t.path)),
        *("kdc", "=", "dc1.lab.test:88", "kdc", "=", "[fd00::1]:88", "}"),
    ]
    assert os.environ["KRB5_CONFIG"] == f"{tmp_path}/krb5.conf:/etc/krb5.conf"
    web = broker.target("web.lab.test", {})
    assert web.username == "ops@LAB.TEST"
    # A ticket is for a name: the host's, where its address is an IP address.
    assert web.options["negotiate_hostname_override"] == "web.lab.test"
    assert "Kerberos needs the host's DNS name, and its address is 10.0.0.2" in post(r, "named/wsman")[1]
    broker.target("behind", {}).prepare()
    assert os.path.exists(tunnels[0].path) and not os.path.exists(tunnels[1].path)
    assert "need the username as user@domain" in post(r, "local/wsman")[1]
    for t in tunnels:
        t.close()


def test_certificate_text():
    import requests

    e = requests.exceptions.SSLError(
        "[SSL: CERTIFICATE_VERIFY_FAILED] certificate verify failed: self-signed (_ssl.c:1)"
    )
    assert winrm.reason(e, winrm.Target("win"))[1] == "win:5986: its certificate isn't trusted: self-signed"
