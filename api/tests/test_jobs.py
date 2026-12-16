# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Queue, worker endpoints, event storage and live events."""

from __future__ import annotations

import json
import time
import uuid
from pathlib import Path

import pytest

from test_resources import api, setup  # noqa: F401 - fixtures


def wait_for(cond, timeout=10):
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if v := cond():
            return v
        time.sleep(0.1)
    raise AssertionError("timed out")


@pytest.fixture
def job(api, setup):
    return api.post(f"/templates/{setup['template']['id']}/launch", {})


def send_events(valkey_client, settings, job_id, events):
    for ev in events:
        valkey_client.xadd(f"{settings.valkey_prefix}:events", {"job_id": job_id, "event": json.dumps(ev)})


def event(counter, name="runner_on_ok", host="target9", stdout="ok: [target9]"):
    return {
        "counter": counter,
        "event": name,
        "stdout": stdout,
        "event_data": {"host": host, "task": "User on target", "res": {"stdout": "deploy"}},
    }


def test_launch_dispatches(job, valkey_client, settings):
    assert job["assigned_worker"] == "w" and job["pending_reason"] is None
    entries = valkey_client.xrange(f"{settings.valkey_prefix}:worker:w")
    # With the job's kind: the worker runs Library jobs beside the others.
    assert (job["id"], "playbook") in {(f[b"job_id"].decode(), f[b"kind"].decode()) for _, f in entries}


def test_start_and_finish(job, client, worker, api):
    start = client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    assert start.status_code == 200 and start.json()["status"] == "running"
    # A second worker can't take it.
    assert (
        client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w2"}, headers=worker).status_code == 409
    )
    fin = client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "successful", "rc": 0, "ee_digest": "sha256:x", "scope": ["target9"], "event_count": 0},
    )
    assert fin.status_code == 200
    out = api.get(f"/jobs/{job['id']}")
    assert (out["status"], out["rc"], out["worker"], out["scope"]) == ("successful", 0, "w", ["target9"])
    assert out["started_at"] and out["finished_at"]
    assert (
        client.post(f"/api/internal/jobs/{job['id']}/finish", headers=worker, json={"status": "failed"}).status_code
        == 409
    )


def test_worker_endpoints_need_worker_token(job, client, admin):
    assert client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=admin).status_code == 403


def test_events_stored_once(job, api, valkey_client, settings):
    send_events(valkey_client, settings, job["id"], [event(1), event(2), event(1)])  # 1 twice
    send_events(valkey_client, settings, str(uuid.uuid4()), [event(1)])  # unknown job: dropped
    stored = wait_for(lambda: (e := api.get(f"/jobs/{job['id']}/events")) and len(e) == 2 and e)
    assert [e["counter"] for e in stored] == [1, 2]
    assert stored[0]["host"] == "target9" and stored[0]["task"] == "User on target"
    assert api.get(f"/jobs/{job['id']}/events?after=1")[0]["counter"] == 2


def test_events_with_nul_characters_stored(job, api, valkey_client, settings):
    """PostgreSQL can't store NUL: a playbook printing a binary file must not lose its batch of events."""
    send_events(valkey_client, settings, job["id"], [event(1, stdout="before\x00after"), event(2, stdout="bin\udccb")])
    stored = wait_for(lambda: (e := api.get(f"/jobs/{job['id']}/events")) and len(e) == 2 and e)
    assert stored[0]["stdout"] == "before\ufffdafter"
    assert stored[1]["stdout"] == "bin?"  # a lone surrogate from binary output


def test_live_stream(job, client, admin, worker, valkey_client, settings):
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    send_events(valkey_client, settings, job["id"], [event(1), event(2, stdout="done")])
    client.post(
        f"/api/internal/jobs/{job['id']}/finish",
        headers=worker,
        json={"status": "successful", "rc": 0, "event_count": 2},
    )
    with client.stream("GET", f"/api/jobs/{job['id']}/events/stream", headers=admin) as r:
        assert r.headers["content-type"].startswith("text/event-stream")
        body = "".join(r.iter_text())
    blocks = [b for b in body.split("\n\n") if b.strip()]
    kinds = [
        next(line for line in b.splitlines() if line.startswith("event:")).split(": ")[1]
        for b in blocks
        if not b.startswith(":")
    ]
    assert kinds == ["job_event", "job_event", "end"]
    assert '"status": "successful"' in blocks[-1]


def test_live_stream_resumes(job, client, admin, worker, valkey_client, settings):
    send_events(valkey_client, settings, job["id"], [event(1), event(2), event(3)])
    client.post(
        f"/api/internal/jobs/{job['id']}/finish", headers=worker, json={"status": "failed", "rc": 2, "event_count": 3}
    )
    with client.stream("GET", f"/api/jobs/{job['id']}/events/stream", headers={**admin, "Last-Event-ID": "2"}) as r:
        body = "".join(r.iter_text())
    ids = [line.split(": ")[1] for line in body.splitlines() if line.startswith("id:")]
    assert ids == ["3"]


# --- gateway certificates --------------------------------------------------------


@pytest.fixture
def running(job, client, worker):
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    return job


@pytest.fixture
def keypair(tmp_path):
    import subprocess

    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(tmp_path / "k")], check=True)
    return tmp_path / "k"


def cert_request(client, worker, job, keypair, destinations):
    return client.post(
        f"/api/internal/jobs/{job['id']}/certificate",
        headers=worker,
        json={"public_key": (keypair.parent / "k.pub").read_text(), "destinations": destinations},
    )


def test_certificate(running, client, worker, keypair, settings):
    import subprocess

    # target9 and the inner gateway "dmz" (reached through "outer") are allowed.
    r = cert_request(client, worker, running, keypair, ["10.2.0.21:22", "10.1.0.1:2222"])
    assert r.status_code == 200, r.text
    out = r.json()
    assert out["key_id"] == f"glodrik-job={running['id']};open=10.1.0.1:2222,10.2.0.21:22"
    cert = keypair.parent / "k-cert.pub"
    cert.write_text(out["certificate"])
    info = subprocess.run(["ssh-keygen", "-L", "-f", str(cert)], capture_output=True, text=True, check=True).stdout
    assert "user certificate" in info and out["key_id"] in info
    assert "Principals: \n                glodrik" in info
    assert "permit-port-forwarding" in info and "permit-pty" not in info
    ca_fp = subprocess.run(
        ["ssh-keygen", "-l", "-f", f"{settings.ca_key}.pub"], capture_output=True, text=True
    ).stdout.split()[1]
    assert ca_fp in info  # signed by the configured CA


def test_ca_key_in_openssh_or_pem_format(settings, tmp_path):
    from cryptography.hazmat.primitives import serialization

    from glodrik_api import certs

    expected = " ".join(Path(f"{settings.ca_key}.pub").read_text().split()[:2])
    assert certs.ca_public_key(settings.ca_key) == expected
    pem = tmp_path / "ca.pem"  # as Helm's genPrivateKey makes it
    pem.write_bytes(
        certs.load_ca(settings.ca_key).private_bytes(
            serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
        )
    )
    assert certs.ca_public_key(pem) == expected


def test_certificate_only_for_inventory_destinations(running, client, worker, keypair):
    r = cert_request(client, worker, running, keypair, ["10.2.0.21:22", "192.0.2.99:22"])
    assert r.status_code == 422 and "192.0.2.99:22" in r.text
    # The outer gateway is connected to directly, never a forwarding destination.
    r = cert_request(client, worker, running, keypair, ["10.0.0.1:2222"])
    assert r.status_code == 422


def test_certificate_once_and_only_while_running(job, client, worker, keypair):
    assert cert_request(client, worker, job, keypair, ["10.2.0.21:22"]).status_code == 409  # pending
    client.post(f"/api/internal/jobs/{job['id']}/start", json={"worker": "w"}, headers=worker)
    assert cert_request(client, worker, job, keypair, ["10.2.0.21:22"]).status_code == 200
    assert cert_request(client, worker, job, keypair, ["10.2.0.21:22"]).status_code == 409  # second


def test_certificate_needs_worker_token(running, client, admin, keypair):
    r = client.post(
        f"/api/internal/jobs/{running['id']}/certificate",
        headers=admin,
        json={"public_key": (keypair.parent / "k.pub").read_text(), "destinations": ["10.2.0.21:22"]},
    )
    assert r.status_code == 403


def test_certificate_rejects_bad_key(running, client, worker):
    r = client.post(
        f"/api/internal/jobs/{running['id']}/certificate",
        headers=worker,
        json={"public_key": "not a key", "destinations": ["10.2.0.21:22"]},
    )
    assert r.status_code == 422


def runtime_request(client, worker, job, keypair, destinations, host="bootstrap"):
    return client.post(
        f"/api/internal/jobs/{job['id']}/certificate",
        headers=worker,
        json={"public_key": (keypair.parent / "k.pub").read_text(), "destinations": destinations, "runtime_host": host},
    )


def test_certificates_for_hosts_added_at_run_time(running, client, worker, keypair, api):
    """A host the playbook adds behind a gateway gets a certificate for its one address, any address, besides
    the job's own certificate; recorded in the audit log."""
    assert cert_request(client, worker, running, keypair, ["10.2.0.21:22"]).status_code == 200
    r = runtime_request(client, worker, running, keypair, ["192.0.2.99:22"])
    assert r.status_code == 200, r.text
    assert r.json()["key_id"] == f"glodrik-job={running['id']};open=192.0.2.99:22"
    assert runtime_request(client, worker, running, keypair, ["192.0.2.98:22"]).status_code == 200  # another
    for bad in (["192.0.2.99:22", "192.0.2.98:22"], ["-oProxyCommand=x:22"], ["192.0.2.99:0"], []):
        assert runtime_request(client, worker, running, keypair, bad).status_code == 422, bad
    entries = api.get(f"/audit?object={running['id']}")["items"]
    assert any(
        e["changes"].get("runtime_host") == "bootstrap" for e in entries if e["action"] == "job.certificate_issued"
    )


def test_no_runtime_certificates_with_strict_scope(running, client, worker, keypair):
    from glodrik_api import models as m

    with client.app.state.sessions() as session:
        session.get(m.Job, uuid.UUID(running["id"])).strict_scope = True
        session.commit()
    r = runtime_request(client, worker, running, keypair, ["192.0.2.99:22"])
    assert r.status_code == 409 and "strict scope" in r.text
