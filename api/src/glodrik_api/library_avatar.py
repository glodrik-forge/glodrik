# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A Library namespace's icon (docs: design/library.md#namespace-icons): uploaded by an editor, or copied by a
remote source's sync from the server's namespace of the same name (Galaxy's avatar_url). An upload wins: a sync
only replaces an icon a sync brought. Kept in the namespace's row, at most MAX_BYTES; only images a browser shows
as such (PNG, JPEG, GIF, WebP, SVG), told by their content, not by what the client claims. SVGs are served with a
sandboxing Content-Security-Policy, so one opened on its own runs no script."""

from __future__ import annotations

import hashlib
import re

from fastapi import Request, Response

from . import models as m

MAX_BYTES = 512 * 1024
SVG_RE = re.compile(rb"^\s*(<\?xml[^>]*>\s*)?(<!--.*?-->\s*)*(<!DOCTYPE svg[^>]*>\s*)?<svg[\s>]", re.S | re.I)


def sniff(data: bytes) -> str | None:
    """The image's media type by its first bytes, or None."""
    if data.startswith(b"\x89PNG\r\n\x1a\n"):
        return "image/png"
    if data.startswith(b"\xff\xd8\xff"):
        return "image/jpeg"
    if data[:6] in (b"GIF87a", b"GIF89a"):
        return "image/gif"
    if data[:4] == b"RIFF" and data[8:12] == b"WEBP":
        return "image/webp"
    if SVG_RE.match(data[:4096].removeprefix(b"\xef\xbb\xbf")):
        return "image/svg+xml"
    return None


def set_avatar(ns: m.LibraryNamespace, data: bytes | None, source: str | None) -> None:
    """data None removes it."""
    if data is None:
        ns.avatar = ns.avatar_type = ns.avatar_sha256 = ns.avatar_source = None
        return
    ns.avatar, ns.avatar_type = data, sniff(data)
    ns.avatar_sha256, ns.avatar_source = hashlib.sha256(data).hexdigest(), source


def avatar_response(request: Request, ns: m.LibraryNamespace) -> Response:
    """The icon, cached by its SHA-256 (the URLs name it: ?v=)."""
    etag = f'"{ns.avatar_sha256}"'
    headers = {
        "ETag": etag,
        "Cache-Control": "private, max-age=86400",
        "X-Content-Type-Options": "nosniff",
        "Content-Security-Policy": "default-src 'none'; style-src 'unsafe-inline'; sandbox",
    }
    if request.headers.get("if-none-match") == etag:
        return Response(status_code=304, headers=headers)
    return Response(ns.avatar or b"", media_type=ns.avatar_type or "application/octet-stream", headers=headers)
