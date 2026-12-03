#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""git's smart HTTP protocol (git http-backend) with basic auth, and a minimal Git LFS server, for the
tests only. HTTP on 8080; HTTPS on 8443 too if /etc/gitserver/tls has cert.pem and key.pem.

LFS: the batch API (POST /<repo>/info/lfs/objects/batch) answers downloads of objects in /srv/lfs
(named by their SHA-256) with links to GET /lfs/<oid>, and reports others as missing (404), as a
server does after big files were removed. Tests put objects into /srv/lfs directly.

Paths under /slow/ answer after 10 minutes: a git server that hangs, for the sync timeout. Files under
/files/ (from /srv/files) need no login: collection and role archives for requirements files.
"""

import base64
import json
import os
import re
import ssl
import subprocess
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

USER, PASSWORD = os.environ["GIT_HTTP_USER"], os.environ["GIT_HTTP_PASSWORD"]
EXPECTED = "Basic " + base64.b64encode(f"{USER}:{PASSWORD}".encode()).decode()
LFS = Path("/srv/lfs")
OID = re.compile(r"^[0-9a-f]{64}$")
TLS = Path("/etc/gitserver/tls")


class Handler(BaseHTTPRequestHandler):
    def reply(self, status: int, data: bytes, content_type: str, headers=()) -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def handle_one(self):
        if self.path.startswith("/files/"):
            f = Path("/srv/files") / Path(self.path.removeprefix("/files/")).name
            if not f.is_file():
                return self.reply(404, b"not found", "text/plain")
            return self.reply(200, f.read_bytes(), "application/octet-stream")
        if self.headers.get("Authorization") != EXPECTED:
            self.send_response(401)
            self.send_header("WWW-Authenticate", 'Basic realm="git"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        path, _, query = self.path.partition("?")
        if path.startswith("/slow/"):
            time.sleep(600)
        body = self.rfile.read(int(self.headers.get("Content-Length") or 0))
        if path.endswith("/info/lfs/objects/batch"):
            return self.lfs_batch(body)
        if path.startswith("/lfs/"):
            return self.lfs_object(path.removeprefix("/lfs/"))
        env = {
            "GIT_PROJECT_ROOT": "/srv/git",
            "GIT_HTTP_EXPORT_ALL": "1",
            "PATH_INFO": path,
            "QUERY_STRING": query,
            "REQUEST_METHOD": self.command,
            "REMOTE_USER": USER,
            "CONTENT_TYPE": self.headers.get("Content-Type", ""),
            "CONTENT_LENGTH": str(len(body)),
            "PATH": "/usr/bin:/bin",
        }
        out = subprocess.run(["git", "http-backend"], input=body, env=env, capture_output=True).stdout
        head, _, data = out.partition(b"\r\n\r\n")
        status = 200
        headers = []
        for line in head.decode().split("\r\n"):
            k, _, v = line.partition(":")
            if k.lower() == "status":
                status = int(v.split()[0])
            elif k:
                headers.append((k, v.strip()))
        self.send_response(status)
        for k, v in headers:
            self.send_header(k, v)
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def lfs_batch(self, body: bytes) -> None:
        request = json.loads(body)
        base = f"{'https' if isinstance(self.connection, ssl.SSLSocket) else 'http'}://{self.headers['Host']}"
        objects = []
        for o in request.get("objects", []):
            oid = o.get("oid", "")
            if OID.match(oid) and (LFS / oid).is_file():
                objects.append(
                    {
                        "oid": oid,
                        "size": (LFS / oid).stat().st_size,
                        "authenticated": True,
                        "actions": {"download": {"href": f"{base}/lfs/{oid}", "header": {"Authorization": EXPECTED}}},
                    }
                )
            else:
                objects.append(
                    {"oid": oid, "size": o.get("size", 0), "error": {"code": 404, "message": "Object does not exist"}}
                )
        self.reply(200, json.dumps({"transfer": "basic", "objects": objects}).encode(), "application/vnd.git-lfs+json")

    def lfs_object(self, oid: str) -> None:
        if not OID.match(oid) or not (LFS / oid).is_file():
            return self.reply(404, b"not found", "text/plain")
        self.reply(200, (LFS / oid).read_bytes(), "application/octet-stream")

    do_GET = do_POST = handle_one


if (TLS / "cert.pem").exists():
    tls = ThreadingHTTPServer(("", 8443), Handler)
    ctx = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    ctx.load_cert_chain(TLS / "cert.pem", TLS / "key.pem")
    tls.socket = ctx.wrap_socket(tls.socket, server_side=True)
    threading.Thread(target=tls.serve_forever, daemon=True).start()
ThreadingHTTPServer(("", 8080), Handler).serve_forever()
