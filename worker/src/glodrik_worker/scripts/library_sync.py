# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A remote source's sync for the Library (docs: design/library.md#remote-sources-and-syncing), run in the
management EE with network by playbooks/library.yml:

    python3 library_sync.py <source.json> <out dir> [threads] [batch.json]

source.json is the spec's source (url, token, auth_url, collections, roles, filters), "have" and "have_roles"
(what the Library has), "synced" and "synced_roles" (what this source brought, {name: {version:
requires_ansible}}) and "avatars" (the icons of the namespaces a sync may set: {namespace: SHA-256 or null}). It
talks to the server's Galaxy API as ansible-galaxy does: for collections v3 (discovery, a namespace's collections,
a collection's versions, a version's details, the download), for roles v1 (a role by namespace and name, a
namespace's roles, a role's versions with their download URL, or GitHub's archive of the tag as ansible-galaxy
falls back to).

Without batch.json it plans: what matches the filters and isn't in the Library yet, with dependencies (each
dependency's highest version that fits its range; of a role: its newest), threads versions' details at once
(default 4). <out dir>/sync.json lists the versions to download ({kind, name, version, url, expect (the server's
SHA-256, if it gives one), size (the server's, else 0), file, manifest}), what this source brought that the
filters no longer pick ("remove": [{kind, name, version}]; only of the source's own entries the server answered
for, and only versions the server still lists), the namespaces' icons that changed ("avatars": [{namespace,
sha256, size, file}], by the server's v3 namespaces, at most 512 KB, downloaded into <out dir>/files/) and
warnings. With batch.json (some of those versions) it downloads them into <out dir>/files/, threads at once, each
checked against the server's SHA-256, and lists them in <out dir>/fetch.json ({versions: the entries with sha256
and size, warnings}). The worker downloads and imports batch after batch, so the job's tmpfs holds one batch at a
time (library.py). The proxy comes from the environment, the CA bundle from SSL_CERT_FILE; the token never
appears in the output and goes only to the server itself.

A git source (kind "git") names roles ({name, path}: a role, or a namespace for each role in a directory). Its
versions are the repository's tags (git ls-remote; git_mode "tags": those the filters pick, or git_tag alone),
each one every role's, or a branch's head (git_mode "branch": 0.0.0+<date>.<time>.<commit>, UTC). Each version
to look at is fetched alone and each role at it packed with git archive, in a directory named after the role.
"seen" in sync.json is what each version has ({version: {commit, roles}}), handed back as git_seen: a version
seen whose roles the Library has isn't fetched again. git connects with the environment the worker set up
(askpass, ssh, proxy and CAs through GIT_CONFIG_*).
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import ssl
import subprocess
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


class SameHostAuth(urllib.request.HTTPRedirectHandler):
    """Redirects keep the token only on the same host: urllib passes every header on, and a server's download
    redirects to its storage (Automation Hub to S3, whose pre-signed URL refuses a second login with 400)."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):
        new = super().redirect_request(req, fp, code, msg, headers, newurl)
        if new is not None and urllib.parse.urlsplit(newurl).netloc != urllib.parse.urlsplit(req.full_url).netloc:
            new.remove_header("Authorization")
        return new


class Server:
    def __init__(self, src: dict) -> None:
        self.url = src["url"] if src["url"].endswith("/") else src["url"] + "/"
        self.token, self.auth_url = src.get("token"), src.get("auth_url")
        self.ctx = ssl.create_default_context(cafile=os.environ.get("SSL_CERT_FILE") or None)
        if src.get("skip_tls_verify"):
            self.ctx.check_hostname = False
            self.ctx.verify_mode = ssl.CERT_NONE
        self.opener = urllib.request.build_opener(urllib.request.HTTPSHandler(context=self.ctx), SameHostAuth())
        self.bearer: str | None = None
        self.bearer_lock = threading.Lock()
        self.api = ""
        self.v1 = ""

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
            with self.opener.open(req, timeout=TIMEOUT) as r:
                self.bearer = json.loads(r.read())["access_token"]

    def get(self, url: str, raw: bool = False, elsewhere: bool = False):
        """elsewhere: the URL may be on another server (a role's archive on GitHub), which doesn't get the token."""
        url = urllib.parse.urljoin(self.url, url)
        same = urllib.parse.urlsplit(url).netloc == urllib.parse.urlsplit(self.url).netloc
        for attempt in range(4):
            auth = self._auth() if same or not elsewhere else {}
            req = urllib.request.Request(  # noqa: S310
                url, headers={"Accept": "application/json", "User-Agent": "Glodrik-Library", **auth}
            )
            try:
                r = self.opener.open(req, timeout=TIMEOUT)
                return r if raw else json.loads(r.read())
            except urllib.error.HTTPError as e:
                if e.code in (429, 502, 503, 504) and attempt < 3:
                    time.sleep(2 * (attempt + 1))
                    continue
                raise
        raise RuntimeError("unreachable")

    def discover(self, need: tuple[str, ...] = ("v3",)) -> None:
        """The API's root and its v3 (collections) and v1 (roles) paths; need: those that must be there."""
        for candidate in (self.url, urllib.parse.urljoin(self.url, "api/")):
            try:
                data = self.get(candidate)
            except (urllib.error.HTTPError, ValueError):
                continue
            versions = data.get("available_versions") if isinstance(data, dict) else None
            if isinstance(versions, dict) and any(v in versions for v in ("v1", "v3")):
                missing = [v for v in need if v not in versions]
                if missing:
                    what = {"v1": "v1 API (roles)", "v3": "v3 API (collections)"}
                    raise SystemExit(f"The Galaxy server has no {' and no '.join(what[v] for v in missing)}")
                self.url = candidate
                self.api = urllib.parse.urljoin(candidate, versions["v3"]) if "v3" in versions else ""
                self.v1 = urllib.parse.urljoin(candidate, versions["v1"]) if "v1" in versions else ""
                return
        raise SystemExit(f"Not a Galaxy server: {self.url}")

    def pages(self, url: str):
        for _ in range(MAX_PAGES):
            data = self.get(url)
            yield from data.get("data") or data.get("results") or []
            nxt = (data.get("links") or {}).get("next") or data.get("next_link") or data.get("next")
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

    def role(self, fqrn: str) -> dict | None:
        """A role by namespace and name, as ansible-galaxy looks it up."""
        ns, name = fqrn.rsplit(".", 1)
        q = urllib.parse.urlencode({"owner__username": ns, "name": name})
        found = self.get(urllib.parse.urljoin(self.v1, f"roles/?{q}"))
        results = (found.get("results") or []) if isinstance(found, dict) else []
        return results[0] if results else None

    def roles_of(self, namespace: str) -> list[str]:
        q = urllib.parse.urlencode({"owner__username": namespace, "page_size": 100})
        out = set()
        for r in self.pages(urllib.parse.urljoin(self.v1, f"roles/?{q}")):
            ns = ((r.get("summary_fields") or {}).get("namespace") or {}).get("name") or r.get("namespace")
            if isinstance(r.get("name"), str) and (ns is None or str(ns) == namespace):
                out.add(f"{namespace}.{r['name']}")
        return sorted(out)

    def role_versions(self, role: dict) -> list[dict]:
        return list(self.pages(urllib.parse.urljoin(self.v1, f"roles/{role['id']}/versions/?page_size=100")))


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


def download(server: Server, detail: dict, dest: Path, elsewhere: bool = False) -> tuple[str, int]:
    want = (detail.get("artifact") or {}).get("sha256")
    h, size = hashlib.sha256(), 0
    with server.get(detail["download_url"], raw=True, elsewhere=elsewhere) as r, dest.open("wb") as f:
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


def plan(server: Server, src: dict, fqcn: str, version: str) -> dict | str:
    """A version's details: its entry for sync.json, to download later (fetch), or why not ("" when its
    requires_ansible doesn't fit, which isn't a warning)."""
    try:
        detail = server.version(fqcn, version)
        if not fits_ansible(detail.get("requires_ansible"), src.get("ansible_version")):
            log(f"  {version}: requires_ansible {detail.get('requires_ansible')} doesn't fit")
            return ""
        url = urllib.parse.urljoin(server.url, detail["download_url"])
    except (urllib.error.URLError, ValueError, KeyError, OSError) as e:
        return str(e) or type(e).__name__
    meta = detail.get("metadata") or {}
    artifact = detail.get("artifact") or {}
    return {
        "name": fqcn,
        "version": version,
        "url": url,
        "expect": artifact.get("sha256"),
        "size": int(artifact.get("size") or 0),
        "file": f"{fqcn.replace('.', '-')}-{version}.tar.gz",
        "manifest": {k: meta.get(k) for k in meta if k != "contents"},
    }


def fetch(server: Server, out: Path, entry: dict) -> dict | str:
    """A planned version's download: its entry with the file's SHA-256 and size, or why not. A role's archive may
    be on another server (GitHub), which doesn't get the token."""
    dest = out / "files" / entry["file"]
    try:
        sha, size = download(
            server,
            {"download_url": entry["url"], "artifact": {"sha256": entry.get("expect")}},
            dest,
            elsewhere=entry.get("kind") == "role",
        )
    except (urllib.error.URLError, ValueError, KeyError, OSError) as e:
        dest.unlink(missing_ok=True)
        return str(e) or type(e).__name__
    return {**{k: v for k, v in entry.items() if k not in ("url", "expect")}, "sha256": sha, "size": size}


ROLE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")


MAX_AVATAR = 512 * 1024


def fetch_avatars(server: Server, src: dict, out: Path, namespaces: set[str], warnings: list[str]) -> list[dict]:
    """The icons of the namespaces the sync touched that it may set (src["avatars"]) and that changed on the
    server (by its avatar_sha256, else by the download's)."""
    known = src.get("avatars") or {}
    found: list[dict] = []
    wanted = sorted(n for n in namespaces if n in known)
    if not wanted or not server.api:
        return found
    for ns in wanted:
        try:
            url = urllib.parse.urljoin(server.api, f"namespaces/?name={urllib.parse.quote(ns)}")
            data = [d for d in server.pages(url) if isinstance(d, dict) and d.get("name") == ns]
        except (urllib.error.URLError, ValueError) as e:
            log(f"namespace {ns}: {e}")
            continue
        if not data or not data[0].get("avatar_url"):
            continue
        if data[0].get("avatar_sha256") and data[0]["avatar_sha256"] == known[ns]:
            continue
        dest = out / "files" / f"avatar-{ns}"
        try:
            h, size = hashlib.sha256(), 0
            with server.get(str(data[0]["avatar_url"]), raw=True, elsewhere=True) as r, dest.open("wb") as f:
                while chunk := r.read(64 * 1024):
                    size += len(chunk)
                    if size > MAX_AVATAR:
                        raise ValueError("larger than 512 KB")
                    h.update(chunk)
                    f.write(chunk)
        except (urllib.error.URLError, ValueError, OSError) as e:
            dest.unlink(missing_ok=True)
            warnings.append(f"namespace {ns}'s icon: {e}"[:500])
            continue
        if h.hexdigest() == known[ns]:
            dest.unlink()
            continue
        found.append({"namespace": ns, "sha256": h.hexdigest(), "size": size, "file": dest.name})
        log(f"namespace {ns}: new icon ({size // 1024} KiB)")
    return found


def loose_key(version: str) -> tuple:
    """A role's versions in ansible-galaxy's order (as the API's library_store.loose_key)."""
    parts = re.findall(r"\d+|[A-Za-z]+", version.removeprefix("v").removeprefix("V"))
    return tuple((1, int(p), "") if p.isdigit() else (0, 0, p.lower()) for p in parts)


def select_roles(versions: list[dict], wanted: str | None, src: dict) -> list[str]:
    """A role's versions to have, newest first: the one named, or all by the version pattern and the latest
    count."""
    names = [str(v.get("name") or "") for v in versions]
    names = [n for n in names if ROLE_VERSION_RE.match(n)]
    if wanted:
        return [n for n in names if n == wanted]
    regex = re.compile(src["version_regex"]) if src.get("version_regex") else None
    out = sorted((n for n in names if regex is None or regex.search(n)), key=loose_key, reverse=True)
    return out[: src["latest_count"]] if src.get("latest_count") else out


def role_dependencies(role: dict) -> list[str]:
    """A role's dependencies as the server lists them: names with a namespace (ns.role)."""
    out = []
    for d in (role.get("summary_fields") or {}).get("dependencies") or []:
        name = d if isinstance(d, str) else (d.get("name") or d.get("role") if isinstance(d, dict) else None)
        if isinstance(name, str) and name.count(".") == 1:
            out.append(name)
    return out


def plan_role(fqrn: str, role: dict, version: dict) -> dict | str:
    """A role version's entry for sync.json, to download later (fetch): its download_url, else GitHub's archive
    of the tag; or why not."""
    name = str(version.get("name"))
    url = version.get("download_url")
    if not url and role.get("github_user") and role.get("github_repo"):
        url = f"https://github.com/{role['github_user']}/{role['github_repo']}/archive/{name}.tar.gz"
    if not url:
        return "the server names no download"
    return {
        "kind": "role",
        "name": fqrn,
        "version": name,
        "url": str(url),
        "expect": None,
        "size": 0,
        "file": f"role-{fqrn}-{name}.tar.gz",
        "manifest": {"description": str(role.get("description") or "")[:2000]},
    }


def sync_roles(server: Server, src: dict, warnings: list[str], remove: list[dict]) -> list[dict]:
    have = {k: set(v) for k, v in (src.get("have_roles") or {}).items()}
    keep: dict[str, set[str]] = {}
    listed: dict[str, set[str]] = {}
    downloads: list[dict] = []
    queue: list[tuple[str, str | None, bool]] = []  # (ns.role, version, dependency)
    for entry in src.get("roles") or []:
        name = entry["name"]
        if "." in name:
            queue.append((name, entry.get("version"), False))
            continue
        try:
            found = server.roles_of(name)
        except urllib.error.HTTPError as e:
            warnings.append(f"{name}: the server answered {e.code}")
            continue
        log(f"{name}: {len(found)} roles")
        queue.extend((fqrn, entry.get("version"), False) for fqrn in found)
    done: set[str] = set()
    while queue:
        fqrn, wanted, dependency = queue.pop(0)
        if dependency and have.get(fqrn):
            keep.setdefault(fqrn, set()).update(have[fqrn])
            continue
        if f"{fqrn} {wanted}" in done:
            continue
        done.add(f"{fqrn} {wanted}")
        try:
            role = server.role(fqrn)
            versions = server.role_versions(role) if role is not None else []
        except urllib.error.HTTPError as e:
            warnings.append(f"role {fqrn}: the server answered {e.code}")
            log(f"role {fqrn}: {e.code}")
            continue
        if role is None:
            warnings.append(f"role {fqrn}: not found")
            log(f"role {fqrn}: not found")
            continue
        chosen = select_roles(versions, wanted, src)
        if dependency:
            chosen = chosen[:1]
        keep.setdefault(fqrn, set()).update(chosen)
        if not dependency:
            listed.setdefault(fqrn, set()).update(str(v.get("name")) for v in versions)
        if wanted and not chosen:
            warnings.append(f"role {fqrn} {wanted}: no such version")
        new = [v for v in chosen if v not in have.get(fqrn, set())]
        log(f"role {fqrn}: {len(chosen)} versions match, {len(new)} new")
        by_name = {str(v.get("name")): v for v in versions}
        for version in new:
            got = plan_role(fqrn, role, by_name[version])
            if isinstance(got, str):
                warnings.append(f"role {fqrn} {version}: {got}"[:500])
                log(f"  {version}: failed ({got})")
                continue
            downloads.append(got)
            have.setdefault(fqrn, set()).add(version)
            log(f"  {version}: new")
        if new and src.get("dependencies", True):
            queue.extend((dep, None, True) for dep in role_dependencies(role))
    remove.extend(unpicked("role", src.get("synced_roles"), listed, keep, None))
    return downloads


class GitError(Exception):
    """git failed: its last line of error output."""


def git(*args: str, cwd: Path | None = None) -> str:
    r = subprocess.run(["git", *args], cwd=cwd, capture_output=True, text=True, timeout=600, check=False)
    if r.returncode != 0:
        lines = [x for x in (r.stderr or r.stdout).strip().splitlines() if x.strip()]
        raise GitError(lines[-1] if lines else f"git {args[0]} failed")
    return r.stdout


ROLE_META = ("main.yml", "main.yaml")  # a directory with meta/main.yml is a role, as ansible-galaxy has it
ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
BRANCH_VERSION_RE = re.compile(r"^0\.0\.0\+\d{8}\.\d{6}\.[0-9a-f]{7}$")


def git_refs(url: str, pattern: str | None = None, tags: bool = False) -> dict[str, str]:
    """The repository's refs, {name: commit}: tags (without annotated tags' peeled entries), or those matching a
    pattern (HEAD: the default branch's head)."""
    opts = ["--tags", "--refs"] if tags else []
    refs = {}
    for line in git("ls-remote", *opts, url, *([pattern] if pattern else [])).splitlines():
        commit, _, ref = line.partition("\t")
        refs[ref] = commit
    return refs


def git_tags(url: str) -> list[str]:
    return [r.removeprefix("refs/tags/") for r in git_refs(url, tags=True) if r.startswith("refs/tags/")]


def branch_version(when: int, commit: str) -> str:
    """A branch commit's version: its date and time (UTC) keep the versions in order, the commit tells which."""
    stamp = time.strftime("%Y%m%d.%H%M%S", time.gmtime(when))
    return f"0.0.0+{stamp}.{commit[:7]}"


class Checkout:
    """One ref of the repository, fetched alone (depth 1) into a directory of its own."""

    def __init__(self, url: str, ref: str, out: Path) -> None:
        self.work = out / "git" / hashlib.sha256(ref.encode()).hexdigest()[:16]
        self.work.mkdir(parents=True)
        git("init", "--quiet", cwd=self.work)
        git("fetch", "--quiet", "--depth", "1", "--no-tags", url, f"{ref}:refs/glodrik/at", cwd=self.work)
        self.commit = git("rev-parse", "refs/glodrik/at^{commit}", cwd=self.work).strip()

    def when(self) -> int:
        return int(git("show", "-s", "--format=%ct", self.commit, cwd=self.work).strip())

    def _tree(self, path: str) -> str:
        return f"{self.commit}:{path}" if path else self.commit

    def entries(self, path: str, dirs: bool = False) -> list[str]:
        try:
            listed = git("ls-tree", *(["-d"] if dirs else []), "--name-only", self._tree(path), cwd=self.work)
        except GitError:
            return []
        return listed.splitlines()

    def is_role(self, path: str) -> bool:
        return any(e in ROLE_META for e in self.entries(f"{path}/meta" if path else "meta"))

    def roles(self, wanted: list[dict], warnings: list[str], at: str) -> dict[str, str]:
        """The roles this ref has of those wanted, {ns.name: path}: a role in its path, else roles/<name> or the
        repository's top; a namespace's in each directory of its path (else roles/) that is a role."""
        found: dict[str, str] = {}
        for e in wanted:
            name, path = e["name"], e.get("path")
            if "." in name:
                role = name.split(".", 1)[1]
                where = [path] if path else [f"roles/{role}", ""]
                hit = next((p for p in where if self.is_role(p)), None)
                if hit is not None:
                    found.setdefault(name, hit)
                else:
                    log(f"  {at}: no role {name} ({path or f'roles/{role} or the top'})")
                continue
            base = path or "roles"
            for d in self.entries(base, dirs=True):
                if not self.is_role(f"{base}/{d}"):
                    continue
                if not ROLE_NAME_RE.match(d):
                    warnings.append(f"{at}: {base}/{d} isn't a valid role name")
                    continue
                found.setdefault(f"{name}.{d}", f"{base}/{d}")
        return found

    def pack(self, fqrn: str, path: str, version: str, out: Path) -> dict:
        """The role as a tarball with one top directory, the role's name: its entry for sync.json."""
        dest = out / "files" / f"role-{fqrn}-{version.replace('/', '_')}.tar.gz"
        role = fqrn.split(".", 1)[1]
        git("archive", "--format=tar.gz", f"--prefix={role}/", "-o", str(dest), self._tree(path), cwd=self.work)
        digest = hashlib.sha256()
        with dest.open("rb") as f:
            while chunk := f.read(1024 * 1024):
                digest.update(chunk)
        return {
            "kind": "role",
            "name": fqrn,
            "version": version,
            "sha256": digest.hexdigest(),
            "size": dest.stat().st_size,
            "file": dest.name,
            "manifest": {"description": ""},
        }

    def close(self) -> None:
        shutil.rmtree(self.work, ignore_errors=True)


def fetch_ref(src: dict, ref: str, version: str | None, have: dict, out: Path) -> tuple[dict, list[dict], list[str]]:
    """One tag's or the branch head's roles: what it has ({commit, roles}, its version for a branch) and the
    tarballs of those the Library lacks. version None: the branch's, from the commit's time."""
    warnings: list[str] = []
    try:
        at = Checkout(src["url"], ref, out)
    except (GitError, OSError, subprocess.TimeoutExpired) as e:
        return {}, [], [f"{version or ref}: {e or type(e).__name__}"[:500]]
    try:
        version = version or branch_version(at.when(), at.commit)
        found = at.roles(src["roles"], warnings, version)
        if not found:
            log(f"  {version}: none of the roles is there")
        downloads = []
        for fqrn, path in sorted(found.items()):
            if version in have.get(fqrn, ()):
                continue
            try:
                downloads.append(at.pack(fqrn, path, version, out))
            except (GitError, OSError, subprocess.TimeoutExpired) as e:
                warnings.append(f"role {fqrn} {version}: {e or type(e).__name__}"[:500])
        return {"version": version, "commit": at.commit, "roles": sorted(found)}, downloads, warnings
    except (GitError, OSError, subprocess.TimeoutExpired) as e:
        return {}, [], [f"{version or ref}: {e or type(e).__name__}"[:500]]
    finally:
        at.close()


def ours(name: str, wanted: list[dict]) -> bool:
    """Is a role one the source names: itself, or in a namespace it names."""
    return any(e["name"] == name or e["name"] == name.split(".")[0] for e in wanted)


def sync_git(
    src: dict, out: Path, pool: ThreadPoolExecutor, warnings: list[str], remove: list[dict]
) -> tuple[list[dict], dict]:
    """A git source's roles: each version (a tag the filters pick, or the one named; or the branch's head) whose
    roles the Library lacks is fetched alone, and each role at it packed. A version the last sync saw, whose
    roles the Library has, isn't fetched again. Returns the downloads and what each version has (git_seen)."""
    have = {k: set(v) for k, v in (src.get("have_roles") or {}).items()}
    seen_before: dict = src.get("git_seen") or {}
    wanted = src["roles"]
    synced = {k: v for k, v in (src.get("synced_roles") or {}).items() if ours(k, wanted)}

    def missing(found: list[dict]) -> None:
        """A role named that none of the versions looked at has: a warning, once."""
        if not found:
            return
        there = {r for f in found for r in f["roles"]}
        for e in wanted:
            name = e["name"]
            if "." in name and name not in there:
                where = e.get("path") or f"roles/{name.split('.', 1)[1]} or the top"
                warnings.append(f"role {name}: not in {where} (a role has meta/main.yml)")
            elif "." not in name and not any(r.startswith(f"{name}.") for r in there):
                warnings.append(f"{name}: no roles in {e.get('path') or 'roles'}/ (a role has meta/main.yml)")

    def done(version: str) -> bool:
        at = seen_before.get(version)
        return at is not None and all(version in have.get(r, ()) for r in at["roles"])

    if src.get("git_mode") == "branch":
        ref = f"refs/heads/{src['git_branch']}" if src.get("git_branch") else "HEAD"
        head = git_refs(src["url"], ref).get(ref)
        if head is None:
            raise GitError(f"no branch {src['git_branch']}" if src.get("git_branch") else "no default branch")
        log(f"{src.get('git_branch') or 'the default branch'}: at {head[:12]}")
        known = next((v for v, at in seen_before.items() if at.get("commit") == head), None)
        if known is not None and done(known):
            seen = {known: seen_before[known]}
            log(f"{known}: nothing new")
            downloads: list[dict] = []
        else:
            got, downloads, errors = fetch_ref(src, ref, None, have, out)
            warnings.extend(errors)
            missing([got] if got else [])
            seen = {got.pop("version"): got} if got else {}
            for d in downloads:
                log(f"  role {d['name']} {d['version']}: packed ({d['size'] // 1024} KiB)")
        # The newest by the latest filter; tags this source brought earlier aren't the branch's.
        for name, versions in synced.items():
            mine = sorted((v for v in versions if BRANCH_VERSION_RE.match(v)), key=loose_key, reverse=True)
            mine = sorted({*mine, *seen}, key=loose_key, reverse=True)
            keep = set(mine[: src["latest_count"]] if src.get("latest_count") else mine)
            remove.extend(unpicked("role", {name: versions}, {name: set(mine)}, {name: keep}, None))
        return downloads, seen

    tags = git_tags(src["url"])
    log(f"{len(tags)} tags")
    wanted_tag = src.get("git_tag")
    chosen = select_roles(
        [{"name": t} for t in tags if wanted_tag or src.get("prereleases") or not prerelease(t.removeprefix("v"))],
        wanted_tag,
        src,
    )
    if wanted_tag and not chosen:
        warnings.append(f"tag {wanted_tag}: no such tag")
    new = [t for t in chosen if not done(t)]
    log(f"{len(chosen)} tags match, {len(new)} to look at")
    seen = {t: seen_before[t] for t in chosen if t in seen_before and t not in new}
    downloads = []
    looked: list[dict] = []
    for tag, (got, packed, errors) in zip(
        new, pool.map(lambda t: fetch_ref(src, f"refs/tags/{t}", t, have, out), new), strict=True
    ):
        warnings.extend(errors)
        if got:
            got.pop("version")
            seen[tag] = got
            looked.append(got)
            log(f"  {tag}: commit {got['commit'][:12]}, {len(got['roles'])} roles, {len(packed)} new")
        downloads.extend(packed)
    missing(looked)
    remove.extend(unpicked("role", synced, {n: set(tags) for n in synced}, {n: set(chosen) for n in synced}, None))
    return downloads, seen


def unpicked(kind: str, synced: dict | None, listed: dict, keep: dict, ansible: str | None) -> list[dict]:
    """What this source brought that the server still lists but the filters no longer pick, or whose
    requires_ansible no longer fits."""
    out = []
    for name, versions in (synced or {}).items():
        for version, requires in versions.items():
            if version not in listed.get(name, ()):
                continue
            if version not in keep.get(name, ()) or not fits_ansible(requires, ansible):
                out.append({"kind": kind, "name": name, "version": version})
                log(f"{kind} {name} {version}: no longer picked")
    return out


def main() -> int:
    src = json.loads(Path(sys.argv[1]).read_text())
    out = Path(sys.argv[2])
    threads = max(1, int(sys.argv[3])) if len(sys.argv) > 3 else 4
    batch = sys.argv[4] if len(sys.argv) > 4 else ""
    with ThreadPoolExecutor(max_workers=threads) as pool:
        if batch:
            return fetch_batch(src, out, json.loads(Path(batch).read_text()), pool)
        return sync(src, out, pool)


def sync(src: dict, out: Path, pool: ThreadPoolExecutor) -> int:
    (out / "files").mkdir(exist_ok=True)
    warnings: list[str] = []
    remove: list[dict] = []
    if src.get("kind") == "git":
        try:
            downloads, seen = sync_git(src, out, pool, warnings, remove)
        except (GitError, subprocess.TimeoutExpired) as e:
            log(f"Failed: {e}")
            return 1
        for w in warnings:
            log(f"  {w}")
        (out / "sync.json").write_text(
            json.dumps(
                {"versions": downloads, "remove": remove, "avatars": [], "warnings": warnings[:50], "seen": seen}
            )
        )
        log(f"{len(downloads)} new versions downloaded, {len(remove)} no longer picked")
        return 0
    have = {k: set(v) for k, v in (src.get("have") or {}).items()}
    server = Server(src)
    server.discover(tuple(v for v, what in (("v3", "collections"), ("v1", "roles")) if src.get(what)) or ("v3",))
    log(f"Galaxy API at {server.url}")
    downloads = []
    misfit = {  # what this source brought whose requires_ansible no longer fits
        (name, v)
        for name, versions in (src.get("synced") or {}).items()
        for v, requires in versions.items()
        if not fits_ansible(requires, src.get("ansible_version"))
    }
    keep: dict[str, set[str]] = {}
    listed: dict[str, set[str]] = {}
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
        if not dependency:
            listed.setdefault(fqcn, set()).update(str(v.get("version")) for v in versions)
        chosen = select(versions, spec, src)
        if dependency:
            # A dependency: its highest fitting version, unless the Library has one that fits already.
            fitting = {v for v in have.get(fqcn, ()) if meets(v, spec) and (fqcn, v) not in misfit}
            if fitting:
                keep.setdefault(fqcn, set()).update(fitting)
                continue
            chosen = chosen[:1]
        keep.setdefault(fqcn, set()).update(chosen)
        new = [v for v in chosen if v not in have.get(fqcn, set())]
        log(f"{fqcn}: {len(chosen)} versions match, {len(new)} new")
        for version, got in zip(new, pool.map(lambda v, f=fqcn: plan(server, src, f, v), new), strict=True):
            if isinstance(got, str):
                if got:
                    warnings.append(f"{fqcn} {version}: {got}"[:500])
                    log(f"  {version}: failed ({got})")
                continue
            downloads.append(got)
            have.setdefault(fqcn, set()).add(version)
            log(f"  {version}: new")
            if src.get("dependencies", True):
                for dep, dep_range in (got["manifest"].get("dependencies") or {}).items():
                    if isinstance(dep, str) and dep.count(".") == 1:
                        queue.append((dep, str(dep_range), True))
    remove.extend(unpicked("collection", src.get("synced"), listed, keep, src.get("ansible_version")))
    if src.get("roles"):
        downloads.extend(sync_roles(server, src, warnings, remove))
    touched = {n.split(".")[0] for n in keep} | {d["name"].split(".")[0] for d in downloads}
    avatars = fetch_avatars(server, src, out, touched | set(src.get("avatars") or {}), warnings)
    (out / "sync.json").write_text(
        json.dumps({"versions": downloads, "remove": remove, "avatars": avatars, "warnings": warnings[:50]})
    )
    log(f"{len(downloads)} new versions, {len(remove)} no longer picked")
    return 0


def fetch_batch(src: dict, out: Path, batch: list[dict], pool: ThreadPoolExecutor) -> int:
    """Downloads a batch of the planned versions into <out dir>/files/ and lists them in <out dir>/fetch.json
    ({versions, warnings}); one that fails is a warning."""
    (out / "files").mkdir(exist_ok=True)
    server = Server(src)
    versions: list[dict] = []
    warnings: list[str] = []
    for entry, got in zip(batch, pool.map(lambda e: fetch(server, out, e), batch), strict=True):
        what = f"{'role ' if entry.get('kind') == 'role' else ''}{entry['name']} {entry['version']}"
        if isinstance(got, str):
            warnings.append(f"{what}: {got}"[:500])
            log(f"{what}: failed ({got})")
            continue
        versions.append(got)
        log(f"{what}: downloaded ({got['size'] // 1024} KiB)")
    (out / "fetch.json").write_text(json.dumps({"versions": versions, "warnings": warnings}))
    return 0


if __name__ == "__main__":
    sys.exit(main())
