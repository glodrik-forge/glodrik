# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway certificates.

Each job gets its own SSH key pair for the gateways. A CA that the gateways
trust signs it, with the job's allowed destinations in the key ID:

    glodrik-job=<job id>;open=<addr>:<port>,...

In `serve` mode the API signs (serve.ApiIssuer); the CA never leaves it.
DevCAIssuer signs with a local CA key (GLODRIK_DEV_CA), for `run` and the
acceptance tests against the lab.
"""

from __future__ import annotations

import os
import subprocess
from pathlib import Path
from typing import Protocol

PRINCIPAL = "glodrik"


class CertificateIssuer(Protocol):
    def sign(self, public_key: Path, job_id: str, destinations: list[str], runtime_host: str | None = None) -> Path:
        """Sign public_key and return the path of the certificate. runtime_host: for a host the playbook added
        at run time (one destination, any address)."""


def key_id(job_id: str, destinations: list[str]) -> str:
    return f"glodrik-job={job_id};open={','.join(destinations)}"


def new_key_pair(private_key: Path) -> Path:
    subprocess.run(
        ["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-C", private_key.name, "-f", str(private_key)],
        check=True,
        capture_output=True,
    )
    return private_key.with_name(private_key.name + ".pub")


class DevCAIssuer:
    def __init__(self, ca_key: Path, validity: str = "-5m:+4h") -> None:
        self.ca_key = ca_key
        self.validity = validity

    def sign(self, public_key: Path, job_id: str, destinations: list[str], runtime_host: str | None = None) -> Path:
        subprocess.run(
            [
                "ssh-keygen",
                "-q",
                "-s",
                str(self.ca_key),
                "-I",
                key_id(job_id, destinations),
                "-n",
                PRINCIPAL,
                "-V",
                self.validity,
                str(public_key),
            ],
            check=True,
            capture_output=True,
        )
        return public_key.with_name(public_key.name.removesuffix(".pub") + "-cert.pub")


def issuer_from_env() -> CertificateIssuer:
    ca = os.environ.get("GLODRIK_DEV_CA")
    if not ca:
        raise RuntimeError("no certificate issuer: set GLODRIK_DEV_CA to a CA private key")
    return DevCAIssuer(Path(ca))
