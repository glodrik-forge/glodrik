# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How hosts are connected to: SSH or WinRM, from credentials' settings and Ansible's variables."""

from __future__ import annotations

import json

import pytest

from glodrik_worker import connection, jobdir
from glodrik_worker.spec import SpecError, connection_settings, parse

WIN = {"kind": "ssh", "platform": "windows", "username": "LAB\\ops", "password": "pw", "become_password": "bpw"}


def spec(hosts, groups=None, credentials=None, **more):
    return parse(
        {
            "version": 1,
            "job_id": "j",
            "ee_image": "ee",
            "project_dir": "/nonexistent",
            "playbook": "site.yml",
            "credentials": {
                "win": WIN,
                "unix": {"kind": "ssh", "username": "deploy", "password": "pw"},
                **(credentials or {}),
            },
            "gateways": {"gw": {"address": "10.0.0.1", "port": 2222}},
            "inventory": {
                "hosts": {n: {"address": "10.2.0.1", **h} for n, h in hosts.items()},
                "groups": groups or {},
                "vars": more.pop("inventory_vars", {}),
            },
            **more,
        }
    )


def settings(host, **kw):
    s = connection_settings(spec({"h": host}, **kw), "h")
    return s, connection.port(s)


def test_credential_is_the_default():
    s, port = settings({"credential": "win"})
    assert (s["connection"], port, connection.is_http(s)) == ("psrp", 5986, False)
    http = {**WIN, "connection": {"connection": "winrm", "protocol": "http", "auth": "credssp"}}
    s, port = settings({"credential": "http"}, credentials={"http": http})
    assert (s["connection"], s["auth"], port) == ("winrm", "credssp", 5985)
    s, port = settings({"credential": "port"}, credentials={"port": {**WIN, "connection": {"port": 5985}}})
    assert port == 5985 and connection.is_http(s)  # as Ansible's plugins read that port


def test_variables_win_the_closest_last():
    groups = {
        "all_windows": {"children": ["dc"], "vars": {"ansible_psrp_auth": "kerberos", "ansible_port": 1000}},
        "dc": {"hosts": ["h"], "credential": "win", "vars": {"ansible_winrm_transport": ["ntlm"]}},
    }
    inventory_vars = {"ansible_psrp_auth": "basic", "ansible_winrm_server_cert_validation": "ignore"}
    s, port = settings({}, groups=groups, inventory_vars=inventory_vars)
    assert (s["auth"], s["cert_validation"], port) == ("ntlm", False, 1000)
    s, port = settings({"port": 5985, "vars": {"ansible_connection": "ssh"}}, groups=groups)
    assert (s["connection"], port) == ("ssh", 5985)


def test_variables_alone_make_a_windows_host():
    """With a plain credential: an inventory as it was written for ansible-playbook."""
    s, port = settings({"credential": "unix", "vars": {"ansible_connection": "ansible.builtin.winrm"}})
    assert (s["connection"], port) == ("winrm", 5986)
    s, port = settings({"credential": "unix"})
    assert "connection" not in s and port == 22


def test_values_that_cant_be_used():
    s, _ = settings({"credential": "win", "vars": {"ansible_psrp_auth": "{{ auth }}", "ansible_psrp_port": "x"}})
    why = connection.invalid(s)
    assert "ansible_psrp_auth: '{{ auth }}': templates can't be used" in why and "ansible_psrp_port: 'x'" in why
    # A closer value replaces it; what only WinRM uses doesn't stop an SSH host.
    group = {"g": {"hosts": ["h"], "vars": {"ansible_psrp_auth": "{{ auth }}"}}}
    assert not connection.invalid(settings({"vars": {"ansible_winrm_transport": "ntlm"}}, groups=group)[0])
    assert not connection.invalid(settings({"credential": "unix"}, groups=group)[0])


@pytest.mark.parametrize(
    "bad",
    [
        {"platform": "beos"},
        {"connection": {"auth": "magic"}},
        {"connection": {"proxy": "x"}},
        {"username": 'a"\nUser root'},
        {"password": None},
        {"username": ""},
    ],
)
def test_bad_credentials_rejected(bad):
    with pytest.raises(SpecError):
        spec({}, credentials={"bad": {**WIN, **bad}})


@pytest.mark.parametrize("var", ["ansible_psrp_host", "ansible_winrm_password", "ansible_psrp_certificate_pem"])
def test_the_relays_own_variables_rejected(var):
    with pytest.raises(SpecError, match=var):
        spec({"h": {"vars": {var: "x"}}})


def test_jobs_cant_change_connections():
    for var in ("ansible_connection", "ansible_winrm_transport", "ansible_psrp_protocol"):
        with pytest.raises(SpecError):
            spec({}, extra_vars={var: "winrm"})
    assert spec({}, extra_vars={"ansible_psrp_configuration_name": "JEA"})


def test_inventory_without_windows_is_as_it_was():
    s = spec({"h": {"credential": "unix", "vars": {"a": 1}}})
    s.credentials.pop("win")
    inv = jobdir.inventory(s)["all"]
    assert inv["hosts"] == {"h": {"a": 1}} and set(inv["vars"]) == {
        "ansible_ssh_common_args",
        "ansible_ssh_executable",
        "ansible_ssh_extra_args",
    }


def test_inventory_points_windows_at_the_relay():
    ssh = {**WIN, "connection": {"connection": "ssh", "shell_type": "powershell"}}
    credssp = {**WIN, "connection": {"auth": "credssp", "protocol": "http"}}
    s = spec(
        {
            "w": {"credential": "win", "vars": {"ansible_psrp_proxy": "http://p", "ansible_psrp_read_timeout": 60}},
            "c": {"credential": "credssp"},
            "s": {"credential": "winssh"},
            "l": {"credential": "unix"},
            "b": {"credential": "win", "vars": {"ansible_become_method": "mine.win.admin"}},
        },
        groups={
            "g": {"credential": "win"},
            "v": {"vars": {"ansible_connection": "winrm", "ansible_winrm_scheme": "http"}},
        },
        credentials={"winssh": ssh, "credssp": credssp},
    )
    inv = jobdir.inventory(s)["all"]
    hosts = inv["hosts"]
    w = hosts["w"]
    assert (w["ansible_connection"], w["ansible_psrp_host"], w["ansible_psrp_path"]) == ("psrp", "127.0.0.1", "w/wsman")
    assert w["ansible_become_method"] == "glodrik_runas" and hosts["b"]["ansible_become_method"] != "glodrik_runas"
    assert "ansible_psrp_proxy" not in w and w["ansible_psrp_read_timeout"] == 60
    assert hosts["c"]["ansible_psrp_max_envelope_size"] == 500_000 and "ansible_psrp_max_envelope_size" not in w
    assert hosts["s"] == {
        "ansible_connection": "ssh",
        "ansible_shell_type": "powershell",
        "ansible_become_method": "glodrik_runas",
    }
    assert hosts["l"] == {"ansible_connection": "ssh"}
    # Hosts the playbook adds: the connection of their group's credential, and the relay by name.
    assert inv["children"]["g"]["vars"] == {"ansible_connection": "psrp", "ansible_become_method": "glodrik_runas"}
    assert inv["children"]["v"]["vars"]["ansible_connection"] == "winrm"
    assert "ansible_winrm_scheme" not in inv["children"]["v"]["vars"]
    assert "inventory_hostname" in inv["vars"]["ansible_psrp_path"]
    assert "pw" not in json.dumps(inv).replace("wsman", "")


def test_broker_gets_the_logins(tmp_path):
    pem = "-----BEGIN CERTIFICATE-----\nAAAA\n"
    cert = {"kind": "ssh", "platform": "windows", "client_certificate": pem, "certificates": "CA"}
    s = spec(
        {
            "w": {"credential": "win", "gateway": "gw"},
            "c": {"credential": "cert"},
            "x": {"credential": "win", "vars": {"ansible_psrp_auth": "{{ a }}"}},
            "s": {"credential": "winssh"},
        },
        groups={"g": {"credential": "winssh"}},
        credentials={"cert": cert, "winssh": {**WIN, "connection": {"connection": "ssh"}}},
    )
    out = tmp_path / "broker"
    jobdir.render_broker(s, out, set(s.hosts))
    cfg = json.loads((out / "broker.json").read_text())
    assert cfg["winrm_port"] == 5985
    w = cfg["hosts"]["w"]
    assert w["winrm"]["username"] == "LAB\\ops" and w["password_file"] == "/broker/pw/win"
    assert (w["gateway"], w["gateway_alias"]) == ("gw", "glodrik-gw-gw")
    c = cfg["hosts"]["c"]["winrm"]
    assert c["connection"]["auth"] == "certificate" and c["ca_file"] == "/broker/pw/cert.ca_file"
    assert (out / "pw" / "cert.certificate_file").read_text() == pem and "AAAA" not in json.dumps(cfg)
    assert "templates can't be used" in cfg["hosts"]["x"]["error"]
    ssh = (out / "ssh" / "config").read_text()
    assert "Host s\n" in ssh and 'User "LAB\\\\ops"' in ssh and "Host w\n" not in ssh
    login = cfg["runtime"]["credentials"]["winssh"]
    assert login["ssh_config"] == "/broker/ssh/login-winssh" and not any("User" in o for o in login["options"])
    assert (out / "ssh" / "login-winssh").read_text() == 'User "LAB\\\\ops"\nInclude /broker/ssh/config\n'
    assert jobdir.gateway_destinations(s, {"w"}) == ["10.2.0.1:5986"]
    assert pem in s.secrets()


def test_domain_controllers_through_gateways():
    dc = {**WIN, "username": "ops@lab.test", "connection": {"domain_controllers": ["dc1"]}}
    hosts = {"w": {"credential": "dc", "gateway": "gw"}, "d": {"credential": "dc"}}
    s = spec(hosts, credentials={"dc": dc})
    assert jobdir.gateway_destinations(s, {"w", "d"}) == ["10.2.0.1:5986", "dc1:88"]
    assert jobdir.gateway_destinations(s, {"d"}) == []
    # For hosts added at run time to a group behind a gateway.
    s = spec(hosts, groups={"g": {"credential": "dc", "gateway": "gw"}}, credentials={"dc": dc})
    assert jobdir.gateway_destinations(s, {"d"}) == ["dc1:88"]


def test_unix_jobs_have_no_relay(tmp_path):
    s = spec({"h": {"credential": "unix"}})
    s.credentials.pop("win")
    jobdir.render_broker(s, tmp_path / "broker", {"h"})
    assert "winrm" not in (tmp_path / "broker" / "broker.json").read_text()


def test_plugins_are_valid_python():
    compile(jobdir.RUNAS_PLUGIN, "runas", "exec")
