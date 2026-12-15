#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The installer's tarball for a release: what install/ansible/ has in git, without the linters' settings, with
VERSION set to the release, images.txt (every image the release uses, to mirror them) and the license texts.

    installer.py VERSION DIR   writes DIR/glodrik-installer-VERSION.tar.gz and its .sha256

ansible-core (requirements-lint.txt) works out images.txt from the roles' defaults.
"""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tarfile
import tempfile
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
INSTALLER = "install/ansible"
LEFT_OUT = {".ansible-lint", ".yamllint", ".gitignore", ".docsible"}
IMAGES = (
    "{{ (glodrik_images + glodrik_images_worker + [glodrik_gateway_image, glodrik_gateway_debug_image]) | unique }}"
)


def git(*args: str) -> str:
    return subprocess.run(["git", *args], cwd=ROOT, capture_output=True, text=True, check=True).stdout


def files() -> list[str]:
    """The installer's files in git, relative to install/ansible, and the license texts."""
    out = []
    for path in git("ls-files", "-z", INSTALLER).split("\0"):
        rel = path.removeprefix(INSTALLER + "/")
        if path and (rel.startswith("collections/") or Path(rel).name not in LEFT_OUT):
            out.append(rel)
    return out


def ansible() -> str:
    beside = Path(sys.executable).parent / "ansible"
    found = str(beside) if beside.exists() else shutil.which("ansible")
    if found is None:
        sys.exit("ansible is missing: pip install --require-hashes -r requirements-lint.txt")
    return found


def images(installer: Path) -> list[str]:
    """The images the roles' defaults name, as ansible works them out."""
    env = {
        **os.environ,
        "ANSIBLE_LOAD_CALLBACK_PLUGINS": "1",
        "ANSIBLE_STDOUT_CALLBACK": "ansible.builtin.json",
        "PYTHONDONTWRITEBYTECODE": "1",
    }
    run = subprocess.run(
        [
            ansible(),
            "localhost",
            "--connection=local",
            "--inventory=localhost,",
            f"--playbook-dir={installer}",
            "--extra-vars=@roles/glodrik/defaults/main.yml",
            "--extra-vars=@roles/glodrik_gateway/defaults/main.yml",
            "--module-name=ansible.builtin.debug",
            f"--args=msg={IMAGES}",
        ],
        cwd=installer,
        env=env,
        capture_output=True,
        text=True,
        check=True,
    )
    result = json.loads(run.stdout)["plays"][0]["tasks"][0]["hosts"]["localhost"]
    return list(result["msg"])


def main(version: str, out: Path) -> None:
    name = f"glodrik-installer-{version}"
    mtime = int(git("log", "-1", "--format=%ct").strip())
    with tempfile.TemporaryDirectory() as tmp:
        installer = Path(tmp) / name
        for rel in files():
            (installer / rel).parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(ROOT / INSTALLER / rel, installer / rel)
        (installer / "VERSION").write_text(version + "\n")
        (installer / "images.txt").write_text("\n".join(images(installer)) + "\n")
        shutil.copy2(ROOT / "LICENSE", installer / "LICENSE")
        shutil.copytree(ROOT / "LICENSES", installer / "LICENSES")

        # The same tarball from the same commit: sorted, root's, the commit's time.
        def same(info: tarfile.TarInfo) -> tarfile.TarInfo:
            info.uid = info.gid = 0
            info.uname = info.gname = "root"
            info.mtime = mtime
            return info

        data = io.BytesIO()
        with tarfile.open(fileobj=data, mode="w", format=tarfile.PAX_FORMAT) as tar:
            for path in sorted([installer, *installer.rglob("*")]):
                tar.add(path, arcname=path.relative_to(tmp), recursive=False, filter=same)
    out.mkdir(parents=True, exist_ok=True)
    archive = out / f"{name}.tar.gz"
    with archive.open("wb") as raw, gzip.GzipFile(fileobj=raw, mode="wb", mtime=mtime, filename="") as gz:
        gz.write(data.getvalue())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    (out / f"{archive.name}.sha256").write_text(f"{digest}  {archive.name}\n")
    print(archive)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        sys.exit(__doc__)
    main(sys.argv[1], Path(sys.argv[2]))
