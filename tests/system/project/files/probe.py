# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Tries TCP connections and prints {"host:port": "open" | error name} as JSON.

probe.py HOST:PORT ...    "gateway" as host means the default route's gateway.
"""

import json
import socket
import sys


def default_gateway() -> str:
    for line in open("/proc/net/route").read().splitlines()[1:]:
        fields = line.split()
        if fields[1] == "00000000":
            return socket.inet_ntoa(bytes.fromhex(fields[2])[::-1])
    return "0.0.0.0"  # noqa: S104


out = {}
for target in sys.argv[1:]:
    host, port = target.rsplit(":", 1)
    addr = default_gateway() if host == "gateway" else host
    try:
        with socket.create_connection((addr, int(port)), timeout=3):
            out[target] = "open"
    except OSError as e:
        out[target] = type(e).__name__
print(json.dumps(out))
