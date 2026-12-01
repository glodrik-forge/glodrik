# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A small SMTP server for tests: plain SMTP with AUTH PLAIN, keeping what it receives. Not a mail server:
enough for smtplib's client (EHLO, AUTH, MAIL, RCPT, DATA, QUIT)."""

from __future__ import annotations

import base64
import socketserver
import threading
from email import message_from_bytes, policy
from email.message import Message


class FakeSMTP:
    def __init__(self, login: tuple[str, str] | None = None, fail: str | None = None):
        self.messages: list[tuple[str, list[str], Message]] = []
        self.login, self.fail = login, fail
        outer = self

        class Handler(socketserver.StreamRequestHandler):
            def reply(self, line: str) -> None:
                self.wfile.write(f"{line}\r\n".encode())

            def handle(self) -> None:
                self.reply("220 fake ESMTP")
                sender, rcpts, authed = None, [], outer.login is None
                while line := self.rfile.readline():
                    cmd = line.decode().rstrip("\r\n")
                    verb = cmd.split(" ", 1)[0].upper()
                    if verb in ("EHLO", "HELO"):
                        self.reply("250-fake")
                        if outer.login:
                            self.reply("250-AUTH PLAIN")
                        self.reply("250 8BITMIME")
                    elif verb == "AUTH":
                        parts = cmd.split()
                        creds = base64.b64decode(parts[2]).split(b"\0") if len(parts) > 2 else []
                        if outer.login and [c.decode() for c in creds[1:]] == list(outer.login):
                            authed = True
                            self.reply("235 ok")
                        else:
                            self.reply("535 authentication failed")
                    elif verb == "MAIL":
                        if not authed:
                            self.reply("530 authentication required")
                            continue
                        if outer.fail:
                            self.reply(f"451 {outer.fail}")
                            continue
                        sender, rcpts = cmd.split(":", 1)[1].strip().strip("<>").split(">")[0], []
                        self.reply("250 ok")
                    elif verb == "RCPT":
                        rcpts.append(cmd.split(":", 1)[1].strip().strip("<>"))
                        self.reply("250 ok")
                    elif verb == "DATA":
                        self.reply("354 go on")
                        data = b""
                        while (chunk := self.rfile.readline()) not in (b".\r\n", b""):
                            data += chunk[1:] if chunk.startswith(b"..") else chunk
                        outer.messages.append((sender, rcpts, message_from_bytes(data, policy=policy.default)))
                        self.reply("250 queued")
                    elif verb == "RSET":
                        self.reply("250 ok")
                    elif verb == "NOOP":
                        self.reply("250 ok")
                    elif verb == "QUIT":
                        self.reply("221 bye")
                        return
                    else:
                        self.reply("502 not here")

        self.server = socketserver.ThreadingTCPServer(("127.0.0.1", 0), Handler)
        self.server.daemon_threads = True
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()

    @property
    def url(self) -> str:
        return f"smtp+insecure://127.0.0.1:{self.port}"

    def close(self) -> None:
        self.server.shutdown()
        self.server.server_close()
