# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The worker's secrets, from variables or files."""

import pytest

from glodrik_worker.serve import secret_env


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
    import subprocess

    from glodrik_worker.serve import Api

    cert = tmp_path / "tls.crt"
    subprocess.run(
        [
            "openssl",
            "req",
            "-x509",
            "-newkey",
            "ec",
            "-pkeyopt",
            "ec_paramgen_curve:prime256v1",
            "-nodes",
            "-days",
            "1",
            "-subj",
            "/CN=glodrik.test",
            "-keyout",
            str(tmp_path / "tls.key"),
            "-out",
            str(cert),
        ],
        check=True,
        capture_output=True,
    )
    monkeypatch.setenv("GLODRIK_TRUSTED_CA", str(cert))
    assert Api("http://glodrik-api:8000", "t")._tls() is None
    context = Api("https://glodrik.test:8444", "t")._tls()
    assert context is not None
    assert any(dict(x[0] for x in c["subject"]).get("commonName") == "glodrik.test" for c in context.get_ca_certs())
