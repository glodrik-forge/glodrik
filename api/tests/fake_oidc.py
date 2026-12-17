# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A fake OpenID Connect provider for tests: discovery, keys, token and userinfo endpoints on 127.0.0.1.

The test signs a user in by giving the claims for a code (`fake.grant(code, claims)`); the token endpoint checks
the client's secret and the PKCE verifier, and answers with an ID token signed by the provider's RSA key (or what
the test breaks on purpose: `fake.id_token = lambda claims: ...`).
"""

from __future__ import annotations

import base64
import hashlib
import json
import threading
import time
import urllib.parse
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import padding, rsa

CLIENT_ID, CLIENT_SECRET = "glodrik", "client-secret"


def b64(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def jwt(header: dict, claims: dict, sign) -> str:
    signed = f"{b64(json.dumps(header).encode())}.{b64(json.dumps(claims).encode())}"
    return f"{signed}.{b64(sign(signed.encode()))}"


class FakeOidc:
    def __init__(self) -> None:
        self.key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        self.kid = "k1"
        self.codes: dict[str, dict] = {}  # code -> {"claims", "challenge"}
        self.userinfo: dict | None = None  # extra claims from the userinfo endpoint
        self.requests: list[str] = []
        self.id_token = self.sign
        self.issuer_suffix = ""  # "/" for providers like authentik
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_args) -> None:
                pass

            def do_GET(self) -> None:  # noqa: N802 - http.server's name
                outer.requests.append(self.path)
                if self.path == "/.well-known/openid-configuration":
                    b = outer.base
                    return self._answer(
                        200,
                        {
                            "issuer": outer.issuer,
                            "authorization_endpoint": f"{b}/auth",
                            "token_endpoint": f"{b}/token",
                            "jwks_uri": f"{b}/keys",
                            "userinfo_endpoint": f"{b}/userinfo",
                        },
                    )
                if self.path == "/keys":
                    return self._answer(200, {"keys": [outer.jwk()]})
                if self.path == "/userinfo":
                    if self.headers.get("Authorization") != "Bearer access-token":
                        return self._answer(401, {"error": "invalid_token"})
                    return self._answer(200, outer.userinfo or {})
                self._answer(404, {})

            def do_POST(self) -> None:  # noqa: N802
                outer.requests.append(self.path)
                form = dict(
                    urllib.parse.parse_qsl(self.rfile.read(int(self.headers.get("Content-Length", 0))).decode())
                )
                basic = base64.b64encode(f"{CLIENT_ID}:{CLIENT_SECRET}".encode()).decode()
                if self.headers.get("Authorization") != f"Basic {basic}":
                    return self._answer(
                        401, {"error": "invalid_client", "error_description": "Invalid client credentials"}
                    )
                grant = outer.codes.pop(form.get("code", ""), None)
                if grant is None:
                    return self._answer(400, {"error": "invalid_grant", "error_description": "Code not valid"})
                challenge = b64(hashlib.sha256(form.get("code_verifier", "").encode()).digest())
                if challenge != grant["challenge"]:
                    return self._answer(
                        400, {"error": "invalid_grant", "error_description": "PKCE verification failed"}
                    )
                self._answer(
                    200,
                    {
                        "access_token": "access-token",
                        "token_type": "Bearer",
                        "id_token": outer.id_token(grant["claims"]),
                    },
                )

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
    def issuer(self) -> str:
        return f"{self.base}{self.issuer_suffix}"

    def jwk(self) -> dict:
        n = self.key.public_key().public_numbers()
        return {
            "kty": "RSA",
            "kid": self.kid,
            "use": "sig",
            "alg": "RS256",
            "n": b64(n.n.to_bytes((n.n.bit_length() + 7) // 8, "big")),
            "e": b64(n.e.to_bytes(3, "big")),
        }

    def sign(self, claims: dict, alg: str = "RS256") -> str:
        return jwt(
            {"alg": alg, "kid": self.kid, "typ": "JWT"},
            claims,
            lambda data: self.key.sign(data, padding.PKCS1v15(), hashes.SHA256()),
        )

    def claims(self, nonce: str, **extra) -> dict:
        now = int(time.time())
        return {
            "iss": self.issuer,
            "aud": CLIENT_ID,
            "azp": CLIENT_ID,
            "iat": now,
            "exp": now + 300,
            "nonce": nonce,
            **extra,
        }

    def grant(self, code: str, challenge: str, claims: dict) -> None:
        self.codes[code] = {"claims": claims, "challenge": challenge}

    def close(self) -> None:
        self.server.shutdown()
