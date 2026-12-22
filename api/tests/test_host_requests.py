# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Host requests (docs: design/host-requests.md): a host of a template's inventory asks for a run of itself, with its
own token or a client certificate, through the proxy's host request port."""

from __future__ import annotations

import datetime as dt
import ipaddress
import json
import urllib.parse
from dataclasses import replace

import pytest
from cryptography import x509
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID

from conftest import sign_in
from test_resources import api, setup, uid  # noqa: F401 - fixtures
from test_webhook_launch import finish, spec

SECRET = "proxy-secret-for-host-requests-0123456789"
URL = "https://glodrik.example.com:8444"


@pytest.fixture
def proxied(client, monkeypatch):
    """The API as behind the proxy's host request port: its secret and the address hosts call."""
    state = client.app.state
    # In the State's own dict: monkeypatch.setattr would delete the attribute afterwards, as it finds none on the class.
    new = replace(state.settings, host_request_secret=SECRET, host_request_url=URL)
    monkeypatch.setitem(state._state, "settings", new)
    return client


def ask(client, template_id, body=None, token=None, secret=SECRET, cert=None, address=None):
    headers = {"Content-Type": "application/json"}
    if secret:
        headers["X-Glodrik-Host-Request-Secret"] = secret
    if token:
        headers["Authorization"] = f"Bearer {token}"
    if cert is not None:
        headers["X-Glodrik-Client-Cert"] = urllib.parse.quote(cert.public_bytes(serialization.Encoding.PEM).decode())
    if address:
        headers["X-Glodrik-Host-Request-Address"] = address
    raw = b"" if body is None else json.dumps(body).encode()
    return client.post(f"/api/host-requests/templates/{template_id}", content=raw, headers=headers)


def tokens(client, worker, api, t) -> dict:
    """Each host's token, as a job of the template hands it to the host."""
    job = api.post(f"/templates/{t['id']}/launch", {})
    s = spec(client, worker, job["id"])
    finish(client, worker, job["id"])
    out = {n: h["vars"]["glodrik_host_request_token"] for n, h in s["inventory"]["hosts"].items()}
    assert sorted(s["masked"]) == sorted(out.values())
    assert s["extra_vars"]["glodrik_host_request_url"] == f"{URL}/api/host-requests/templates/{t['id']}"
    return out


def test_tokens(proxied, api, worker, setup):
    client, t = proxied, setup["template"]
    api.patch(f"/templates/{t['id']}", {"prompts": ["extra_vars"], "extra_vars": {}})
    assert ask(client, t["id"], {"host": "target9"}, token="x").status_code == 404  # not on
    api.patch(f"/templates/{t['id']}", {"host_requests_enabled": True})
    info = api.get(f"/templates/{t['id']}/host-requests")
    assert info == {
        "url": f"{URL}/api/host-requests/templates/{t['id']}",
        "ready": True,
        "enabled": True,
        "auth": "token",
        "ca_id": None,
        "match": [{"field": "san_dns", "value": "{{ inventory_hostname }}"}],
        "reported_address": False,
    }
    assert ask(client, t["id"], {"host": "target9"}, token="x").status_code == 401  # no token made yet

    made = tokens(client, worker, api, t)
    assert set(made) == {"target9", "target8", "delegate"} and len(set(made.values())) == 3
    assert tokens(client, worker, api, t) == made  # kept
    hosts = {h["name"]: h for h in api.get(f"/inventories/{setup['inv']['id']}/hosts")}
    assert all(h["host_request_token"] for h in hosts.values())

    # Only through the proxy's port, with the host's own token.
    assert ask(client, t["id"], {"host": "target9"}, token=made["target9"], secret=None).status_code == 404
    assert ask(client, t["id"], {"host": "target9"}, token=made["target9"], secret="wrong" * 8).status_code == 404
    assert ask(client, t["id"], {"host": "target9"}, token=made["target8"]).status_code == 401
    assert ask(client, t["id"], {"host": "nobody"}, token=made["target9"]).status_code == 401
    assert ask(client, t["id"], {}, token=made["target9"]).status_code == 400
    assert ask(client, t["id"], {"host": "target9", "extra": 1}, token=made["target9"]).status_code == 400

    r = ask(client, t["id"], {"host": "target9", "vars": {"os": "{{ 7 * 7 }}"}}, token=made["target9"])
    assert r.status_code == 202, r.text
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert (job["trigger"], job["limit"], job["launched_by"]) == ("host_request", "target9", "host request (target9)")
    assert job["host_request"] == {"host": "target9", "address": None, "auth": "token", "vars": ["os"]}
    s = spec(client, worker, job["id"])
    assert s["extra_vars"]["os"] == {"__ansible_unsafe": "{{ 7 * 7 }}"}
    assert s["inventory"]["hosts"]["target9"]["address"] == "10.2.0.21"  # the inventory's: reported address is off
    # One job per host at a time.
    busy = ask(client, t["id"], {"host": "target9"}, token=made["target9"])
    assert busy.status_code == 409 and f"job {job['number']}" in busy.json()["detail"]
    finish(client, worker, job["id"])

    # A new token, shown once (for an image or IaC): the old one stops working, and jobs hand the new one.
    path = f"/inventories/{setup['inv']['id']}/hosts/{hosts['target9']['id']}/host-request-token"
    shown = api.post(path, {}, expect=201)["token"]
    assert ask(client, t["id"], {"host": "target9"}, token=made["target9"]).status_code == 401
    assert tokens(client, worker, api, t)["target9"] == shown
    r = ask(client, t["id"], {"host": "target9"}, token=shown)
    assert r.status_code == 202, r.text
    finish(client, worker, r.json()["job_id"])
    # The audit log says the token changed, never what it is.
    entry = next(e for e in api.get("/audit?limit=500")["items"] if "request_token" in (e.get("changes") or {}))
    assert entry["changes"]["request_token"] in ("set", "changed") and shown not in json.dumps(entry)

    # A copy of the inventory has hosts of its own, without tokens.
    copy = api.post(f"/inventories/{setup['inv']['id']}/copy", {"name": f"copy-{uid()}"}, expect=201)
    assert not any(h["host_request_token"] for h in api.get(f"/inventories/{copy['id']}/hosts"))

    # A disabled host asks in vain.
    api.patch(f"/inventories/{setup['inv']['id']}/hosts/{hosts['target8']['id']}", {"enabled": False})
    r = ask(client, t["id"], {"host": "target8"}, token=made["target8"])
    assert r.status_code == 409 and "disabled" in r.json()["detail"]


def test_reported_address(proxied, api, worker, setup):
    client, t = proxied, setup["template"]
    api.patch(f"/templates/{t['id']}", {"host_requests_enabled": True})
    api.patch(f"/templates/{t['id']}/host-requests", {"reported_address": True})
    token = tokens(client, worker, api, t)["target9"]

    r = ask(client, t["id"], {"host": "target9", "address": "192.0.2.7"}, token=token, address="198.51.100.1")
    assert r.status_code == 202, r.text
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert job["host_request"]["address"] == "192.0.2.7"
    s = spec(client, worker, job["id"])
    assert s["inventory"]["hosts"]["target9"]["address"] == "192.0.2.7"
    assert s["inventory"]["hosts"]["target8"]["address"] == "10.2.0.22"
    finish(client, worker, job["id"])
    # For that job only: the inventory keeps its address, and a relaunch connects where the host was.
    hosts = {h["name"]: h for h in api.get(f"/inventories/{setup['inv']['id']}/hosts")}
    assert hosts["target9"]["address"] == "10.2.0.21"
    again = api.post(f"/jobs/{job['id']}/relaunch", {}, expect=201)
    assert spec(client, worker, again["id"])["inventory"]["hosts"]["target9"]["address"] == "192.0.2.7"
    finish(client, worker, again["id"])

    # Without one in the body, the address the request came from (as the proxy saw it).
    r = ask(client, t["id"], {"host": "target9"}, token=token, address="198.51.100.1")
    assert r.status_code == 202, r.text
    assert api.get(f"/jobs/{r.json()['job_id']}")["host_request"]["address"] == "198.51.100.1"
    finish(client, worker, r.json()["job_id"])
    # IP addresses only: what a name resolves to could change before the job connects.
    assert ask(client, t["id"], {"host": "target9", "address": "evil.example.com"}, token=token).status_code == 400


# --- client certificates ---------------------------------------------------------------------------------------

NOW = dt.datetime.now(dt.UTC)


def authority(name="Test CA"):
    key = ec.generate_private_key(ec.SECP256R1())
    subject = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, name)])
    cert = (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(NOW - dt.timedelta(days=1))
        .not_valid_after(NOW + dt.timedelta(days=30))
        .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
        .add_extension(
            x509.KeyUsage(
                digital_signature=True,
                key_cert_sign=True,
                crl_sign=True,
                content_commitment=False,
                key_encipherment=False,
                data_encipherment=False,
                key_agreement=False,
                encipher_only=False,
                decipher_only=False,
            ),
            critical=True,
        )
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return key, cert


def client_cert(ca, dns: str | None = None, days=5, cn: str | None = None, ip: str | None = None):
    """A client certificate the CA signed: dns and ip in its subject alternative names (none without either), cn as
    its common name (default dns)."""
    ca_key, ca_cert = ca
    key = ec.generate_private_key(ec.SECP256R1())
    start = NOW - dt.timedelta(days=1) if days > 0 else NOW - dt.timedelta(days=10)
    builder = (
        x509.CertificateBuilder()
        .subject_name(x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, cn or dns or "client")]))
        .issuer_name(ca_cert.subject)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(start)
        .not_valid_after(NOW + dt.timedelta(days=days))
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(ca_key.public_key()), critical=False)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.CLIENT_AUTH]), critical=False)
    )
    names = ([x509.DNSName(dns)] if dns else []) + ([x509.IPAddress(ipaddress.ip_address(ip))] if ip else [])
    if names:
        builder = builder.add_extension(x509.SubjectAlternativeName(names), critical=False)
    return builder.sign(ca_key, hashes.SHA256())


def test_certificates(proxied, api, worker, setup):
    client, t = proxied, setup["template"]
    ca = authority()
    pem = ca[1].public_bytes(serialization.Encoding.PEM).decode()
    cred = api.post("/credentials", {"name": f"ca-{uid()}", "kind": "ca", "certificates": pem})
    api.patch(f"/templates/{t['id']}", {"host_requests_enabled": True})
    settings = f"/templates/{t['id']}/host-requests"
    r = api.patch(settings, {"auth": "certificate"}, expect=422)
    assert "CA credential" in r["detail"]
    api.patch(settings, {"auth": "certificate", "ca_id": setup["deploy"]["id"]}, expect=422)
    api.patch(settings, {"auth": "certificate", "ca_id": cred["id"]})

    # Certificates hand out no tokens.
    job = api.post(f"/templates/{t['id']}/launch", {})
    s = spec(client, worker, job["id"])
    assert "glodrik_host_request_token" not in s["inventory"]["hosts"]["target8"]["vars"] and s["masked"] == []
    finish(client, worker, job["id"])

    # By default, the inventory name as a DNS name of the subject alternative names, in any case.
    assert ask(client, t["id"], {"host": "target8"}).status_code == 401
    assert ask(client, t["id"], {}, cert=client_cert(ca, "target8")).status_code == 400  # host is needed
    r = ask(client, t["id"], {"host": "target8"}, cert=client_cert(ca, "TARGET8"))
    assert r.status_code == 202, r.text
    job = api.get(f"/jobs/{r.json()['job_id']}")
    assert (job["limit"], job["host_request"]["auth"]) == ("target8", "certificate")
    finish(client, worker, job["id"])

    other = ask(client, t["id"], {"host": "target9"}, cert=client_cert(ca, "target8"))
    assert other.status_code == 403 and "isn't accepted for target9" in other.json()["detail"]
    assert ask(client, t["id"], {"host": "stranger"}, cert=client_cert(ca, "stranger")).status_code == 403
    assert ask(client, t["id"], {"host": "target8"}, cert=client_cert(ca, cn="target8")).status_code == 403  # CN
    expired = client_cert(ca, "target8", days=-1)
    assert ask(client, t["id"], {"host": "target8"}, cert=expired).status_code == 403
    alien = client_cert(authority("Other CA"), "target8")
    assert ask(client, t["id"], {"host": "target8"}, cert=alien).status_code == 403


def test_certificate_rules(proxied, api, worker, setup):
    """Which field of the certificate names the host and what it must say, from the host's variables; any rule."""
    client, t = proxied, setup["template"]
    ca = authority()
    pem = ca[1].public_bytes(serialization.Encoding.PEM).decode()
    cred = api.post("/credentials", {"name": f"ca-{uid()}", "kind": "ca", "certificates": pem})
    api.patch(f"/templates/{t['id']}", {"host_requests_enabled": True})
    settings = f"/templates/{t['id']}/host-requests"
    rules = [
        {"field": "subject_cn", "value": "{{ inventory_hostname }}.corp.example.com"},
        {"field": "san_dns", "value": "{{ glodrik_fqdn }}"},
        {"field": "san_ip", "value": "{{ fixed_ip }}"},
    ]
    out = api.patch(settings, {"auth": "certificate", "ca_id": cred["id"], "match": rules})
    assert out["match"] == rules
    hosts = {h["name"]: h for h in api.get(f"/inventories/{setup['inv']['id']}/hosts")}
    api.patch(
        f"/inventories/{setup['inv']['id']}/hosts/{hosts['target9']['id']}",
        {"vars": {"glodrik_fqdn": "t9.corp.example.com"}},
    )
    api.patch(f"/inventories/{setup['inv']['id']}/hosts/{hosts['target8']['id']}", {"vars": {"fixed_ip": "10.9.0.8"}})

    def accepted(host, cert) -> bool:
        r = ask(client, t["id"], {"host": host}, cert=cert)
        if r.status_code == 202:
            finish(client, worker, r.json()["job_id"])
        return r.status_code == 202

    assert accepted("target9", client_cert(ca, cn="TARGET9.corp.example.com"))  # no subject alternative names
    assert accepted("target9", client_cert(ca, "t9.corp.example.com", cn="laptop"))
    assert accepted("target8", client_cert(ca, ip="10.9.0.8"))
    assert not accepted("target8", client_cert(ca, "t9.corp.example.com"))  # target8 has no glodrik_fqdn
    assert not accepted("target9", client_cert(ca, ip="10.9.0.8"))
    assert not accepted("target9", client_cert(ca, cn="target9"))

    # Variables only: no filters or expressions; at least one rule.
    bad = [{"field": "san_dns", "value": "{{ inventory_hostname | upper }}"}]
    api.patch(settings, {"match": bad}, expect=422)
    api.patch(settings, {"match": []}, expect=422)
    api.patch(settings, {"match": [{"field": "email", "value": "x"}]}, expect=422)

    # A copy of the template has its settings.
    copy = api.post(f"/templates/{t['id']}/copy", {"name": f"copy-{uid()}"}, expect=201)
    assert api.get(f"/templates/{copy['id']}/host-requests")["match"] == rules


def test_settings_need_admin(proxied, api, setup, client):
    """Who may change them: admin on the template, as for webhook secrets; edit is enough to turn host requests on.
    A host's token: edit on its inventory."""
    t, inv = setup["template"], setup["inv"]
    name = f"u-{uid()}"
    user = api.post("/users", {"username": name, "password": "a-long-password"})
    api.post("/grants", {"scope_type": "template", "scope_id": t["id"], "role": "editor", "user_id": user["id"]})
    api.post("/grants", {"scope_type": "inventory", "scope_id": inv["id"], "role": "viewer", "user_id": user["id"]})
    h = sign_in(client, name, "a-long-password")
    r = client.patch(f"/api/templates/{t['id']}", json={"host_requests_enabled": True}, headers=h)
    assert r.status_code == 200, r.text
    r = client.patch(f"/api/templates/{t['id']}/host-requests", json={"reported_address": True}, headers=h)
    assert r.status_code == 403, r.text
    host = api.get(f"/inventories/{inv['id']}/hosts")[0]
    r = client.post(f"/api/inventories/{inv['id']}/hosts/{host['id']}/host-request-token", headers=h)
    assert r.status_code == 403, r.text
