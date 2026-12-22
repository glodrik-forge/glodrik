# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Host requests: a host of a template's inventory asks for a run of itself (docs: design/host-requests.md).

Requests come through the proxy's host request port only. The proxy adds the secret GLODRIK_HOST_REQUEST_SECRET,
the client's certificate (nginx's $ssl_client_escaped_cert, checked here, not there) and the client's address; with
the secret, the API trusts the other two. A host proves who it is with its own token or a client certificate that names
it as the template's rules say (a field of the certificate and the value it must have, from the host's variables).
Workers don't check SSH host keys, so a shared secret for all hosts would let whoever holds it send another
host's job, and its passwords, to an address of their choice.
"""

from __future__ import annotations

import hmac
import ipaddress
import re
import secrets
import urllib.parse
import uuid
from dataclasses import dataclass
from datetime import datetime

from cryptography import x509
from cryptography.x509 import verification
from cryptography.x509.oid import NameOID

from . import crypto

MAX_BODY = 64 * 1024
SECRET_HEADER = "x-glodrik-host-request-secret"  # noqa: S105 - a header's name
CERT_HEADER = "x-glodrik-client-cert"
ADDRESS_HEADER = "x-glodrik-host-request-address"
AUTHS = ("token", "certificate")
# Where a client certificate names its host: a DNS name or an IP address of its subject alternative names, or its
# subject's common name.
FIELDS = ("san_dns", "san_ip", "subject_cn")
DEFAULT_MATCH = [{"field": "san_dns", "value": "{{ inventory_hostname }}"}]
MAX_RULES = 10
# A rule's value: text with the host's variables as {{ name }}; nothing else of Jinja (no filters, no expressions).
_VAR = re.compile(r"\{\{\s*([A-Za-z_][A-Za-z0-9_]*)\s*\}\}")
_OWNER = "host_request"


class HostRequestError(Exception):
    def __init__(self, status: int, detail: str):
        super().__init__(detail)
        self.status, self.detail = status, detail


def from_proxy(headers, secret: str | None) -> bool:
    """Whether the request came through the host request port: the proxy's secret, compared in constant time."""
    given = headers.get(SECRET_HEADER) or ""
    return secret is not None and hmac.compare_digest(given.encode(), secret.encode())


def new_token() -> str:
    return secrets.token_urlsafe(32)


def encrypt_token(key: bytes, host_id: uuid.UUID, token: str) -> bytes:
    return crypto.encrypt_value(key, _OWNER, host_id, token)


def decrypt_token(key: bytes, host_id: uuid.UUID, blob: bytes) -> str:
    """Raises crypto.DecryptError when it doesn't decrypt."""
    return crypto.decrypt_value(key, _OWNER, host_id, blob)


def same_token(given: str, token: str) -> bool:
    return hmac.compare_digest(given.encode(), token.encode())


def bearer(headers) -> str | None:
    kind, _, value = (headers.get("authorization") or "").partition(" ")
    return value.strip() or None if kind.lower() == "bearer" else None


def client_certificate(headers) -> x509.Certificate | None:
    """The certificate the client showed the proxy, which checked that the client has its key; None without one."""
    raw = urllib.parse.unquote(headers.get(CERT_HEADER) or "")
    if not raw.strip():
        return None
    try:
        return x509.load_pem_x509_certificate(raw.encode())
    except ValueError:
        raise HostRequestError(400, "the client certificate doesn't read as PEM") from None


def verify_certificate(cert: x509.Certificate, ca_pem: str, now: datetime) -> None:
    """Raises HostRequestError unless the CA (with its intermediates, PEM) signed the client certificate and it is
    valid now. Subject alternative names aren't required, for rules on the common name."""
    try:
        cas = x509.load_pem_x509_certificates(ca_pem.encode())
    except ValueError:
        raise HostRequestError(500, "the template's CA credential has no readable certificates") from None
    leaf = verification.ExtensionPolicy.webpki_defaults_ee().may_be_present(
        x509.SubjectAlternativeName, verification.Criticality.AGNOSTIC, None
    )
    verifier = (
        verification.PolicyBuilder()
        .store(verification.Store(cas))
        .time(now)
        .extension_policies(ca_policy=verification.ExtensionPolicy.webpki_defaults_ca(), ee_policy=leaf)
        .build_client_verifier()
    )
    try:
        verifier.verify(cert, cas)
    except verification.VerificationError as e:
        raise HostRequestError(403, f"the client certificate isn't accepted: {e}") from None


def certificate_values(cert: x509.Certificate) -> dict[str, set[str]]:
    """What each field of the certificate holds: names in lower case, IP addresses in their usual form."""
    try:
        san = cert.extensions.get_extension_for_class(x509.SubjectAlternativeName).value
        dns = {str(x).lower() for x in san.get_values_for_type(x509.DNSName)}
        ips = {str(x) for x in san.get_values_for_type(x509.IPAddress)}
    except x509.ExtensionNotFound:
        dns, ips = set(), set()
    cns = {str(a.value).lower() for a in cert.subject.get_attributes_for_oid(NameOID.COMMON_NAME)}
    return {"san_dns": dns, "san_ip": ips, "subject_cn": cns}


def check_rule_value(value: str) -> str:
    """A rule's value as given, if it uses only {{ name }} placeholders; raises ValueError otherwise."""
    rest = _VAR.sub("", value)
    if any(x in rest for x in ("{{", "}}", "{%", "%}", "{#", "#}")):
        raise ValueError("only variables as {{ name }}, without filters or expressions")
    return value


def render(value: str, variables: dict) -> str | None:
    """The rule's value for a host: its placeholders filled from the variables; None if one is missing or isn't a
    plain value."""
    missing = False

    def fill(match: re.Match) -> str:
        nonlocal missing
        found = variables.get(match.group(1))
        if isinstance(found, bool) or not isinstance(found, (str, int, float)) or str(found) == "":
            missing = True
            return ""
        return str(found)

    out = _VAR.sub(fill, value).strip()
    return None if missing or not out else out


def matches(values: dict[str, set[str]], rules: list[dict], variables: dict) -> bool:
    """Whether one of the rules holds for the certificate's values and the host's variables."""
    for rule in rules:
        wanted = render(rule["value"], variables)
        if wanted is None:
            continue
        if rule["field"] == "san_ip":
            try:
                wanted = str(ipaddress.ip_address(wanted))
            except ValueError:
                continue
        else:
            wanted = wanted.lower()
        if wanted in values.get(rule["field"], set()):
            return True
    return False


@dataclass(frozen=True)
class Call:
    """What a request asks for: the host by its inventory name (from the body, or the certificate's name), the
    address it reports, and the variables for the job."""

    host: str | None
    address: str | None
    variables: dict


def parse(payload: object) -> Call:
    """The JSON body: {"host": name, "address": an IP address, "vars": {...}}, each optional."""
    if payload is None:
        payload = {}
    if not isinstance(payload, dict):
        raise HostRequestError(400, "the body must be a JSON object")
    unknown = sorted(set(payload) - {"host", "address", "vars"})
    if unknown:
        raise HostRequestError(400, f"unknown keys: {', '.join(unknown)}; variables go in vars")
    host, address, variables = payload.get("host"), payload.get("address"), payload.get("vars") or {}
    if host is not None and (not isinstance(host, str) or not host.strip() or len(host) > 253):
        raise HostRequestError(400, "host: the host's name in the inventory")
    if address is not None:
        address = ip_address(address, "address")
    if not isinstance(variables, dict):
        raise HostRequestError(400, "vars: a JSON object")
    return Call(host.strip() if host else None, address, variables)


def ip_address(value: object, what: str) -> str:
    """An IP address as text; a name isn't taken: what it resolves to could change between the check and the job."""
    try:
        return str(ipaddress.ip_address(str(value).strip()))
    except ValueError:
        raise HostRequestError(400, f"{what}: not an IP address") from None
