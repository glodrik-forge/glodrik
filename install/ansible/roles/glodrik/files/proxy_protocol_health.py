# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Glodrik's health over HTTPS on a port that takes the PROXY protocol (glodrik_proxy_protocol), which the uri module
can't send: exit status 0 if /api/health answers 200. Argument: the port."""

import socket
import ssl
import sys

port = int(sys.argv[1])
context = ssl.create_default_context()
context.check_hostname = False
context.verify_mode = ssl.CERT_NONE
try:
    with socket.create_connection(("127.0.0.1", port), timeout=10) as raw:
        raw.sendall(f"PROXY TCP4 127.0.0.1 127.0.0.1 0 {port}\r\n".encode())
        with context.wrap_socket(raw) as tls:
            tls.sendall(b"GET /api/health HTTP/1.1\r\nHost: 127.0.0.1\r\nConnection: close\r\n\r\n")
            status = tls.recv(64).split(b" ", 2)[1]
except (OSError, IndexError) as e:
    sys.exit(f"no answer: {e}")
sys.exit(0 if status == b"200" else f"status {status.decode(errors='replace')}")
