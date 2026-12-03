# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Sync on push (docs: design/projects.md, "Sync on push"): GitHub, GitLab, Gitea and Forgejo call
POST /api/webhooks/projects/<id> on a push; a push to the project's own branch syncs it.

The request is checked before anything in it is used: GitHub signs the body with HMAC-SHA256
(X-Hub-Signature-256: sha256=<hex>), Gitea and Forgejo too (X-Gitea-Signature, X-Forgejo-Signature: <hex>),
GitLab sends the secret itself (X-Gitlab-Token). Secrets are Glodrik's, several per project (made on its
Permissions tab), stored encrypted; the API shows each once, when it's made. A push is accepted when sync on
push is on and it carries one of them.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import os
import secrets
import uuid
from dataclasses import dataclass

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAX_BODY = 5 * 1024 * 1024
VERSION = b"\x01"
ZERO = "0" * 40


class WebhookError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


def new_secret() -> str:
    return secrets.token_urlsafe(32)


def _aad(project_id: uuid.UUID) -> bytes:
    return b"glodrik-webhook:" + project_id.bytes


def encrypt(key: bytes, project_id: uuid.UUID, secret: str) -> bytes:
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, secret.encode(), _aad(project_id))


def decrypt(key: bytes, project_id: uuid.UUID, blob: bytes) -> str:
    """Raises crypto.DecryptError when it doesn't decrypt."""
    from .crypto import _open  # noqa: PLC0415 - same format as credentials

    return _open(key, blob, _aad(project_id)).decode()


@dataclass
class Event:
    provider: str  # github, gitlab, gitea, forgejo
    kind: str  # push, ping, other
    ref: str | None = None
    default_branch: str | None = None
    deleted: bool = False


def provider(headers) -> str:
    for header, name in (
        ("x-github-event", "github"),
        ("x-gitlab-event", "gitlab"),
        ("x-forgejo-event", "forgejo"),
        ("x-gitea-event", "gitea"),
    ):
        if headers.get(header):
            return name
    raise WebhookError(400, "not a webhook of GitHub, GitLab, Gitea or Forgejo")


def _carries(name: str, headers, body: bytes, secret: str) -> bool:
    """Whether the request carries the secret (GitLab) or its signature, compared in constant time."""
    if name == "gitlab":
        return hmac.compare_digest(headers.get("x-gitlab-token", "").encode(), secret.encode())
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if name == "github":
        sent = headers.get("x-hub-signature-256", "").removeprefix("sha256=")
    else:
        sent = (
            headers.get(f"x-{name}-signature")
            or headers.get("x-gitea-signature")
            or headers.get("x-hub-signature-256", "").removeprefix("sha256=")
        )
    return hmac.compare_digest(sent.encode(), expected.encode())


def verify(name: str, headers, body: bytes, secrets_: list[str]) -> int:
    """The index of the secret the request carries; WebhookError(403) if none. Every secret is checked, so
    the time taken doesn't tell which one matched."""
    found = -1
    for i, secret in enumerate(secrets_):
        if _carries(name, headers, body, secret) and found < 0:
            found = i
    if found < 0:
        raise WebhookError(403, "signature or token doesn't match any of the project's webhook secrets")
    return found


def parse(name: str, headers, body: bytes) -> Event:
    """The event, after verify()."""
    header = headers.get({"github": "x-github-event", "gitlab": "x-gitlab-event"}.get(name, f"x-{name}-event"), "")
    if header == "ping":
        return Event(name, "ping")
    if header not in ("push", "Push Hook"):
        return Event(name, "other")
    try:
        data = json.loads(body)
    except ValueError:
        raise WebhookError(400, "the payload isn't JSON") from None
    if not isinstance(data, dict):
        raise WebhookError(400, "the payload isn't a JSON object")
    repo = data.get("project" if name == "gitlab" else "repository") or {}
    after = str(data.get("after") or "")
    return Event(
        name,
        "push",
        ref=str(data.get("ref") or ""),
        default_branch=repo.get("default_branch") if isinstance(repo, dict) else None,
        deleted=bool(data.get("deleted")) or after == ZERO,
    )


def matches(event: Event, branch: str | None) -> bool:
    """A push to the project's branch (or tag); without one, to the repository's default branch."""
    if event.deleted or not event.ref:
        return False
    wanted = branch or event.default_branch
    return bool(wanted) and event.ref in (f"refs/heads/{wanted}", f"refs/tags/{wanted}")
