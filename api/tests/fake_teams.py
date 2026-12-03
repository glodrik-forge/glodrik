# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A fake of Teams' Workflows webhook, Entra ID's token endpoint and Slack's incoming webhooks, for tests: keeps
what's posted, answers with a chosen status (and, for Slack, an error code as the body)."""

from __future__ import annotations

import json
import threading
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


class FakeTeams:
    def __init__(self, status: int = 202):
        self.posts: list[tuple[str, dict, dict]] = []  # (path, headers, body)
        self.status = status
        self.error: str | None = None  # Slack: the body of an error, e.g. invalid_token
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def do_POST(self) -> None:  # noqa: N802 - http.server's name
                raw = self.rfile.read(int(self.headers.get("Content-Length", 0)))
                if self.path.endswith("/oauth2/v2.0/token"):
                    form = dict(urllib.parse.parse_qsl(raw.decode()))
                    outer.posts.append((self.path, dict(self.headers), form))
                    ok = form.get("client_secret") == "app-secret"
                    body = (
                        {"access_token": "flow-token", "expires_in": 3599}
                        if ok
                        else {
                            "error": "invalid_client",
                            "error_description": "AADSTS7000215: Invalid client secret.\nTrace",
                        }
                    )
                    self._answer(200 if ok else 401, body)
                    return
                outer.posts.append((self.path, dict(self.headers), json.loads(raw)))
                if outer.error is not None:
                    data = outer.error.encode()
                    self.send_response(outer.status)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self._answer(outer.status, {})

            def _answer(self, code: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(code)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def base(self) -> str:
        return f"http://127.0.0.1:{self.server.server_address[1]}"

    @property
    def url(self) -> str:
        return f"{self.base}/workflows/abc/triggers/manual/paths/invoke?api-version=1&sig=secret-sig"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()


def texts(node) -> list[str]:
    """Every text in a card, in order."""
    if isinstance(node, dict):
        out = [node["text"]] if isinstance(node.get("text"), str) else []
        for v in node.values():
            out += texts(v) if isinstance(v, (dict, list)) else []
        return out
    if isinstance(node, list):
        return [t for x in node for t in texts(x)]
    return []
