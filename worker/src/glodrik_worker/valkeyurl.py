# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Valkey's client from GLODRIK_VALKEY_URL. Kept the same in api/src/glodrik_api/valkeyurl.py and
worker/src/glodrik_worker/valkeyurl.py.

valkey://, valkeys://, redis://, rediss:// and unix:// are one Valkey, as valkey-py's from_url takes them. With
Sentinel: valkey+sentinel://[[username]:password@]host[:port][,host[:port]...]/service[/db][?options] (port 26379 by
default), valkeys+sentinel:// with TLS to the Sentinels and to Valkey. The client asks the Sentinels for the service's
primary, and again after a failover. The Sentinels take the URL's username and password too, unless the options
sentinel_username or sentinel_password say otherwise (sentinel_password empty: none). The other options are those of
one Valkey, such as ssl_ca_certs or socket_timeout, for the Sentinels too.
"""

from __future__ import annotations

from urllib.parse import parse_qsl, unquote, urlencode

import valkey
from valkey.connection import SSLConnection, parse_url
from valkey.sentinel import Sentinel

SENTINEL_PORT = 26379
# Seconds until the next Sentinel is asked. valkey-py waits as long as the system does, which is minutes for a machine
# that is off or cut off.
SENTINEL_TIMEOUT = 3.0
# A Sentinel URL's scheme: that of one Valkey, for its options.
SCHEMES = {
    "valkey+sentinel": "valkey",
    "redis+sentinel": "valkey",
    "valkeys+sentinel": "valkeys",
    "rediss+sentinel": "valkeys",
}


def connect(url: str) -> valkey.Valkey:
    """The client for the URL: one Valkey, or the primary that the Sentinels name."""
    scheme, sep, _ = url.partition("://")
    if not sep or scheme.lower() not in SCHEMES:
        return valkey.Valkey.from_url(url)
    sentinels, service, kwargs, sentinel_kwargs = parse(url)
    return Sentinel(sentinels, sentinel_kwargs=sentinel_kwargs).master_for(service, **kwargs)


def parse(url: str) -> tuple[list[tuple[str, int]], str, dict, dict]:
    """A Sentinel URL's Sentinels, service, and the options for Valkey and for the Sentinels. Errors never show the
    URL: it may have a password."""
    scheme, _, rest = url.partition("://")
    rest, _, query = rest.partition("?")
    netloc, _, path = rest.partition("/")
    userinfo, at, hosts = netloc.rpartition("@")
    service, _, db = path.partition("/")
    if not hosts:
        raise ValueError("GLODRIK_VALKEY_URL: no Sentinel in it, as in valkey+sentinel://host:26379/service")
    if not service:
        raise ValueError("GLODRIK_VALKEY_URL: no service name of Sentinel in it, as in valkey+sentinel://host/service")
    sentinels = [_host_port(h) for h in hosts.split(",")]
    options = dict(parse_qsl(query, keep_blank_values=True))
    sentinel_auth = {k: options.pop(f"sentinel_{k}") for k in ("username", "password") if f"sentinel_{k}" in options}
    # valkey-py reads the options of one Valkey (TLS, timeouts, the database) from a URL of one.
    one = f"{SCHEMES[scheme.lower()]}://{userinfo}{at}localhost/{db.strip('/')}"
    kwargs = parse_url(f"{one}?{urlencode(options)}" if options else one)
    kwargs.pop("host", None)
    kwargs.pop("port", None)
    if kwargs.pop("connection_class", None) is SSLConnection:
        kwargs["ssl"] = True
    sentinel_kwargs = {k: v for k, v in kwargs.items() if k.startswith(("socket_", "ssl"))}
    sentinel_kwargs.setdefault("socket_timeout", SENTINEL_TIMEOUT)
    for key in ("username", "password"):
        value = sentinel_auth.get(key, kwargs.get(key))
        if value:
            sentinel_kwargs[key] = value
    return sentinels, unquote(service), kwargs, sentinel_kwargs


def _host_port(text: str) -> tuple[str, int]:
    if text.startswith("["):  # IPv6: [::1]:26379
        host, _, port = text[1:].partition("]")
        port = port.removeprefix(":")
    else:
        host, _, port = text.partition(":")
    if not host:
        raise ValueError("GLODRIK_VALKEY_URL: a Sentinel without a host")
    if port and not port.isdigit():
        raise ValueError("GLODRIK_VALKEY_URL: a Sentinel's port isn't a number")
    return host, int(port) if port else SENTINEL_PORT
