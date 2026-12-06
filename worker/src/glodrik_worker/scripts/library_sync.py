# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A remote source's sync for the Library (docs: design/library.md#remote-sources-and-syncing), run in the
management EE with network by playbooks/library.yml:

    python3 library_sync.py <source.json> <out dir> [threads]

source.json is the spec's source (url, token, auth_url, collections, filters) and "have" (what the Library has).
It talks to the server's Galaxy v3 API as ansible-galaxy does: discovery, a namespace's collections, a
collection's versions, a version's details, the download. What matches the filters and isn't in the Library yet
is downloaded into <out dir>/files/, threads versions at once (default 4), and checked against its SHA-256; with
dependencies, each dependency's highest version that fits its range follows. <out dir>/sync.json lists the
downloads ({name, version, sha256, size, file, manifest}) and warnings. The proxy comes from the environment, the
CA bundle from SSL_CERT_FILE; the token never appears in the output.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import ssl
import sys
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

SEMVER_RE = re.compile(r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)(?:-([0-9A-Za-z.-]+))?(?:\+[0-9A-Za-z.-]+)?$")
MAX_PAGES = 200
MAX_DOWNLOAD = 1024 * 1024 * 1024
TIMEOUT = 60


def log(msg: str) -> None:
    print(msg, flush=True)


def semver_key(version: str) -> tuple:
    found = SEMVER_RE.match(version)
    if found is None:
        return (-1, -1, -1, 0, ())
    pre = found[4]
    parts = () if pre is None else tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (int(found[1]), int(found[2]), int(found[3]), 0 if pre else 1, parts)


def prerelease(version: str) -> bool:
    found = SEMVER_RE.match(version)
    return found is not None and found[4] is not None


def _complete(v: str) -> str:
    core, sep, rest = v.partition("-")
    parts = core.split(".")
    while len(parts) < 3:
        parts.append("0")
    return ".".join(parts) + (sep + rest if sep else "")


def meets(version: str, spec: str | None) -> bool:
    if not spec or spec.strip() == "*":
        return True
    key = semver_key(version)
    for part in spec.split(","):
        found = re.match(r"^\s*(==|!=|>=|<=|>|<|=)?\s*(.+?)\s*$", part)
        if found is None:
            return False
        o = semver_key(_complete(found[2]))
        op = found[1] or "=="
        if not {
            "==": key == o,
            "=": key == o,
            "!=": key != o,
            ">=": key >= o,
            "<=": key <= o,
            ">": key > o,
            "<": key < o,
        }[op]:
            return False
    return True


def fits_ansible(requires: str | None, ansible: str | None) -> bool:
    if not ansible or not requires:
        return True
    try:
        from packaging.specifiers import InvalidSpecifier, SpecifierSet
        from packaging.version import Version
    except ImportError:
        return True
    try:
        return SpecifierSet(requires).contains(Version(ansible), prereleases=True)
    except (InvalidSpecifier, ValueError):
        return True


class Server:
    def __init__(self, src: dict) -> None:
        self.url = src["url"] if src["url"].endswith("/") else src["url"] + "/"
        self.token, self.auth_url = src.get("token"), src.get("auth_url")
        self.ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        if src.get("skip_tls_verify"):
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE
        self.bearer: str | None = None
        self.bearer_lock = threading.Lock()
        self.api = ""

    def _auth(self) -> dict:
        if not self.token:
            return {}
        if self.auth_url:
            with self.bearer_lock:
                self._refresh()
            return {"Authorization": f"Bearer {self.bearer}"}
        return {"Authorization": f"Token {self.token}"}

    def _refresh(self) -> None:
        if self.bearer is None:
            body = urllib.parse.urlencode(
                {"grant_type": "refresh_token", "client_id": "cloud-services", "refresh_token": self.token}
            ).encode()
            req = urllib.request.Request(str(self.auth_url), data=body, method="POST")  # noqa: S310
            with urllib.request.urlopen(req, context=self.ctx, timeout=TIMEOUT) as r:  # noqa: S310
                self.bearer = json.loads(r.read())["access_token"]

    def get(self, url: str, raw: bool = False):
        url = urllib.parse.urljoin(self.url, url)
        for attempt in range(4):
            req = urllib.request.Request(  # noqa: S310
                url, headers={"Accept": "application/json", "User-Agent": "Glodrik-Library", **self._auth()}
            )
            try:
                r = urllib.request.urlopen(req, context=self.ctx, timeout=TIMEOUT)  # noqa: S310
                return r if raw else json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in (429, 502, 503, 504) and attempt < 3:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("unreachable")

    def discover(self) -> None:
        for candidate in (self.url, urllib.parse.urljoin(self.url, "api/")):
            try:
                data = self.get(candidate)
            except (urllib.error.HTTPError, ValueError):
                continue
            if isinstance(data, dict) and "v3" in (data.get("available_versions") or {}):
                self.url = candidate
                self.api = urllib.parse.urljoin(candidate, data["available_versions"]["v3"])
                return
        raise SystemExit(f"Not a Galaxy server with the v3 API: {self.url}")

    def pages(self, url: str):
        for _ in range(MAX_PAGES):
            data = self.get(url)
            yield from data.get("data") or data.get("results") or []
            nxt = (data.get("links") or {}).get("next") or data.get("next")
            if not nxt:
                return
            url = urllib.parse.urljoin(self.url, nxt)

    def collections_of(self, namespace: str) -> list[str]:
        url = urllib.parse.urljoin(self.api, f"collections/?namespace={urllib.parse.quote(namespace)}&limit=100")
        return sorted({f"{c['namespace']}.{c['name']}" for c in self.pages(url) if c.get("namespace") == namespace})

    def versions(self, fqcn: str) -> list[dict]:
        ns, name = fqcn.split(".")
        url = urllib.parse.urljoin(self.api, f"collections/{ns}/{name}/versions/?limit=100")
        return list(self.pages(url))

    def version(self, fqcn: str, version: str) -> dict:
        ns, name = fqcn.split(".")
        return self.get(urllib.parse.urljoin(self.api, f"collections/{ns}/{name}/versions/{version}/"))


def select(versions: list[dict], entry_range: str | None, src: dict) -> list[str]:
    """The versions to have, by the filters, newest first."""
    regex = re.compile(src["version_regex"]) if src.get("version_regex") else None
    out = []
    for v in versions:
        ver = str(v.get("version") or "")
        if not SEMVER_RE.match(ver):
            continue
        if prerelease(ver) and not src.get("prereleases"):
            continue
        if not meets(ver, entry_range) or (regex is not None and not regex.search(ver)):
            continue
        if "requires_ansible" in v and not fits_ansible(v.get("requires_ansible"), src.get("ansible_version")):
            continue
        out.append(ver)
    out.sort(key=semver_key, reverse=True)
    if src.get("latest_count"):
        out = out[: src["latest_count"]]
    return out


def download(server: Server, detail: dict, dest: Path) -> tuple[str, int]:
    want = (detail.get("artifact") or {}).get("sha256")
    h, size = hashlib.sha256(), 0
    with server.get(detail["download_url"], raw=True) as r, dest.open("wb") as f:
        while chunk := r.read(1024 * 1024):
            size += len(chunk)
            if size > MAX_DOWNLOAD:
                raise ValueError("larger than 1 GB")
            h.update(chunk)
            f.write(chunk)
    sha = h.hexdigest()
    if want and sha != want:
        dest.unlink()
        raise ValueError("the download doesn't match the server's SHA-256")
    return sha, size


def fetch(server: Server, src: dict, out: Path, fqcn: str, version: str) -> dict | str:
    """A version's details and download: its entry for sync.json, or why not ("" when its requires_ansible
    doesn't fit, which isn't a warning)."""
    try:
        detail = server.version(fqcn, version)
        if not fits_ansible(detail.get("requires_ansible"), src.get("ansible_version")):
            log(f"  {version}: requires_ansible {detail.get('requires_ansible')} doesn't fit")
            return ""
        dest = out / "files" / f"{fqcn.replace('.', '-')}-{version}.tar.gz"
        sha, size = download(server, detail, dest)
    except (urllib.error.URLError, ValueError, KeyError, OSError) as e:
        return str(e) or type(e).__name__
    meta = detail.get("metadata") or {}
    return {
        "name": fqcn,
        "version": version,
        "sha256": sha,
        "size": size,
        "file": dest.name,
        "manifest": {k: meta.get(k) for k in meta if k != "contents"},
    }


def main() -> int:
    src = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    threads = max(1, int(sys.argv[3])) if len(sys.argv) > 3 else 4
    with ThreadPoolExecutor(max_workers=threads) as pool:
        return sync(src, out, pool)


def sync(src: dict, out: Path, pool: ThreadPoolExecutor) -> int:
    (out / "files").mkdir(exist_ok=True)
    have = {k: set(v) for k, v in (src.get("have") or {}).items()}
    server = Server(src)
    server.discover()
    log(f"Galaxy API at {server.api}")
    warnings: list[str] = []
    downloads: list[dict] = []
    queue: list[tuple[str, str | None, bool]] = []  # (fqcn, range, dependency)
    for entry in src.get("collections") or []:
        name = entry["name"]
        if "." in name:
            queue.append((name, entry.get("version"), False))
            continue
        try:
            found = server.collections_of(name)
        except urllib.error.HTTPError as e:
            warnings.append(f"{name}: the server answered {e.code}")
            continue
        log(f"{name}: {len(found)} collections")
        queue.extend((fqcn, entry.get("version"), False) for fqcn in found)
    done: set[str] = set()
    while queue:
        fqcn, spec, dependency = queue.pop(0)
        key = f"{fqcn} {spec}"
        if key in done:
            continue
        done.add(key)
        try:
            versions = server.versions(fqcn)
        except urllib.error.HTTPError as e:
            warnings.append(f"{fqcn}: {'not found' if e.code == 404 else f'the server answered {e.code}'}")
            log(f"{fqcn}: {'not found' if e.code == 404 else e.code}")
            continue
        chosen = select(versions, spec, src)
        if dependency:
            # A dependency: its highest fitting version, unless the Library has one that fits already.
            if any(meets(v, spec) for v in have.get(fqcn, ())):
                continue
            chosen = chosen[:1]
        new = [v for v in chosen if v not in have.get(fqcn, set())]
        log(f"{fqcn}: {len(chosen)} versions match, {len(new)} new")
        for version, got in zip(new, pool.map(lambda v, f=fqcn: fetch(server, src, out, f, v), new), strict=True):
            if isinstance(got, str):
                if got:
                    warnings.append(f"{fqcn} {version}: {got}"[:500])
                    log(f"  {version}: failed ({got})")
                continue
            downloads.append(got)
            have.setdefault(fqcn, set()).add(version)
            log(f"  {version}: downloaded ({got['size'] // 1024} KiB)")
            if src.get("dependencies", True):
                for dep, dep_range in (got["manifest"].get("dependencies") or {}).items():
                    if isinstance(dep, str) and dep.count(".") == 1:
                        queue.append((dep, str(dep_range), True))
    (out / "sync.json").write_text(json.dumps({"versions": downloads, "warnings": warnings[:50]}))
    log(f"{len(downloads)} new versions downloaded")
    return 0


if __name__ == "__main__":
    sys.exit(main())
