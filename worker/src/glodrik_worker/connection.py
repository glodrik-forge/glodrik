# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""How a host is connected to: SSH, or WinRM for Windows (Ansible's psrp and winrm connections).

Ansible's own connection variables of the inventory, its groups and hosts are read into settings with one name per
thing, whichever of the two WinRM plugins a variable belongs to. A machine credential has settings too. They merge like
variables: the credential's first, then the inventory's, the groups' in Ansible's order and the host's own.

For WinRM hosts the settings go to the broker, which logs in (broker: winrm.py); the EE's plugin talks to the broker's
relay (RELAY_VARS) and gets no login.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from typing import Any

WINRM = ("psrp", "winrm")
CONNECTIONS = ("ssh", "local", *WINRM)
AUTHS = ("basic", "certificate", "negotiate", "kerberos", "ntlm", "credssp")
WINDOWS_SHELLS = ("cmd", "powershell")
RELAY_PORT = 5985  # on the loopback of the job's own network namespace
HTTP_PORT, HTTPS_PORT = 5985, 5986
KDC_PORT = 88
ADDRESS_RE = re.compile(r"^[A-Za-z0-9.:_-]{1,253}$")
# CredSSP encrypts in pieces over HTTP, which adds up to 8 KB to a message; with psrp's own size (512000, WinRM's
# limit) the host would refuse the largest ones.
CREDSSP_HTTP_ENVELOPE = 500_000


def bare(value: Any) -> Any:
    """A value without ansible-inventory's no-template mark ({"__ansible_unsafe": …})."""
    return value["__ansible_unsafe"] if isinstance(value, dict) and set(value) == {"__ansible_unsafe"} else value


def _bool(v: Any) -> bool:
    if isinstance(v, bool):
        return v
    s = str(v).lower()
    if s in ("true", "yes", "on", "1"):
        return True
    if s in ("false", "no", "off", "0"):
        return False
    raise ValueError


def _port(v: Any) -> int:
    if isinstance(v, bool) or not 1 <= (port := int(v)) <= 65535:
        raise ValueError
    return port


def _seconds(v: Any) -> int:
    if isinstance(v, bool) or (n := int(v)) < 0:
        raise ValueError
    return n


def _text(v: Any) -> str:
    if not isinstance(v, str) or not v or any(ord(c) < 32 for c in v):
        raise ValueError
    return v


def _one_of(*allowed: str, **aliases: Any) -> Callable[[Any], Any]:
    def check(v: Any) -> Any:
        s = str(v).lower()
        if s in aliases:
            return aliases[s]
        if s not in allowed:
            raise ValueError
        return s

    return check


def _connection(v: Any) -> str:
    return _one_of(*CONNECTIONS)(str(v).removeprefix("ansible.builtin."))


def _transport(v: Any) -> str:
    """ansible_winrm_transport: the plugin tries a list's entries in turn, the relay takes the first."""
    if isinstance(v, str):
        v = v.split(",")
    first = str(v[0]).strip() if isinstance(v, list) and v else ""
    return _one_of(*AUTHS, plaintext="basic", ssl="basic")(first)


_validation = _one_of(validate=True, ignore=False, legacy_requests=True)
_protocol = _one_of("http", "https")
_encryption = _one_of("auto", "always", "never")
_auth = _one_of(*AUTHS)
_mechanism = _one_of("auto", "ntlm", "kerberos")
_minimum = _seconds

# Ansible's variable -> the setting it is. A later line wins over an earlier one at the same place.
VARIABLES: dict[str, tuple[str, Callable[[Any], Any]]] = {
    "ansible_connection": ("connection", _connection),
    "ansible_shell_type": ("shell_type", _text),
    "ansible_port": ("port", _port),
    "ansible_winrm_port": ("winrm_port", _port),
    "ansible_winrm_scheme": ("protocol", _protocol),
    "ansible_winrm_path": ("path", _text),
    "ansible_winrm_transport": ("auth", _transport),
    "ansible_winrm_server_cert_validation": ("cert_validation", _validation),
    "ansible_winrm_message_encryption": ("message_encryption", _encryption),
    "ansible_winrm_connection_timeout": ("connection_timeout", _seconds),
    "ansible_winrm_read_timeout_sec": ("read_timeout", _seconds),
    "ansible_winrm_credssp_auth_mechanism": ("credssp_auth_mechanism", _mechanism),
    "ansible_winrm_credssp_disable_tlsv1_2": ("credssp_disable_tlsv1_2", _bool),
    "ansible_winrm_credssp_minimum_version": ("credssp_minimum_version", _minimum),
    "ansible_winrm_kerberos_delegation": ("negotiate_delegate", _bool),
    "ansible_winrm_kerberos_hostname_override": ("negotiate_hostname_override", _text),
    "ansible_winrm_send_cbt": ("negotiate_send_cbt", _bool),
    "ansible_winrm_service": ("negotiate_service", _text),
    "ansible_winrm_proxy": ("proxy", _text),
    "ansible_psrp_port": ("winrm_port", _port),
    "ansible_psrp_protocol": ("protocol", _protocol),
    "ansible_psrp_path": ("path", _text),
    "ansible_psrp_auth": ("auth", _auth),
    "ansible_psrp_cert_validation": ("cert_validation", _validation),
    "ansible_psrp_message_encryption": ("message_encryption", _encryption),
    "ansible_psrp_connection_timeout": ("connection_timeout", _seconds),
    "ansible_psrp_read_timeout": ("read_timeout", _seconds),
    "ansible_psrp_reconnection_retries": ("reconnection_retries", _seconds),
    "ansible_psrp_credssp_auth_mechanism": ("credssp_auth_mechanism", _mechanism),
    "ansible_psrp_credssp_disable_tlsv1_2": ("credssp_disable_tlsv1_2", _bool),
    "ansible_psrp_credssp_minimum_version": ("credssp_minimum_version", _minimum),
    "ansible_psrp_negotiate_delegate": ("negotiate_delegate", _bool),
    "ansible_psrp_negotiate_hostname_override": ("negotiate_hostname_override", _text),
    "ansible_psrp_negotiate_send_cbt": ("negotiate_send_cbt", _bool),
    "ansible_psrp_negotiate_service": ("negotiate_service", _text),
    "ansible_psrp_proxy": ("proxy", _text),
}

# The plugins' variables the EE keeps: they're about the conversation with Windows, not the way there.
PLUGIN_VAR = re.compile(r"^ansible_(psrp|winrm)_")
EE_KEEPS = frozenset(
    {
        "ansible_psrp_configuration_name",
        "ansible_psrp_no_profile",
        "ansible_psrp_operation_timeout",
        "ansible_psrp_read_timeout",
        "ansible_psrp_max_envelope_size",
        "ansible_winrm_connection_timeout",
        "ansible_winrm_operation_timeout_sec",
        "ansible_winrm_read_timeout_sec",
    }
)


def from_vars(variables: dict[str, Any]) -> dict[str, Any]:
    """The settings in some variables. A value that can't be read (a template: the broker connects before Ansible
    runs) is kept as {"invalid": why}, so a more specific place may still replace it."""
    out: dict[str, Any] = {}
    for name, (key, read) in VARIABLES.items():
        if name not in variables or (value := bare(variables[name])) is None:
            continue
        try:
            out[key] = read(value)
        except TypeError, ValueError:
            shown = str(value)[:100]
            why = "templates can't be used for it" if "{{" in shown or "{%" in shown else "not a value for it"
            out[key] = {"invalid": f"{name}: {shown!r}: {why}"}
    return out


def _addresses(v: Any) -> list[str]:
    if not isinstance(v, list) or not all(isinstance(a, str) and ADDRESS_RE.match(a) for a in v):
        raise ValueError
    return v


CREDENTIAL_KEYS: dict[str, Callable[[Any], Any]] = {
    "connection": _one_of("ssh", *WINRM),
    "port": _port,
    "protocol": _protocol,
    "auth": _auth,
    "cert_validation": _bool,
    "message_encryption": _encryption,
    "shell_type": _one_of(*WINDOWS_SHELLS),
    "domain_controllers": _addresses,  # for Kerberos; Ansible has no variable for them
}


def from_credential(value: Any, where: str) -> dict[str, Any]:
    """A machine credential's settings, as the API sends them."""
    if value is None:
        return {}
    if not isinstance(value, dict) or (unknown := sorted(set(value) - set(CREDENTIAL_KEYS))):
        raise ValueError(f"{where}: invalid connection {unknown if isinstance(value, dict) else value!r}")
    out = {}
    for key, v in value.items():
        try:
            out[key] = CREDENTIAL_KEYS[key](v)
        except TypeError, ValueError:
            raise ValueError(f"{where}: invalid connection {key} {v!r}") from None
    return out


def merge(*layers: dict[str, Any]) -> dict[str, Any]:
    return {k: v for layer in layers for k, v in layer.items()}


def invalid(settings: dict[str, Any]) -> str | None:
    """What's wrong with them, if anything; what only WinRM uses doesn't matter to other hosts."""
    used = settings if is_winrm(settings) else {k: settings[k] for k in ("connection", "port") if k in settings}
    bad = [v["invalid"] for _, v in sorted(used.items()) if isinstance(v, dict)]
    return "; ".join(bad) or None


def is_winrm(settings: dict[str, Any]) -> bool:
    return settings.get("connection") in WINRM


def is_windows(settings: dict[str, Any]) -> bool:
    return is_winrm(settings) or settings.get("shell_type") in WINDOWS_SHELLS


def port(settings: dict[str, Any]) -> int:
    """The port in effect; as Ansible's plugins, WinRM is HTTPS unless told otherwise (also by port 5985)."""
    given = settings.get("winrm_port", settings.get("port")) if is_winrm(settings) else settings.get("port")
    if isinstance(given, int):
        return given
    if not is_winrm(settings):
        return 22
    return HTTP_PORT if settings.get("protocol") == "http" else HTTPS_PORT


def is_http(settings: dict[str, Any]) -> bool:
    return (settings.get("protocol") or ("http" if port(settings) == HTTP_PORT else "https")) == "http"


def relay_vars(path: str) -> dict[str, Any]:
    """What points both plugins at the broker's relay; the login is a dummy, the relay has the host's."""
    return {
        "ansible_psrp_host": "127.0.0.1",
        "ansible_psrp_port": RELAY_PORT,
        "ansible_psrp_protocol": "http",
        "ansible_psrp_path": path,
        "ansible_psrp_user": "glodrik",
        "ansible_psrp_auth": "basic",
        "ansible_psrp_message_encryption": "never",
        "ansible_psrp_ignore_proxy": True,
        "ansible_winrm_host": "127.0.0.1",
        "ansible_winrm_port": RELAY_PORT,
        "ansible_winrm_scheme": "http",
        "ansible_winrm_path": f"/{path}",
        "ansible_winrm_user": "glodrik",
        "ansible_winrm_password": "none",  # noqa: S105 - both plugins read it
        "ansible_winrm_transport": "basic",
        "ansible_winrm_message_encryption": "never",
    }


# For hosts the playbook adds: the relay is told what the SSH wrapper tells the broker.
RUNTIME_PATH = (
    "{{ inventory_hostname }}/wsman?address={{ ansible_host | default(inventory_hostname) | urlencode }}"
    "&port={{ ansible_port | default('') }}&groups={{ group_names | join(',') | urlencode }}"
)


def without_connection(variables: dict[str, Any]) -> dict[str, Any]:
    """Variables for the EE, without the plugins' ones the broker uses instead."""
    return {k: v for k, v in variables.items() if not PLUGIN_VAR.match(k) or k in EE_KEEPS}
