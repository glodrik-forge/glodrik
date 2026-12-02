#!/usr/bin/python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""An HTTPS proxy (CONNECT only) with basic auth on 3128, for the tests only. User and password come
from PROXY_USER and PROXY_PASSWORD. Each tunnel it opens is logged to /tmp/proxy.log."""

import base64
import os
import select
import socket
import socketserver
from http.server import BaseHTTPRequestHandler

EXPECTED = "Basic " + base64.b64encode(f"{os.environ['PROXY_USER']}:{os.environ['PROXY_PASSWORD']}".encode()).decode()


class Handler(BaseHTTPRequestHandler):
    # Keeps the connection after a 407, as real proxies do: git first tries without a login (anyauth).
    protocol_version = "HTTP/1.1"

    def do_CONNECT(self):
        if self.headers.get("Proxy-Authorization") != EXPECTED:
            self.send_response(407)
            self.send_header("Proxy-Authenticate", 'Basic realm="proxy"')
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        host, _, port = self.path.rpartition(":")
        try:
            upstream = socket.create_connection((host, int(port)), timeout=10)
        except OSError:
            self.send_error(502)
            self.close_connection = True
            return
        with open("/tmp/proxy.log", "a") as log:
            log.write(f"CONNECT {self.path}\n")
        self.send_response(200, "Connection established")
        self.end_headers()
        self.close_connection = True  # after the tunnel
        conns = [self.connection, upstream]
        while True:
            readable, _, _ = select.select(conns, [], [], 30)
            if not readable:
                break
            for s in readable:
                data = s.recv(65536)
                if not data:
                    upstream.close()
                    return
                (upstream if s is self.connection else self.connection).sendall(data)
        upstream.close()


class Server(socketserver.ThreadingMixIn, socketserver.TCPServer):
    allow_reuse_address = True
    daemon_threads = True


Server(("", 3128), Handler).serve_forever()
