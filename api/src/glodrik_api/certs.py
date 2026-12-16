# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Gateway certificates, signed with Glodrik's SSH user CA (GLODRIK_CA_KEY).

A job's broker logs in to gateways with its own key and a short-lived
certificate. The key ID lists the destinations the gateway may forward to:

    glodrik-job=<job id>;open=<addr>:<port>,...

The gateway turns that list into permitopen rules (see glodrik-gateway).
"""

from __future__ import annotations

import secrets
from datetime import UTC, datetime, timedelta
from pathlib import Path

from cryptography.exceptions import UnsupportedAlgorithm
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec, ed25519, rsa
from cryptography.hazmat.primitives.serialization import SSHCertificateBuilder, SSHCertificateType

PRINCIPAL = "glodrik"
SKEW = timedelta(minutes=5)


class CertError(ValueError):
    pass


def key_id(job_id: str, destinations: list[str]) -> str:
    return f"glodrik-job={job_id};open={','.join(destinations)}"


def load_ca(path: Path):
    """The CA's private key: OpenSSH's format (ssh-keygen, the installer) or PEM (PKCS#8, Helm's genPrivateKey)."""
    data = path.read_bytes()
    if data.lstrip().startswith(b"-----BEGIN OPENSSH PRIVATE KEY-----"):
        return serialization.load_ssh_private_key(data, password=None)
    return serialization.load_pem_private_key(data, password=None)


def ca_public_key(path: Path) -> str:
    """The CA's public key as gateways trust it (their user_ca.pub)."""
    public = load_ca(path).public_key()
    return public.public_bytes(serialization.Encoding.OpenSSH, serialization.PublicFormat.OpenSSH).decode()


def sign(ca, public_key: str, job_id: str, destinations: list[str], validity: timedelta) -> str:
    try:
        key = serialization.load_ssh_public_key(public_key.strip().encode())
    except (ValueError, TypeError, UnsupportedAlgorithm) as e:
        raise CertError(f"invalid public key: {e}") from None
    if not isinstance(key, (ec.EllipticCurvePublicKey, ed25519.Ed25519PublicKey, rsa.RSAPublicKey)):
        raise CertError("invalid public key: only Ed25519, ECDSA and RSA keys are supported")
    now = datetime.now(UTC)
    cert = (
        SSHCertificateBuilder()
        .public_key(key)
        .serial(secrets.randbits(64))
        .type(SSHCertificateType.USER)
        .key_id(key_id(job_id, destinations).encode())
        .valid_principals([PRINCIPAL.encode()])
        .valid_after(int((now - SKEW).timestamp()))
        .valid_before(int((now + validity).timestamp()))
        # ssh-keygen adds this by default; without it sshd refuses all forwarding.
        .add_extension(b"permit-port-forwarding", b"")
        .sign(ca)
    )
    return cert.public_bytes().decode() + "\n"
