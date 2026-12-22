# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Webhooks (docs: design/projects.md, "Sync on push", and design/templates.md, "Launch by webhook").

Sync on push: GitHub (Enterprise), GitLab, Gitea, Forgejo and Bitbucket Data Center call POST
/api/webhooks/projects/<id> on a push; a push to the project's own branch syncs it.

Launch by webhook: POST /api/webhooks/templates/<id> launches the template. Each of its secrets has a source: generic
(any system: NetBox, Satellite, Alertmanager …; its JSON body's keys answer the survey and give extra variables) or a
git server (github, gitlab, gitea for Gitea and Forgejo, bitbucket for Bitbucket Data Center): a push to the
template's branch, or an opened or updated pull request from the same repository, launches it at that commit, and
the job's result can be reported to the commit (commit_status.py).

The request is checked before anything in it is used: GitHub signs the body with HMAC-SHA256
(X-Hub-Signature-256: sha256=<hex>), Gitea and Forgejo too (X-Gitea-Signature, X-Forgejo-Signature: <hex>),
Bitbucket in X-Hub-Signature (sha256=<hex>), GitLab sends the secret itself (X-Gitlab-Token). A generic caller
sends Authorization: Bearer <secret>, or signs the body with HMAC-SHA256 (X-Hub-Signature-256) or HMAC-SHA512
(X-Hook-Signature: <hex>, as NetBox does). Secrets are Glodrik's, several per project or template (made on its
Permissions tab), stored encrypted; the API shows each once, when it's made.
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


def _aad(owner_id: uuid.UUID, of: str) -> bytes:
    return (b"glodrik-webhook:" if of == "project" else b"glodrik-template-webhook:") + owner_id.bytes


def encrypt(key: bytes, owner_id: uuid.UUID, secret: str, of: str = "project") -> bytes:
    """A project's (of "project") or a template's (of "template") secret."""
    nonce = os.urandom(12)
    return VERSION + nonce + AESGCM(key).encrypt(nonce, secret.encode(), _aad(owner_id, of))


def decrypt(key: bytes, owner_id: uuid.UUID, blob: bytes, of: str = "project") -> str:
    """Raises crypto.DecryptError when it doesn't decrypt."""
    from .crypto import _open  # noqa: PLC0415 - same format as credentials

    return _open(key, blob, _aad(owner_id, of)).decode()


@dataclass
class Event:
    provider: str  # github, gitlab, gitea, forgejo, bitbucket (Data Center)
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
        ("x-event-key", "bitbucket"),
    ):
        if headers.get(header):
            return name
    raise WebhookError(400, "not a webhook of GitHub, GitLab, Gitea, Forgejo or Bitbucket Data Center")


def _carries(name: str, headers, body: bytes, secret: str) -> bool:
    """Whether the request carries the secret (GitLab) or its signature, compared in constant time."""
    if name == "gitlab":
        return hmac.compare_digest(headers.get("x-gitlab-token", "").encode(), secret.encode())
    if name == "generic":
        return _generic_carries(headers, body, secret)
    expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
    if name == "github":
        sent = headers.get("x-hub-signature-256", "").removeprefix("sha256=")
    elif name == "bitbucket":
        sent = headers.get("x-hub-signature", "").removeprefix("sha256=")
    else:
        sent = (
            headers.get(f"x-{name}-signature")
            or headers.get("x-gitea-signature")
            or headers.get("x-hub-signature-256", "").removeprefix("sha256=")
        )
    return hmac.compare_digest(sent.encode(), expected.encode())


def _generic_carries(headers, body: bytes, secret: str) -> bool:
    """Authorization: Bearer <secret>, or an HMAC-SHA256 (X-Hub-Signature-256: sha256=<hex>) or HMAC-SHA512
    (X-Hook-Signature: <hex>) signature of the body. Each form present is checked, in constant time."""
    ok = False
    auth = headers.get("authorization", "")
    if auth[:7].lower() == "bearer ":
        ok |= hmac.compare_digest(auth[7:].strip().encode(), secret.encode())
    if sent := headers.get("x-hub-signature-256", ""):
        expected = hmac.new(secret.encode(), body, hashlib.sha256).hexdigest()
        ok |= hmac.compare_digest(sent.removeprefix("sha256=").lower().encode(), expected.encode())
    if sent := headers.get("x-hook-signature", ""):
        expected = hmac.new(secret.encode(), body, hashlib.sha512).hexdigest()
        ok |= hmac.compare_digest(sent.lower().encode(), expected.encode())
    return ok


def verify(headers, body: bytes, secrets_: list[tuple[str, str]], of: str = "project") -> int:
    """The index of the secret the request carries, each (its source, the secret); WebhookError(403) if none. Every
    secret is checked, so the time taken doesn't tell which one matched."""
    found = -1
    for i, (name, secret) in enumerate(secrets_):
        if _carries(name, headers, body, secret) and found < 0:
            found = i
    if found < 0:
        raise WebhookError(403, f"signature or token doesn't match any of the {of}'s webhook secrets")
    return found


def _json_object(body: bytes) -> dict:
    try:
        data = json.loads(body)
    except ValueError:
        raise WebhookError(400, "the payload isn't JSON") from None
    if not isinstance(data, dict):
        raise WebhookError(400, "the payload isn't a JSON object")
    return data


def _event_header(name: str, headers) -> str:
    if name == "bitbucket":
        return headers.get("x-event-key", "")
    if name == "gitea":  # Forgejo sends both, older Gitea only its own
        return headers.get("x-forgejo-event") or headers.get("x-gitea-event", "")
    return headers.get({"github": "x-github-event", "gitlab": "x-gitlab-event"}.get(name, f"x-{name}-event"), "")


def _bitbucket_pushes(data: dict) -> list[tuple[str, str]]:
    """A Bitbucket Data Center push's (ref, commit) per branch or tag it moved; deleted ones are left out."""
    out = []
    for change in data.get("changes") or []:
        if not isinstance(change, dict) or change.get("type") == "DELETE":
            continue
        ref = change.get("refId") or (change.get("ref") or {}).get("id")
        if isinstance(ref, str) and ref.startswith(("refs/heads/", "refs/tags/")):
            out.append((ref, str(change.get("toHash") or "")))
    return out


def parse(name: str, headers, body: bytes) -> Event:
    """The event, after verify()."""
    header = _event_header(name, headers)
    if header in ("ping", "diagnostics:ping"):
        return Event(name, "ping")
    if name == "bitbucket":  # names no default branch: a project without a branch isn't synced by its pushes
        if header != "repo:refs_changed":
            return Event(name, "other")
        pushes = _bitbucket_pushes(_json_object(body))
        if not pushes:
            return Event(name, "push", ref=None, deleted=True)
        return Event(name, "push", ref=pushes[0][0])
    if header not in ("push", "Push Hook"):
        return Event(name, "other")
    data = _json_object(body)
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


# --- launch by webhook --------------------------------------------------------------------------

SOURCES = ("generic", "github", "gitlab", "gitea", "bitbucket")
GIT_SOURCES = SOURCES[1:]
MAX_TEMPLATE_BODY = 1024 * 1024  # it becomes a job variable


@dataclass
class Status:
    """Where a git server takes the commit's status (commit_status.py): its API's URL for the commit."""

    provider: str
    url: str
    commit: str


@dataclass
class Launch:
    """What a template's webhook asks for. kind: launch, ping or ignored (reason says why); event: push,
    pull_request or generic; ref: a push's ref (refs/heads/x) to compare with the template's branch; branch:
    a pull request's source branch, which the job runs."""

    kind: str
    reason: str = ""
    event: str = "generic"
    ref: str | None = None
    default_branch: str | None = None
    branch: str | None = None
    commit: str | None = None
    payload: object = None
    status: Status | None = None


def _get(data: object, *path: str) -> object:
    for key in path:
        if not isinstance(data, dict):
            return None
        data = data.get(key)
    return data


def _text(data: object, *path: str) -> str:
    value = _get(data, *path)
    return str(value) if isinstance(value, str | int) and not isinstance(value, bool) else ""


def _base(web_url: str, path: str) -> str:
    """A git server's base URL from a repository's web URL and its path (https://git.example.com/ from
    https://git.example.com/team/repo and team/repo)."""
    return web_url[: -len(path)] if path and web_url.endswith(path) else ""


def _bitbucket_repo(data: dict) -> tuple[str, dict]:
    """A Bitbucket Data Center event's server base URL (with its context path) and repository: the pull request's
    source or the pushed one."""
    repo = _get(data, "pullRequest", "fromRef", "repository") or _get(data, "repository")
    links = [_get(repo, "links", "self"), _get(data, "pullRequest", "links", "self")]
    for found in links:
        href = _text(found[0] if isinstance(found, list) and found else None, "href")
        if "/projects/" in href:
            return href[: href.index("/projects/") + 1], repo if isinstance(repo, dict) else {}
    return "", repo if isinstance(repo, dict) else {}


def _status(kind: str, data: dict, commit: str) -> Status | None:
    if not commit:
        return None
    if kind == "github":
        url = _text(data, "repository", "statuses_url")
        return Status(kind, url.replace("{sha}", commit), commit) if "{sha}" in url else None
    if kind == "gitlab":
        base = _base(_text(data, "project", "web_url"), _text(data, "project", "path_with_namespace"))
        pid = _text(data, "project", "id")
        return Status(kind, f"{base}api/v4/projects/{pid}/statuses/{commit}", commit) if base and pid else None
    if kind == "gitea":
        full = _text(data, "repository", "full_name")
        base = _base(_text(data, "repository", "html_url"), full)
        return Status(kind, f"{base}api/v1/repos/{full}/statuses/{commit}", commit) if base and full else None
    base, repo = _bitbucket_repo(data)
    key, slug = _text(repo, "project", "key"), _text(repo, "slug")
    if not (base and key and slug):
        return None
    return Status(kind, f"{base}rest/api/latest/projects/{key}/repos/{slug}/commits/{commit}/builds", commit)


def _push(kind: str, data: dict) -> Launch:
    if kind == "bitbucket":
        pushes = _bitbucket_pushes(data)
        main = None  # not in its events
        if not pushes:
            return Launch("ignored", "a deleted branch or tag", "push")
        ref, commit = pushes[0]
    else:
        ref = _text(data, "ref")
        commit = _text(data, "checkout_sha" if kind == "gitlab" else "after") or _text(data, "after")
        main = _text(data, "project" if kind == "gitlab" else "repository", "default_branch") or None
        if bool(_get(data, "deleted")) or not commit or commit == ZERO:
            return Launch("ignored", "a deleted branch or tag", "push")
    return Launch(
        "launch",
        event="push",
        ref=ref,
        default_branch=main,
        commit=commit,
        payload=data,
        status=_status(kind, data, commit),
    )


def _pull_request(kind: str, data: dict) -> Launch:
    """An opened, reopened or updated pull request (merge request), from a branch of the same repository: a
    fork's would run its code with the template's credentials."""
    wanted: tuple[str, ...]
    if kind == "github":
        action, pr = _text(data, "action"), _get(data, "pull_request")
        wanted = ("opened", "synchronize", "reopened")
        same = _text(pr, "head", "repo", "full_name") == _text(pr, "base", "repo", "full_name") != ""
        branch, commit = _text(pr, "head", "ref"), _text(pr, "head", "sha")
    elif kind == "gitlab":
        attrs = _get(data, "object_attributes")
        action = _text(attrs, "action")
        # An update without oldrev changed the title or description, not the commits.
        wanted = ("open", "reopen", "update") if action != "update" or _text(attrs, "oldrev") else ()
        same = _text(attrs, "source_project_id") == _text(attrs, "target_project_id") != ""
        branch, commit = _text(attrs, "source_branch"), _text(attrs, "last_commit", "id")
    elif kind == "gitea":
        action, pr = _text(data, "action"), _get(data, "pull_request")
        wanted = ("opened", "synchronized", "reopened")
        same = _text(pr, "head", "repo_id") == _text(pr, "base", "repo_id") != ""
        branch, commit = _text(pr, "head", "ref"), _text(pr, "head", "sha")
    else:
        action, pr = _text(data, "eventKey"), _get(data, "pullRequest")
        wanted = ("pr:opened", "pr:from_ref_updated")
        same = _text(pr, "fromRef", "repository", "id") == _text(pr, "toRef", "repository", "id") != ""
        branch, commit = _text(pr, "fromRef", "displayId"), _text(pr, "fromRef", "latestCommit")
    if action not in wanted:
        return Launch(
            "ignored", f"pull request {action or 'event'}: only opened, reopened or new commits", "pull_request"
        )
    if not same:
        return Launch("ignored", "a pull request from a fork: its code doesn't run here", "pull_request")
    if not branch or not commit:
        return Launch("ignored", "a pull request without its branch or commit", "pull_request")
    return Launch(
        "launch", event="pull_request", branch=branch, commit=commit, payload=data, status=_status(kind, data, commit)
    )


PR_EVENTS = {
    "github": ("pull_request",),
    "gitlab": ("Merge Request Hook",),
    "gitea": ("pull_request",),
    "bitbucket": ("pr:opened", "pr:from_ref_updated"),
}
PUSH_EVENTS = {"github": ("push",), "gitlab": ("Push Hook",), "gitea": ("push",), "bitbucket": ("repo:refs_changed",)}


def template_event(kind: str, headers, body: bytes) -> Launch:
    """What the request asks of the template, after verify(). A generic caller's body is its payload: JSON, else
    the text."""
    if kind == "generic":
        try:
            payload: object = json.loads(body) if body.strip() else {}
        except ValueError:
            payload = body.decode(errors="replace")
        return Launch("launch", payload=payload)
    header = _event_header(kind, headers)
    if header in ("ping", "diagnostics:ping"):
        return Launch("ping")
    if header in PUSH_EVENTS[kind]:
        return _push(kind, _json_object(body))
    if header in PR_EVENTS[kind]:
        return _pull_request(kind, _json_object(body))
    return Launch("ignored", f"{header or 'the event'}: only pushes and pull requests launch it")


def push_matches(launch: Launch, branch: str | None) -> bool:
    """A push to the branch (or tag); without one, to the repository's default branch."""
    wanted = branch or launch.default_branch
    return bool(wanted and launch.ref) and launch.ref in (f"refs/heads/{wanted}", f"refs/tags/{wanted}")


def unsafe(value: object) -> object:
    """value with each string marked as no template ({"__ansible_unsafe": …}), for Ansible: a payload's
    "{{ … }}" must never run."""
    if isinstance(value, str):
        return {"__ansible_unsafe": value}
    if isinstance(value, list):
        return [unsafe(v) for v in value]
    if isinstance(value, dict):
        return {k: unsafe(v) for k, v in value.items()}
    return value
