# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""GLODRIK_VALKEY_URL: one Valkey, or Valkey with Sentinel (valkeyurl.py)."""

from pathlib import Path

import pytest
from valkey.sentinel import SentinelConnectionPool

from glodrik_api import valkeyurl


def test_one_valkey_as_before():
    v = valkeyurl.connect("valkeys://:secret@valkey.example:6380/2")
    kwargs = v.connection_pool.connection_kwargs
    assert (kwargs["host"], kwargs["port"], kwargs["db"], kwargs["password"]) == ("valkey.example", 6380, 2, "secret")


def test_sentinels_and_their_primary():
    v = valkeyurl.connect("valkey+sentinel://:secret@s1,s2:26380,[fd00::3]/glodrik/1")
    pool = v.connection_pool
    assert isinstance(pool, SentinelConnectionPool)
    assert pool.service_name == "glodrik"
    assert (pool.connection_kwargs["db"], pool.connection_kwargs["password"]) == (1, "secret")
    sentinels = pool.sentinel_manager.sentinels
    assert [
        (s.connection_pool.connection_kwargs["host"], s.connection_pool.connection_kwargs["port"]) for s in sentinels
    ] == [
        ("s1", 26379),
        ("s2", 26380),
        ("fd00::3", 26379),
    ]
    assert sentinels[0].connection_pool.connection_kwargs["password"] == "secret"


def test_tls_and_own_sentinel_credentials():
    sentinels, service, kwargs, sentinel_kwargs = valkeyurl.parse(
        "valkeys+sentinel://glodrik:p%40ss@s1:26379/my%20primary"
        "?ssl_ca_certs=/etc/ca.pem&socket_timeout=5&sentinel_username=watch&sentinel_password=w%26rd"
    )
    assert (sentinels, service) == ([("s1", 26379)], "my primary")
    assert kwargs == {
        "username": "glodrik",
        "password": "p@ss",
        "ssl": True,
        "ssl_ca_certs": "/etc/ca.pem",
        "socket_timeout": 5.0,
    }
    assert sentinel_kwargs == {
        "ssl": True,
        "ssl_ca_certs": "/etc/ca.pem",
        "socket_timeout": 5.0,
        "username": "watch",
        "password": "w&rd",
    }


def test_sentinels_without_a_password():
    _, _, kwargs, sentinel_kwargs = valkeyurl.parse("valkey+sentinel://:secret@s1/glodrik?sentinel_password=")
    assert kwargs["password"] == "secret"
    assert "password" not in sentinel_kwargs


def test_a_sentinel_that_does_not_answer():
    """A machine that is off: connecting gives up after a few seconds, so that the next Sentinel is asked."""
    v = valkeyurl.connect("valkey+sentinel://s1,s2/glodrik")
    for sentinel in v.connection_pool.sentinel_manager.sentinels:
        connection = sentinel.connection_pool.make_connection()
        assert connection.socket_timeout == connection.socket_connect_timeout == valkeyurl.SENTINEL_TIMEOUT


@pytest.mark.parametrize(
    ("url", "error"),
    [
        ("valkey+sentinel://:secret@s1", "no service name"),
        ("valkey+sentinel://:secret@/glodrik", "no Sentinel"),
        ("valkey+sentinel://:secret@s1:port/glodrik", "isn't a number"),
        ("valkey+sentinel://:secret@s1,,s2/glodrik", "without a host"),
    ],
)
def test_wrong_urls_never_show_the_password(url, error):
    with pytest.raises(ValueError, match=error) as e:
        valkeyurl.parse(url)
    assert "secret" not in str(e.value)


def test_kept_the_same_in_the_worker():
    """valkeyurl.py exists twice, once per package; they must not drift apart."""
    here = Path(valkeyurl.__file__)
    worker = here.parents[3] / "worker" / "src" / "glodrik_worker" / "valkeyurl.py"
    assert worker.read_text() == here.read_text()
