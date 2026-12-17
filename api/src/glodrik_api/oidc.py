# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Signing in through an OpenID Connect provider such as Keycloak (docs: design/oidc.md).

The authorization code flow with PKCE, as a confidential client:

1. GET /api/oidc/login: a state, a nonce and a PKCE verifier are kept in Valkey for ten minutes, and the
   browser gets a cookie whose hash is stored with them (so a callback only works in the browser that
   started it: no login CSRF). It's sent on to the provider's authorization endpoint.
2. GET /api/oidc/callback: the state is taken (once) and checked against the cookie, the code exchanged for
   tokens at the token endpoint, the ID token verified (signature against the provider's keys, issuer,
   audience, expiry, nonce), and the userinfo endpoint's claims added. The user is found by the provider's
   subject, or created (or linked by name, if allowed), their name, e-mail, admin right and directory
   groups updated, and a session created.
3. The browser goes back to the UI with a one-time code (a minute, once), which the UI exchanges for the
   session's token (POST /api/oidc/exchange). The token itself never is in a URL.

No new dependency: urllib for HTTP, cryptography (already used for credentials) for the signatures.
"""

from __future__ import annotations

import base64
import hashlib
import json
import secrets
import ssl
import threading
import time
import urllib.error
import urllib.parse
import urllib.request

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.asymmetric import ec, padding, rsa
from cryptography.hazmat.primitives.asymmetric.utils import encode_dss_signature

from .settings import OidcSettings

TIMEOUT = 15
CACHE_SECONDS = 3600  # discovery and keys; keys are fetched again at once for an unknown kid
LEEWAY = 60  # clock skew allowed for exp and iat
STATE_SECONDS = 600
CODE_SECONDS = 60
Hash = hashes.SHA256 | hashes.SHA384 | hashes.SHA512
Curve = ec.SECP256R1 | ec.SECP384R1 | ec.SECP521R1
HASHES: dict[str, type[Hash]] = {
    "256": hashes.SHA256,
    "384": hashes.SHA384,
    "512": hashes.SHA512,
}
CURVES: dict[str, type[Curve]] = {
    "P-256": ec.SECP256R1,
    "P-384": ec.SECP384R1,
    "P-521": ec.SECP521R1,
}


class OidcError(Exception):
    """Signing in failed; the message is shown to the user, so it names no secrets."""


def _b64(data: str) -> bytes:
    return base64.urlsafe_b64decode(data + "=" * (-len(data) % 4))


def _int(data: str) -> int:
    return int.from_bytes(_b64(data), "big")


def pkce() -> tuple[str, str]:
    """(verifier, S256 challenge)."""
    verifier = secrets.token_urlsafe(48)
    challenge = base64.urlsafe_b64encode(hashlib.sha256(verifier.encode()).digest()).rstrip(b"=").decode()
    return verifier, challenge


def verify_signature(token: str, keys: list[dict]) -> dict:
    """The JWT's claims if its signature verifies with one of the keys (RS*, PS*, ES*; never none or HS*)."""
    try:
        head_b64, body_b64, sig_b64 = token.split(".")
        header = json.loads(_b64(head_b64))
        claims = json.loads(_b64(body_b64))
        signature = _b64(sig_b64)
    except (ValueError, json.JSONDecodeError) as e:
        raise OidcError("the provider's ID token isn't a JWT") from e
    alg, kid = header.get("alg", ""), header.get("kid")
    if alg[:2] not in ("RS", "PS", "ES") or alg[2:] not in HASHES:
        raise OidcError(f"the provider signs ID tokens with {alg or 'nothing'}, not RS256, PS256 or ES256")
    digest = HASHES[alg[2:]]()
    signed = f"{head_b64}.{body_b64}".encode()
    candidates = [k for k in keys if (kid is None or k.get("kid") == kid) and k.get("use", "sig") == "sig"]
    for k in candidates:
        try:
            if alg.startswith(("RS", "PS")) and k.get("kty") == "RSA":
                rsa_key = rsa.RSAPublicNumbers(_int(k["e"]), _int(k["n"])).public_key()
                pad: padding.AsymmetricPadding = (
                    padding.PKCS1v15()
                    if alg.startswith("RS")
                    else padding.PSS(mgf=padding.MGF1(digest), salt_length=digest.digest_size)
                )
                rsa_key.verify(signature, signed, pad, digest)
                return claims
            if alg.startswith("ES") and k.get("kty") == "EC" and k.get("crv") in CURVES:
                ec_key = ec.EllipticCurvePublicNumbers(_int(k["x"]), _int(k["y"]), CURVES[k["crv"]]()).public_key()
                half = len(signature) // 2
                ec_key.verify(
                    encode_dss_signature(
                        int.from_bytes(signature[:half], "big"), int.from_bytes(signature[half:], "big")
                    ),
                    signed,
                    ec.ECDSA(digest),
                )
                return claims
        except InvalidSignature, KeyError, ValueError:
            continue
    raise OidcError("the ID token's signature doesn't verify with the provider's keys")


def check_claims(claims: dict, issuer: str, client_id: str, nonce: str, now: float | None = None) -> None:
    now = time.time() if now is None else now
    if claims.get("iss") != issuer:
        raise OidcError("the ID token is from another issuer")
    aud = claims.get("aud")
    auds = aud if isinstance(aud, list) else [aud]
    if client_id not in auds or (len(auds) > 1 and claims.get("azp", client_id) != client_id):
        raise OidcError("the ID token is for another client")
    if not isinstance(claims.get("exp"), (int, float)) or claims["exp"] < now - LEEWAY:
        raise OidcError("the ID token has expired (is the clock right?)")
    if isinstance(claims.get("iat"), (int, float)) and claims["iat"] > now + LEEWAY:
        raise OidcError("the ID token is from the future (is the clock right?)")
    if not nonce or claims.get("nonce") != nonce:
        raise OidcError("the ID token's nonce doesn't match the sign-in")
    if not claims.get("sub"):
        raise OidcError("the ID token has no subject")


class Provider:
    """One provider's endpoints and keys (cached), and the requests to it."""

    def __init__(self, settings: OidcSettings, redirect_uri: str) -> None:
        self.settings, self.redirect_uri = settings, redirect_uri
        self.ssl = ssl.create_default_context()
        if settings.ca:
            self.ssl.load_verify_locations(cadata=settings.ca)
        self._meta: tuple[dict, float] | None = None
        self._keys: tuple[list[dict], float] | None = None
        self._lock = threading.Lock()

    def _request(self, url: str, data: dict | None = None, headers: dict | None = None) -> dict:
        if not url.startswith(("https://", "http://")):  # the provider's metadata names the endpoints
            raise OidcError(f"the provider's address isn't a web address: {url!r}")
        body = urllib.parse.urlencode(data).encode() if data is not None else None
        req = urllib.request.Request(url, data=body, headers={"Accept": "application/json", **(headers or {})})  # noqa: S310
        try:
            with urllib.request.urlopen(  # noqa: S310
                req, timeout=TIMEOUT, context=self.ssl if url.startswith("https") else None
            ) as r:
                return json.loads(r.read())
        except urllib.error.HTTPError as e:
            try:
                detail = json.loads(e.read())
                why = detail.get("error_description") or detail.get("error") or ""
            except ValueError, AttributeError:
                why = ""
            raise OidcError(f"the provider answered {e.code}{f': {why}' if why else ''}") from None
        except (OSError, ValueError) as e:
            raise OidcError(f"the provider can't be reached ({type(e).__name__}: {e})") from None

    def metadata(self) -> dict:
        with self._lock:
            if self._meta and self._meta[1] > time.monotonic():
                return self._meta[0]
        meta = self._request(f"{self.settings.issuer}/.well-known/openid-configuration")
        issuer = meta.get("issuer")
        if not isinstance(issuer, str) or issuer.rstrip("/") != self.settings.issuer.rstrip("/"):
            raise OidcError(f"the provider calls itself {issuer!r}, not the configured issuer")
        for need in ("authorization_endpoint", "token_endpoint", "jwks_uri"):
            if not meta.get(need):
                raise OidcError(f"the provider's configuration has no {need}")
        with self._lock:
            self._meta = (meta, time.monotonic() + CACHE_SECONDS)
        return meta

    def keys(self, fresh: bool = False) -> list[dict]:
        with self._lock:
            if not fresh and self._keys and self._keys[1] > time.monotonic():
                return self._keys[0]
        keys = self._request(self.metadata()["jwks_uri"]).get("keys") or []
        with self._lock:
            self._keys = (keys, time.monotonic() + CACHE_SECONDS)
        return keys

    def authorize_url(self, state: str, nonce: str, challenge: str) -> str:
        q = {
            "response_type": "code",
            "client_id": self.settings.client_id,
            "redirect_uri": self.redirect_uri,
            "scope": self.settings.scopes,
            "state": state,
            "nonce": nonce,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
        }
        return f"{self.metadata()['authorization_endpoint']}?{urllib.parse.urlencode(q)}"

    def sign_in(self, code: str, verifier: str, nonce: str) -> dict:
        """The verified ID token's claims with the userinfo's added (the ID token's win)."""
        auth = base64.b64encode(
            f"{urllib.parse.quote(self.settings.client_id, safe='')}:"
            f"{urllib.parse.quote(self.settings.client_secret, safe='')}".encode()
        ).decode()
        tokens = self._request(
            self.metadata()["token_endpoint"],
            {
                "grant_type": "authorization_code",
                "code": code,
                "redirect_uri": self.redirect_uri,
                "code_verifier": verifier,
            },
            {"Authorization": f"Basic {auth}"},
        )
        id_token = tokens.get("id_token")
        if not id_token:
            raise OidcError("the provider sent no ID token (is the openid scope requested?)")
        try:
            claims = verify_signature(id_token, self.keys())
        except OidcError:
            claims = verify_signature(id_token, self.keys(fresh=True))  # the provider rotated its keys
        check_claims(claims, self.metadata()["issuer"], self.settings.client_id, nonce)
        info_url = self.metadata().get("userinfo_endpoint")
        if info_url and tokens.get("access_token"):
            info = self._request(info_url, headers={"Authorization": f"Bearer {tokens['access_token']}"})
            if info.get("sub") == claims["sub"]:
                claims = {**info, **claims}
        return claims


def claim_list(claims: dict, name: str) -> list[str]:
    """A claim as a list of strings: groups as ["ops"] or "ops"; Keycloak's full paths ("/ops") as well."""
    v = claims.get(name)
    if v is None and "." in name:  # a nested claim, e.g. realm_access.roles
        v = claims
        for part in name.split("."):
            v = v.get(part) if isinstance(v, dict) else None
    values = v if isinstance(v, list) else [v] if isinstance(v, str) else []
    return [str(x) for x in values if isinstance(x, (str, int))]


def matches(name: str, directory: list[str]) -> bool:
    """A configured group name matches a claim's value, with or without Keycloak's leading slash."""
    return name in directory or name.lstrip("/") in {d.lstrip("/") for d in directory}
