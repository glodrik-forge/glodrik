# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The worker's secrets, from variables or files."""

import pytest

from glodrik_worker.serve import Api, secret_env

# Self-signed for glodrik.test, valid until 2126; its key was thrown away.
CERTIFICATE = """\
-----BEGIN CERTIFICATE-----
MIIBZTCCAQqgAwIBAgIUKsSqorfWY/fhGSAMB4OlcfaBgAQwCgYIKoZIzj0EAwIw
FzEVMBMGA1UEAwwMZ2xvZHJpay50ZXN0MCAXDTI2MTIyNzE2MDUwNVoYDzIxMjYx
MjAzMTYwNTA1WjAXMRUwEwYDVQQDDAxnbG9kcmlrLnRlc3QwWTATBgcqhkjOPQIB
BggqhkjOPQMBBwNCAARJOcoHdpQmXkA9udx6Zafav8rZ8WXnE3iOSBbic2ECUxKd
NBFZpdHhF4AFiCO6P2sorXXw3ShVetpkSMKjHtF9ozIwMDAdBgNVHQ4EFgQUexT4
wV17HrEH+ygv7R0Tc9pjrhswDwYDVR0TAQH/BAUwAwEB/zAKBggqhkjOPQQDAgNJ
ADBGAiEA5x3gHneVn9/cNh6XXwiTiA7ZC2bmhrarLGSc35+Awz0CIQDzyTaoAk3V
6Q6eDEpPVGt3wK6T3+MGjCzKY2ag/C/9CQ==
-----END CERTIFICATE-----
"""


def test_secret_from_variable_or_file(tmp_path):
    path = tmp_path / "token"
    path.write_text("from a file\n")
    assert secret_env("TOKEN", {"TOKEN": "from the environment"}) == "from the environment"
    assert secret_env("TOKEN", {"TOKEN_FILE": str(path)}) == "from a file"


def test_secret_problems_are_named(tmp_path):
    empty = tmp_path / "empty"
    empty.write_text("\n")
    for env, message in (
        ({}, "TOKEN is not set"),
        ({"TOKEN": "x", "TOKEN_FILE": str(empty)}, "TOKEN and TOKEN_FILE are both set"),
        ({"TOKEN_FILE": str(tmp_path / "missing")}, "TOKEN_FILE: .*No such file"),
        ({"TOKEN_FILE": str(empty)}, "is empty"),
    ):
        with pytest.raises(SystemExit, match=message):
            secret_env("TOKEN", env)


def test_api_over_https_trusts_glodriks_certificate(tmp_path, monkeypatch):
    """A worker on another machine reaches the API through the proxy's worker port, with Glodrik's own certificate
    (GLODRIK_TRUSTED_CA) besides the system's CAs; over HTTP there is no TLS."""
    cert = tmp_path / "tls.crt"
    cert.write_text(CERTIFICATE)
    monkeypatch.setenv("GLODRIK_TRUSTED_CA", str(cert))
    assert Api("http://glodrik-api:8000", "t")._tls() is None
    context = Api("https://glodrik.test:8444", "t")._tls()
    assert context is not None
    assert any(dict(x[0] for x in c["subject"]).get("commonName") == "glodrik.test" for c in context.get_ca_certs())
