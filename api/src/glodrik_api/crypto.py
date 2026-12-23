# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Credential encryption: AES-256-GCM with GLODRIK_SECRET_KEY.

Stored format: version byte (1) | 12-byte random nonce | ciphertext+tag.
The credential's id is the associated data, so a ciphertext copied to another
row doesn't decrypt.
"""

from __future__ import annotations

import json
import os
import uuid
from typing import Any

from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

VERSION = b"\x01"
SECRET_FIELDS = ("ssh_private_key", "password", "become_password", "ssh_key_passphrase", "client_certificate")
# What the blob holds: the secret fields, and an environment credential's values ({name: value}).
STORED = (*SECRET_FIELDS, "environment")


class DecryptError(ValueError):
    """A stored secret that doesn't decrypt: it was saved with another GLODRIK_SECRET_KEY (or, before the
    rename to Glodrik, with Sindri's associated data), or the stored bytes were changed."""


UNREADABLE = "don't decrypt with this GLODRIK_SECRET_KEY (saved with another key, or changed)"


def _open(key: bytes, blob: bytes | None, aad: bytes) -> bytes:
    if not blob or blob[:1] != VERSION:
        raise DecryptError("are in an unknown format")
    try:
        return AESGCM(key).decrypt(blob[1:13], blob[13:], aad)
    except InvalidTag:
        raise DecryptError(UNREADABLE) from None


def _aad(credential_id: uuid.UUID) -> bytes:
    return b"glodrik-credential:" + credential_id.bytes


def encrypt(key: bytes, credential_id: uuid.UUID, secrets: dict[str, str]) -> bytes:
    data = json.dumps({k: v for k, v in secrets.items() if k in STORED and v}).encode()
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, data, _aad(credential_id))


def decrypt(key: bytes, credential_id: uuid.UUID, blob: bytes) -> dict[str, str]:
    """Raises DecryptError when it doesn't decrypt."""
    return json.loads(_open(key, blob, _aad(credential_id)))


def encrypt_value(key: bytes, owner: str, id: uuid.UUID, value: str) -> bytes:
    """One secret string of an object (a Teams notifier's webhook URL: owner "notifier")."""
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, value.encode(), f"glodrik-{owner}:".encode() + id.bytes)


def decrypt_value(key: bytes, owner: str, id: uuid.UUID, blob: bytes) -> str:
    """Raises DecryptError when it doesn't decrypt."""
    return _open(key, blob, f"glodrik-{owner}:".encode() + id.bytes).decode()


def _vars_aad(owner: str, id: uuid.UUID) -> bytes:
    return f"glodrik-{owner}-vars:".encode() + id.bytes


def encrypt_vars(key: bytes, id: uuid.UUID, values: dict[str, Any], owner: str = "job") -> bytes:
    """Secret survey answers of a job (or a schedule, owner "schedule"), or a job's secrets asked at launch (owner
    "asked"); its id is the associated data."""
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, json.dumps(values).encode(), _vars_aad(owner, id))


def decrypt_vars(key: bytes, id: uuid.UUID, blob: bytes, owner: str = "job") -> dict[str, Any]:
    """Raises DecryptError when it doesn't decrypt."""
    return json.loads(_open(key, blob, _vars_aad(owner, id)))
