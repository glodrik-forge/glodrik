# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""A test run's working copy (the glodrik CLI's upload, docs: design/cli-and-test-runs.md): checked against the
hash the API recorded, then unpacked as plain data. tarfile's "data" filter refuses absolute paths, paths and
links leading out of the directory, devices and special permissions, so an archive can't write outside it."""

from __future__ import annotations

import hashlib
import io
import tarfile
from pathlib import Path


class UploadError(Exception):
    pass


def extract(data: bytes, dest: Path, sha256: str) -> None:
    if hashlib.sha256(data).hexdigest() != sha256:
        raise UploadError("the working copy from the backend doesn't match its SHA-256")
    dest.mkdir(mode=0o700)
    try:
        with tarfile.open(fileobj=io.BytesIO(data), mode="r:gz") as tar:
            tar.extractall(dest, filter="data")
    except (tarfile.TarError, OSError) as e:
        raise UploadError(f"the working copy can't be unpacked: {e}") from None
