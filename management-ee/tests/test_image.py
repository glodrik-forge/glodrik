# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The management EE's layout, tools and plugins (README.md). Needs podman; builds the image unless
GLODRIK_MANAGEMENT_EE names one."""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
from pathlib import Path

import pytest

HERE = Path(__file__).resolve().parents[1]
pytestmark = pytest.mark.skipif(not shutil.which("podman"), reason="needs podman")


@pytest.fixture(scope="session")
def image() -> str:
    if name := os.environ.get("GLODRIK_MANAGEMENT_EE"):
        return name
    name = "localhost/glodrik-management-ee:test"
    build = ["podman", "build", "-q", "-t", name, "-f", str(HERE / "Containerfile"), str(HERE.parent)]
    subprocess.run(build, check=True, capture_output=True)
    return name


def run(image: str, script: str, *args: str) -> str:
    r = subprocess.run(
        ["podman", "run", "--rm", "--network", "none", *args, image, "bash", "-c", script],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert r.returncode == 0, r.stderr
    return r.stdout.strip()


def test_layout_as_aap_ees(image):
    assert (
        run(image, 'echo "$(id -u):$(id -g) $(id -un) $PWD $HOME $ANSIBLE_COLLECTIONS_PATH"')
        == "1000:1000 runner /runner /home/runner /usr/share/ansible/collections"
    )
    assert run(image, "stat -c '%a %U' /runner /home/runner/.ansible") == "2775 runner\n775 runner"


def test_configured_as_ansible_builder_does(image):
    out = subprocess.run(
        [
            "podman",
            "image",
            "inspect",
            image,
            "--format",
            "{{json .Config.Entrypoint}} {{json .Config.Cmd}} {{json .Config.Volumes}} "
            '{{index .Config.Labels "ansible-execution-environment"}}',
        ],
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    assert out == '["entrypoint"] ["ansible-runner","run","/runner"] {"/runner":{}} true'


def test_command_runs_under_dumb_init(image):
    assert run(image, "cat /proc/1/comm") == "dumb-init"


def test_random_uid_gets_the_runner_home(image):
    # As on OpenShift: a UID the image doesn't know (one rootless podman can map), group 0. Podman adds the passwd
    # entry, the
    # entrypoint sets HOME as ansible-builder's does.
    assert run(image, 'echo "$(id -u) $HOME"', "--user", "54321:0") == "54321 /home/runner"


def test_runs_as_the_worker_maps_it(image):
    assert run(image, "id -un", "--userns", "keep-id:uid=1000,gid=1000") == "runner"


@pytest.mark.parametrize(
    "command",
    [
        "python3 --version",
        "ansible --version",
        "ansible-runner --version",
        "ansible-galaxy --version",
        "ansible-inventory --version",
        "git --version",
        "git lfs version",
        "ssh -V",
        "command -v ssh-keygen",
    ],
)
def test_tools(image, command):
    run(image, command)


def test_git_lfs_is_a_system_filter(image):
    assert run(image, "git config --system filter.lfs.process") == "git-lfs filter-process"


def test_ca_file_where_openssl_and_python_look(image):
    out = run(
        image,
        'f=$(python3 -c "import ssl; print(ssl.get_default_verify_paths().openssl_cafile)"); '
        'echo "$f"; grep -c "BEGIN CERTIFICATE" "$f"; test -s /etc/pki/tls/certs/ca-bundle.crt',
    )
    path, count = out.splitlines()
    assert path == "/etc/pki/tls/cert.pem" and int(count) > 50


def test_netbox_plugin_and_library(image):
    run(image, "ansible-doc -t inventory netbox.netbox.nb_inventory >/dev/null && python3 -c 'import pynetbox'")


def test_windows_connections(image):
    run(image, "ansible-doc ansible.windows.win_ping >/dev/null && python3 -c 'import pypsrp, winrm'")


def test_has_the_installer(image):
    """What an update of Glodrik from the UI runs (its README): the playbook, the collections the installer pins, and
    nothing of a local inventory."""
    installer = "/usr/share/glodrik/installer"
    assert run(image, f"cat {installer}/VERSION")
    assert run(image, f"ls {installer}").split() == ["VERSION", "collections", "playbook.yml", "roles", "update.yml"]
    pinned = re.findall(
        r"name: (\S+)\n\s+version: \"?([\d.]+)",
        (HERE.parent / "install/ansible/collections/requirements.yml").read_text(),
    )
    assert pinned
    for name, version in pinned:
        path = f"{installer}/collections/ansible_collections/{name.replace('.', '/')}/MANIFEST.json"
        assert json.loads(run(image, f"cat {path}"))["collection_info"]["version"] == version
    run(
        image,
        f"ANSIBLE_COLLECTIONS_PATH={installer}/collections ansible-playbook -i machine1, --syntax-check "
        f"{installer}/update.yml",
    )


PLUGINS = [
    ("netbox_inventory.yml", "netbox.netbox.nb_inventory", "NETBOX_API", ["NETBOX_TOKEN"]),
    ("foreman.yml", "theforeman.foreman.foreman", "FOREMAN_SERVER", ["FOREMAN_USER", "FOREMAN_PASSWORD"]),
    ("aws_ec2.yml", "amazon.aws.aws_ec2", "AWS_URL", ["AWS_ACCESS_KEY_ID", "AWS_SECRET_ACCESS_KEY"]),
    (
        "checkmk.yml",
        "checkmk.general.checkmk",
        "CHECKMK_VAR_SERVER_URL",
        ["CHECKMK_VAR_SITE", "CHECKMK_VAR_API_USER", "CHECKMK_VAR_API_SECRET"],
    ),
]


@pytest.mark.parametrize("file,plugin,server,login", PLUGINS)
def test_inventory_plugins_get_as_far_as_connecting(image, file, plugin, server, login):
    """The plugins of the sources without a project: nothing is missing or deprecated, only nothing answers."""
    options = {
        "plugin": plugin,
        **({"regions": ["eu-central-1"], "use_deprecated_tags": False} if "aws" in plugin else {}),
    }
    env = [x for n in login for x in ("-e", f"{n}=x")]
    script = f"cd /tmp && echo '{json.dumps(options)}' > {file} && (ansible-inventory -i {file} --list 2>&1 || true)"
    out = run(image, script, "-e", f"{server}=https://127.0.0.1:9", *env)
    assert "onnection refused" in out or "Could not connect" in out, out
    assert "deprecat" not in out.lower() and "must be installed" not in out and "No module named" not in out, out


def test_no_package_manager_or_compiler(image):
    assert run(image, "for c in dnf microdnf rpm gcc cc; do command -v $c; done || true") == ""
