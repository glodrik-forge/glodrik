# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The Library's storage (docs: design/library.md#storage): collection tarballs in GLODRIK_LIBRARY_DIR or an
S3-compatible bucket, named by their SHA-256, so the same file is stored once. Everything else is in PostgreSQL.

Also what the API reads of a tarball itself, without running anything of it: MANIFEST.json, for the namespace,
name and version a publication claims; of a role only that it is one (meta/main.yml). The import job (worker:
library.py) checks the rest in a container. A collection's versions are semantic versions, as Galaxy has them;
semver_key orders them. A role's are its tags (1.2.0, v1.2, 2024.01), ordered as ansible-galaxy orders them
(loose_key); version_key picks by kind.
"""

from __future__ import annotations

import gzip
import hashlib
import json
import os
import re
import tarfile
import uuid
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

GALAXY_NAME_RE = re.compile(r"^[a-z][a-z0-9_]{1,63}$")  # as schemas.GALAXY_NAME_RE
SEMVER_RE = re.compile(
    r"^(0|[1-9]\d*)\.(0|[1-9]\d*)\.(0|[1-9]\d*)"
    r"(?:-((?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*)(?:\.(?:0|[1-9]\d*|\d*[a-zA-Z-][0-9a-zA-Z-]*))*))?"
    r"(?:\+([0-9a-zA-Z-]+(?:\.[0-9a-zA-Z-]+)*))?$"
)
# A role's namespace and name: Galaxy's roles also have capitals and hyphens (linux-system-roles.network).
ROLE_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,63}$")
ROLE_VERSION_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._+-]{0,127}$")
MAX_MANIFEST = 1024 * 1024
CHUNK = 1024 * 1024


class StoreError(Exception):
    """Why a tarball isn't taken: shown to whoever published it."""


def semver_key(version: str) -> tuple:
    """Orders semantic versions: 1.0.0-rc.1 < 1.0.0 < 1.0.1 < 1.10.0; build metadata doesn't count."""
    found = SEMVER_RE.match(version)
    if found is None:
        return (-1, -1, -1, 0, ())
    major, minor, patch, pre = int(found[1]), int(found[2]), int(found[3]), found[4]
    if pre is None:
        return (major, minor, patch, 1, ())
    parts = tuple((0, int(p), "") if p.isdigit() else (1, 0, p) for p in pre.split("."))
    return (major, minor, patch, 0, parts)


def loose_key(version: str) -> tuple:
    """Orders a role's versions about as ansible-galaxy does (LooseVersion), a leading v ignored: numbers by
    value, so 2.0 > v1.10.3 > 1.9; letters before numbers."""
    parts = re.findall(r"\d+|[A-Za-z]+", version.removeprefix("v").removeprefix("V"))
    return tuple((1, int(p), "") if p.isdigit() else (0, 0, p.lower()) for p in parts)


def version_key(kind: str, version: str) -> tuple:
    return loose_key(version) if kind == "role" else semver_key(version)


def prerelease(version: str) -> bool:
    found = SEMVER_RE.match(version)
    return found is not None and found[4] is not None


def highest(versions: Iterable[str], prereleases: bool = False, kind: str = "collection") -> str | None:
    """The highest version; of a collection a pre-release only if there's nothing else (or prereleases)."""
    found = list(versions)
    stable = [v for v in found if kind == "role" or not prerelease(v)]
    pool = found if prereleases or not stable else stable
    return max(pool, key=lambda v: version_key(kind, v)) if pool else None


@dataclass
class Manifest:
    namespace: str
    name: str
    version: str
    info: dict  # MANIFEST.json's collection_info

    @property
    def fqcn(self) -> str:
        return f"{self.namespace}.{self.name}"

    @property
    def filename(self) -> str:
        return f"{self.namespace}-{self.name}-{self.version}.tar.gz"


def read_manifest(path: Path) -> Manifest:
    """The collection_info of the tarball's MANIFEST.json, checked enough to file it: names and a version."""
    try:
        with tarfile.open(path, mode="r:gz") as tar:
            member = None
            for m in tar:
                if m.name.removeprefix("./") == "MANIFEST.json":
                    member = m
                    break
            if member is None or not member.isfile():
                raise StoreError("Not a collection: MANIFEST.json is missing (build it with ansible-galaxy)")
            if member.size > MAX_MANIFEST:
                raise StoreError("MANIFEST.json is too large")
            f = tar.extractfile(member)
            data = json.loads(f.read() if f else b"")
    except (tarfile.TarError, OSError, EOFError) as e:
        raise StoreError(f"Not a tar.gz file: {e}") from None
    except ValueError:
        raise StoreError("MANIFEST.json isn't JSON") from None
    info = data.get("collection_info") if isinstance(data, dict) else None
    if not isinstance(info, dict):
        raise StoreError("MANIFEST.json has no collection_info")
    namespace, name, version = info.get("namespace"), info.get("name"), info.get("version")
    for what, value in (("namespace", namespace), ("name", name)):
        if not isinstance(value, str) or not GALAXY_NAME_RE.match(value):
            raise StoreError(f"Invalid collection {what} {value!r}")
    if not isinstance(version, str) or len(version) > 128 or not SEMVER_RE.match(version):
        raise StoreError(f"Invalid version {version!r}: a semantic version like 1.2.0")
    deps = info.get("dependencies") or {}
    if not isinstance(deps, dict) or not all(isinstance(k, str) and isinstance(v, str) for k, v in deps.items()):
        raise StoreError("Invalid dependencies in MANIFEST.json")
    return Manifest(str(namespace), str(name), version, info)


def check_role(path: Path) -> None:
    """That the tarball holds a role: a meta/main.yml at its top or in its one top directory (as git archive and
    GitHub's tarballs have it), as ansible-galaxy role install looks for it."""
    try:
        with tarfile.open(path, mode="r:gz") as tar:
            for member in tar:
                parts = member.name.removeprefix("./").split("/")
                if parts[-2:] in (["meta", "main.yml"], ["meta", "main.yaml"]) and len(parts) <= 3 and member.isfile():
                    return
    except (tarfile.TarError, OSError, EOFError) as e:
        raise StoreError(f"Not a tar.gz file: {e}") from None
    raise StoreError("Not a role: meta/main.yml is missing")


def drop_ansible_dirs(path: Path) -> tuple[str, int] | None:
    """Takes the .ansible directories (ansible's and ansible-lint's local cache, with links to absolute paths)
    out of a role's tarball: the file is written again without them, reproducibly (the same upload gives the same
    file), and its new (SHA-256, size) returned; None if it has none."""
    try:
        with tarfile.open(path, mode="r:gz") as tar:
            members = tar.getmembers()
            keep = [m for m in members if ".ansible" not in m.name.removeprefix("./").split("/")]
            if len(keep) == len(members):
                return None
            tmp = path.with_name(f"{uuid.uuid4()}.tar.gz")
            try:
                with tmp.open("xb") as raw, gzip.GzipFile(filename="", fileobj=raw, mode="wb", mtime=0) as gz:
                    with tarfile.open(fileobj=gz, mode="w", format=tarfile.PAX_FORMAT) as out:
                        for m in keep:
                            out.addfile(m, tar.extractfile(m) if m.isfile() else None)
            except BaseException:
                tmp.unlink(missing_ok=True)
                raise
    except (tarfile.TarError, OSError, EOFError) as e:
        raise StoreError(f"Not a tar.gz file: {e}") from None
    os.replace(tmp, path)
    digest = hashlib.sha256()
    with path.open("rb") as f:
        while chunk := f.read(CHUNK):
            digest.update(chunk)
    return digest.hexdigest(), path.stat().st_size


class Store:
    """Where the tarballs are kept: a directory (DirStore) or an S3 bucket (S3Store), under the same names
    (ab/<sha256>.tar.gz), so a directory's files copied into a bucket work as they are. Files arrive in a local
    incoming directory first, are checked there and then kept."""

    def __init__(self, incoming: Path) -> None:
        self.incoming = incoming

    @staticmethod
    def name(sha256: str) -> str:
        if not re.fullmatch(r"[0-9a-f]{64}", sha256):
            raise ValueError("not a SHA-256")
        return f"{sha256[:2]}/{sha256}.tar.gz"

    def new_incoming(self, suffix: str = ".tar.gz") -> Path:
        self.incoming.mkdir(parents=True, exist_ok=True)
        return self.incoming / f"{uuid.uuid4()}{suffix}"

    def receive(self, chunks: Iterable[bytes], limit: int) -> tuple[Path, str, int]:
        """Writes the chunks to a new file in the incoming directory: (its path, SHA-256, size). Past limit bytes
        the file is removed and StoreError raised."""
        tmp = self.new_incoming()
        digest, size = hashlib.sha256(), 0
        try:
            with tmp.open("xb") as f:
                for chunk in chunks:
                    size += len(chunk)
                    if size > limit:
                        raise StoreError(f"The file is larger than {limit // 1024 // 1024} MB")
                    digest.update(chunk)
                    f.write(chunk)
        except BaseException:
            tmp.unlink(missing_ok=True)
            raise
        return tmp, digest.hexdigest(), size

    def exists(self, sha256: str) -> bool:
        raise NotImplementedError

    def size(self, sha256: str) -> int:
        raise NotImplementedError

    def keep(self, tmp: Path, sha256: str) -> None:
        """Moves a received file to its place; a file already there stays (the same content)."""
        raise NotImplementedError

    def delete(self, sha256: str) -> None:
        raise NotImplementedError

    def chunks(self, sha256: str) -> Iterable[bytes]:
        raise NotImplementedError


class DirStore(Store):
    """A directory: GLODRIK_LIBRARY_DIR, on a volume every API instance mounts."""

    def __init__(self, root: Path) -> None:
        super().__init__(root / ".incoming")
        self.root = root

    def path(self, sha256: str) -> Path:
        return self.root / self.name(sha256)

    def exists(self, sha256: str) -> bool:
        return self.path(sha256).is_file()

    def size(self, sha256: str) -> int:
        return self.path(sha256).stat().st_size

    def keep(self, tmp: Path, sha256: str) -> None:
        dest = self.path(sha256)
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.exists():
            tmp.unlink(missing_ok=True)
            return
        os.replace(tmp, dest)

    def delete(self, sha256: str) -> None:
        self.path(sha256).unlink(missing_ok=True)

    def chunks(self, sha256: str) -> Iterable[bytes]:
        with self.path(sha256).open("rb") as f:
            while chunk := f.read(CHUNK):
                yield chunk


class S3Store(Store):
    """An S3-compatible bucket (GLODRIK_LIBRARY_S3_*): AWS S3, MinIO, Ceph RGW, OpenShift Data Foundation, …
    Uploads past the multipart threshold go in parts, so files above 5 GB work too."""

    def __init__(self, client, bucket: str, prefix: str, incoming: Path) -> None:
        super().__init__(incoming)
        self.client, self.bucket, self.prefix = client, bucket, prefix.strip("/")

    def key(self, sha256: str) -> str:
        return f"{self.prefix}/{self.name(sha256)}" if self.prefix else self.name(sha256)

    def _head(self, sha256: str) -> dict | None:
        from botocore.exceptions import ClientError

        try:
            return self.client.head_object(Bucket=self.bucket, Key=self.key(sha256))
        except ClientError as e:
            if e.response.get("Error", {}).get("Code") in ("404", "NoSuchKey", "NotFound"):
                return None
            raise

    def exists(self, sha256: str) -> bool:
        return self._head(sha256) is not None

    def size(self, sha256: str) -> int:
        head = self._head(sha256)
        if head is None:
            raise FileNotFoundError(self.key(sha256))
        return int(head["ContentLength"])

    def keep(self, tmp: Path, sha256: str) -> None:
        try:
            if not self.exists(sha256):
                self.client.upload_file(str(tmp), self.bucket, self.key(sha256))
        finally:
            tmp.unlink(missing_ok=True)

    def delete(self, sha256: str) -> None:
        self.client.delete_object(Bucket=self.bucket, Key=self.key(sha256))

    def chunks(self, sha256: str) -> Iterable[bytes]:
        body = self.client.get_object(Bucket=self.bucket, Key=self.key(sha256))["Body"]
        try:
            yield from body.iter_chunks(CHUNK)
        finally:
            body.close()


def s3_client(cfg):
    """A boto3 client for settings.LibraryS3: path-style addressing with an endpoint of one's own (MinIO and Ceph
    want it), its CA bundle if given; without keys boto3's own chain (AWS_* variables, an instance or pod role)."""
    import boto3
    from botocore.config import Config

    return boto3.client(
        "s3",
        endpoint_url=cfg.endpoint,
        region_name=cfg.region,
        aws_access_key_id=cfg.access_key,
        aws_secret_access_key=cfg.secret_key,
        verify=cfg.ca or True,
        config=Config(
            s3={"addressing_style": "path" if cfg.endpoint else "auto"},
            retries={"mode": "standard"},
            request_checksum_calculation="when_required",
            response_checksum_validation="when_required",
        ),
    )


def meets(version: str, spec: str | None) -> bool:
    """Whether version satisfies a requirements.yml range: "*", "1.2.3", "==1.2.3", ">=1.0,<2.0", "!=1.1.0"."""
    if not spec or spec.strip() == "*":
        return True
    key = semver_key(version)
    for part in spec.split(","):
        part = part.strip()
        found = re.match(r"^(==|!=|>=|<=|>|<|=)?\s*(.+)$", part)
        if found is None:
            return False
        op, other = found[1] or "==", _complete(found[2])
        o = semver_key(other)
        ok = {
            "==": key == o,
            "=": key == o,
            "!=": key != o,
            ">=": key >= o,
            "<=": key <= o,
            ">": key > o,
            "<": key < o,
        }[op]
        if not ok:
            return False
    return True


def _complete(v: str) -> str:
    """1 → 1.0.0, 1.2 → 1.2.0, as ranges in requirements files are often written."""
    core, sep, rest = v.partition("-")
    parts = core.split(".")
    while len(parts) < 3:
        parts.append("0")
    return ".".join(parts) + (sep + rest if sep else "")
