# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The API client: a personal API token as the bearer, JSON in and out, the event stream (server-sent events)."""

from __future__ import annotations

import json
import os
import ssl
import urllib.error
import urllib.parse
import urllib.request
from collections.abc import Iterator

from . import __version__


class ApiError(Exception):
    def __init__(self, status: int, detail: str) -> None:
        super().__init__(detail)
        self.status, self.detail = status, detail


class Client:
    def __init__(self, url: str, token: str, ca_file: str | None = None, timeout: float = 60) -> None:
        self.url, self.token, self.timeout = url.rstrip("/"), token, timeout
        self.ssl = ssl.create_default_context(cafile=ca_file or os.environ.get("GLODRIK_CA_FILE") or None)

    def _request(
        self,
        method: str,
        path: str,
        data: bytes | None = None,
        content_type: str | None = None,
        timeout: float | None = None,
        accept: str = "application/json",
    ):
        headers = {
            "Authorization": f"Bearer {self.token}",
            "Accept": accept,
            "User-Agent": f"glodrik-cli/{__version__}",
        }
        if content_type:
            headers["Content-Type"] = content_type
        req = urllib.request.Request(f"{self.url}/api{path}", data=data, method=method, headers=headers)  # noqa: S310
        try:
            return urllib.request.urlopen(  # noqa: S310
                req, timeout=timeout or self.timeout, context=self.ssl if self.url.startswith("https") else None
            )
        except urllib.error.HTTPError as e:
            raw = e.read().decode(errors="replace")
            try:
                detail = json.loads(raw).get("detail", raw)
                if isinstance(detail, list):  # FastAPI's validation errors
                    detail = "; ".join(
                        f"{'.'.join(str(x) for x in d.get('loc', [])[1:])}: {d.get('msg')}" for d in detail
                    )
            except (ValueError, AttributeError):
                detail = raw[:500]
            raise ApiError(e.code, str(detail)) from None
        except OSError as e:
            raise ApiError(0, f"Glodrik can't be reached at {self.url}: {e}") from None

    def call(self, method: str, path: str, body=None, timeout: float | None = None):
        data = json.dumps(body).encode() if body is not None else None
        with self._request(method, path, data, "application/json" if data is not None else None, timeout) as r:
            raw = r.read()
            return json.loads(raw) if raw else None

    def get(self, path: str, **query):
        q = {k: v for k, v in query.items() if v is not None}
        return self.call("GET", f"{path}?{urllib.parse.urlencode(q, doseq=True)}" if q else path)

    def upload(self, path: str, data: bytes):
        with self._request("PUT", path, data, "application/gzip", timeout=max(self.timeout, 600)) as r:
            return json.loads(r.read())

    def events(self, job_id: str, after: int = 0) -> Iterator[tuple[str, dict]]:
        """(event, data) from the job's event stream: ("job_event", event) as they're stored, then ("end",
        {"status", "rc"})."""
        with self._request(
            "GET", f"/jobs/{job_id}/events/stream?after={after}", accept="text/event-stream", timeout=120
        ) as r:
            kind = "message"
            data: list[str] = []
            for raw in r:
                line = raw.decode("utf-8", "replace").rstrip("\r\n")
                if not line:
                    if data:
                        yield kind, json.loads("\n".join(data))
                    kind, data = "message", []
                elif line.startswith("event:"):
                    kind = line[6:].strip()
                elif line.startswith("data:"):
                    data.append(line[5:].lstrip())
