"""Credential encryption: AES-256-GCM with GLODRIK_SECRET_KEY.

Stored format: version byte (1) | 12-byte random nonce | ciphertext+tag.
The credential's id is the associated data, so a ciphertext copied to another
row doesn't decrypt.
"""

from __future__ import annotations

import json
import os
import uuid

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = b"\x01"
SECRET_FIELDS = ("ssh_private_key", "password", "become_password", "ssh_key_passphrase")
# What the blob holds: the secret fields, and an environment credential's values ({name: value}).
STORED = (*SECRET_FIELDS, "environment")


def _aad(credential_id: uuid.UUID) -> bytes:
    return b"glodrik-credential:" + credential_id.bytes


def encrypt(key: bytes, credential_id: uuid.UUID, secrets: dict[str, str]) -> bytes:
    data = json.dumps({k: v for k, v in secrets.items() if k in STORED and v}).encode()
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, data, _aad(credential_id))


def decrypt(key: bytes, credential_id: uuid.UUID, blob: bytes) -> dict[str, str]:
    if blob[:1] != VERSION:
        raise ValueError("unknown credential encryption version")
    nonce, ct = blob[1:13], blob[13:]
    return json.loads(AESGCM(key).decrypt(nonce, ct, _aad(credential_id)))


def _vars_aad(owner: str, id: uuid.UUID) -> bytes:
    return f"glodrik-{owner}-vars:".encode() + id.bytes


def encrypt_vars(key: bytes, id: uuid.UUID, values: dict[str, str], owner: str = "job") -> bytes:
    """Secret survey answers of a job (or a schedule, owner "schedule"); its id is the associated data."""
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, json.dumps(values).encode(), _vars_aad(owner, id))


def decrypt_vars(key: bytes, id: uuid.UUID, blob: bytes, owner: str = "job") -> dict[str, str]:
    if blob[:1] != VERSION:
        raise ValueError("unknown encryption version")
    return json.loads(AESGCM(key).decrypt(blob[1:13], blob[13:], _vars_aad(owner, id)))
