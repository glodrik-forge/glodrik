# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Unit tests for spec validation, credential resolution and rendering. No VMs or EEs needed."""

from __future__ import annotations

import contextlib
import copy
import json
import stat
import subprocess
from pathlib import Path

import pytest

from glodrik_worker import containers, jobdir
from glodrik_worker.spec import SpecError, parse, resolve

KEY = "-----BEGIN OPENSSH PRIVATE KEY-----\nAAAA\n-----END OPENSSH PRIVATE KEY-----\n"

BASE = {
    "version": 1,
    "job_id": "job-1",
    "ee_image": "ee:latest",
    "project_dir": "/nonexistent",
    "playbook": "site.yml",
    "credentials": {
        "group-cred": {"kind": "ssh", "username": "g", "ssh_private_key": KEY},
        "prio-cred": {"kind": "ssh", "username": "p", "ssh_private_key": KEY},
        "child-cred": {"kind": "ssh", "username": "c", "ssh_private_key": KEY},
        "host-cred": {"kind": "ssh", "username": "h", "password": "pw", "become_password": "bpw"},
    },
    "gateways": {
        "outer": {"address": "10.0.0.1", "port": 2222},
        "inner": {"address": "10.1.0.1", "port": 2222, "gateway": "outer"},
    },
    "delegate_hosts": ["b"],
    "inventory": {
        "hosts": {
            "a": {"address": "10.2.0.1"},
            "b": {"address": "10.2.0.2", "credential": "host-cred", "gateway": "outer"},
        },
        "groups": {
            "parent": {"children": ["child"], "credential": "group-cred", "gateway": "inner"},
            "child": {"hosts": ["a", "b"], "credential": "child-cred"},
            "aaa_prio": {"hosts": ["a"], "credential": "prio-cred", "priority": 10},
        },
    },
}


def spec(mutate=None):
    data = copy.deepcopy(BASE)
    if mutate:
        mutate(data)
    return parse(data)


def test_deeper_group_wins_over_parent():
    cred, jump = resolve(spec(lambda d: d["inventory"]["groups"].pop("aaa_prio")), "a")
    assert cred.name == "child-cred"
    assert jump.name == "inner"  # only set on the parent, so inherited


def test_group_priority_wins_at_same_depth():
    # Remove child's credential so only depth-1 groups set one for host a.
    def mutate(d):
        d["inventory"]["groups"]["zzz"] = {"hosts": ["a"], "credential": "group-cred"}
        d["inventory"]["groups"]["child"].pop("credential")

    cred, _ = resolve(spec(mutate), "a")
    # parent and zzz have the default priority 1, aaa_prio has 10 and wins despite sorting first by name.
    assert cred.name == "prio-cred"


def test_group_priority_zero_loses_to_default():
    # zzz has priority 0, mmm the default 1: mmm comes later and wins although zzz sorts last by name.
    def mutate(d):
        groups = d["inventory"]["groups"]
        groups["zzz"] = {"hosts": ["a"], "credential": "prio-cred", "priority": 0}
        groups["mmm"] = {"hosts": ["a"], "credential": "group-cred"}
        groups.pop("aaa_prio")
        groups["child"].pop("credential")

    cred, _ = resolve(spec(mutate), "a")
    assert cred.name == "group-cred"


def test_host_settings_win():
    cred, jump = resolve(spec(), "b")
    assert cred.name == "host-cred"
    assert jump.name == "outer"


def test_default_credential_only_for_hosts_without_one():
    """The template's (or a default) credential is below the host's and its groups' (unlike AAP)."""

    def mutate(d):
        d["credentials"]["tpl-cred"] = {"kind": "ssh", "username": "t", "ssh_private_key": KEY}
        d["default_credential"], d["default_credential_from"] = "tpl-cred", "template"
        d["inventory"]["hosts"]["c"] = {"address": "10.2.0.3"}  # no groups, no credential

    s = spec(mutate)
    assert resolve(s, "c")[0].name == "tpl-cred"
    assert resolve(s, "b")[0].name == "host-cred"
    assert resolve(s, "a")[0].name == "child-cred"  # its deepest group's
    assert s.default_credential_from == "template"


@pytest.mark.parametrize(
    "default, source", [("nope", "template"), ("host-cred", None), (None, "team"), ("host-cred", "host")]
)
def test_bad_default_credential_rejected(default, source):
    with pytest.raises(SpecError):
        spec(lambda d: d.update(default_credential=default, default_credential_from=source))


@pytest.mark.parametrize(
    "var",
    [
        "ansible_host",
        "ansible_user",
        "ansible_ssh_common_args",
        "ansible_password",
        "ansible_connection",
        "ansible_group_priority",
    ],
)
def test_reserved_vars_rejected(var):
    with pytest.raises(SpecError, match=var):
        spec(lambda d: d["inventory"]["hosts"]["a"].update(vars={var: "x"}))


def test_local_connection_allowed():
    """ansible_connection: local (the host runs in the EE) is the one value of a reserved variable vars may have."""
    local = {"ansible_connection": "local"}
    s = spec(lambda d: (d["inventory"]["hosts"]["a"].update(vars=local), d.update(extra_vars=local)))
    assert s.hosts["a"].vars == local
    marked = {"ansible_connection": {"__ansible_unsafe": "local"}}  # as a source's sync stored it
    assert spec(lambda d: d["inventory"]["hosts"]["a"].update(vars=marked)).hosts["a"].vars == marked


@pytest.mark.parametrize("bad", ["a b", "*", "a\nHost *", "-oProxyCommand=x", "!x"])
def test_bad_host_names_rejected(bad):
    with pytest.raises(SpecError):
        spec(lambda d: d["inventory"]["hosts"].update({bad: {"address": "10.0.0.9"}}))


@pytest.mark.parametrize("bad", ["10.0.0.1\n  ProxyCommand x", "a b", "$(x)", ""])
def test_bad_addresses_rejected(bad):
    with pytest.raises(SpecError):
        spec(lambda d: d["inventory"]["hosts"]["a"].update(address=bad))


def test_gateway_cycle_rejected():
    with pytest.raises(SpecError, match="loops"):
        spec(lambda d: d["gateways"]["outer"].update(gateway="inner"))


def test_unknown_inventory_gateway_rejected():
    with pytest.raises(SpecError, match="inventory: unknown gateway"):
        spec(lambda d: d["inventory"].update(gateway="nowhere"))


def test_group_cycle_rejected():
    with pytest.raises(SpecError, match="cycle"):
        spec(lambda d: d["inventory"]["groups"]["child"].update(children=["parent"]))


def test_playbook_outside_project_rejected():
    with pytest.raises(SpecError):
        spec(lambda d: d.update(playbook="../etc/x.yml"))


def test_unknown_references_rejected():
    with pytest.raises(SpecError, match="unknown credential"):
        spec(lambda d: d["inventory"]["hosts"]["a"].update(credential="nope"))
    with pytest.raises(SpecError, match="unknown gateway"):
        spec(lambda d: d["inventory"]["groups"]["child"].update(gateway="nope"))
    with pytest.raises(SpecError, match="delegate_hosts"):
        spec(lambda d: d.update(delegate_hosts=["nope"]))
    for bad in ["a,b", "a b", "", "-x"]:
        with pytest.raises(SpecError, match="not a host pattern"):
            spec(lambda d: d.update(delegate_hosts=[bad]))  # noqa: B023


def test_delegate_patterns():
    """Known host names need no Ansible; groups and patterns are resolved by `ansible --list-hosts`, joined
    like a play's hosts and without the limit."""
    from glodrik_worker import scope
    from glodrik_worker.runner import delegates_cmd

    assert scope.delegate_pattern(spec()) is None
    assert delegates_cmd(spec(), Path("/x")) is None
    s = spec(lambda d: d.update(delegate_hosts=["child", "b*", "~^a$", "!c", "all:&child"], limit="a"))
    assert scope.delegate_pattern(s) == "child,b*,~^a$,!c,all:&child"
    cmd = containers.run_args(delegates_cmd(s, Path("/x")))  # type: ignore[arg-type]
    assert cmd[-3:] == ["--list-hosts", "--", "child,b*,~^a$,!c,all:&child"] and "--limit" not in cmd


def test_ee_commands_find_installed_content(tmp_path):
    """The scope's --list-hosts (and the other commands in the EE) resolve roles and collections installed from the
    requirements files, as the job does: the play's roles are loaded while listing its hosts."""
    from glodrik_worker.jobdir import CONTENT_DIR, DEFAULT_COLLECTIONS, DEFAULT_ROLES
    from glodrik_worker.runner import list_hosts_cmd

    eedir = tmp_path / "ee"
    assert "--env" not in containers.run_args(list_hosts_cmd(spec(), eedir))
    (eedir / "project" / CONTENT_DIR / "collections").mkdir(parents=True)
    (eedir / "project" / CONTENT_DIR / "roles").mkdir()
    cmd = containers.run_args(list_hosts_cmd(spec(), eedir))
    envs = [cmd[i + 1] for i, a in enumerate(cmd) if a == "--env"]
    assert envs == [
        f"ANSIBLE_COLLECTIONS_PATH=/runner/project/{CONTENT_DIR}/collections:{DEFAULT_COLLECTIONS}",
        f"ANSIBLE_ROLES_PATH=/runner/project/{CONTENT_DIR}/roles:{DEFAULT_ROLES}",
    ]
    assert cmd.index("--env") < cmd.index(spec().ee_image)


def test_delegates_resolved_by_ansible(tmp_path):
    from glodrik_worker import scope

    @contextlib.contextmanager
    def here(c, secrets=None):
        yield list(c.command)

    def local(script):
        return containers.Container("local", (str(script),))

    s = spec(lambda d: d.update(delegate_hosts=["b*"]))
    plays = tmp_path / "plays.sh"
    plays.write_text("#!/bin/sh\nprintf '  play #1 (a): x\\n    pattern: [a]\\n    hosts (1):\\n      a\\n'\n")
    found = tmp_path / "found.sh"
    found.write_text("#!/bin/sh\nprintf '  hosts (2):\\n    b\\n    localhost\\n'\n")
    none = tmp_path / "none.sh"
    none.write_text("#!/bin/sh\nprintf '  hosts (0):\\n'\n")
    for f in (plays, found, none):
        f.chmod(0o755)
    assert scope.compute(s, local(plays), local(found), session=here) == {"a", "b"}
    warnings: list[str] = []
    assert scope.compute(s, local(plays), local(none), warnings, here) == {"a"}
    assert "match no host" in warnings[0]


SCOPE = {"a", "b"}


def test_broker_ssh_config():
    cfg = jobdir.broker_ssh_config(spec(), SCOPE)
    blocks = {b.splitlines()[0]: b for b in cfg.split("\n\n")}
    a = blocks["Host a"]
    # child (depth 2) beats aaa_prio (depth 1, priority 10): depth sorts first, as in Ansible.
    assert "HostName 10.2.0.1" in a and "User c" in a
    assert "IdentityFile /broker/ssh/keys/child-cred" in a
    assert "PasswordAuthentication no" in a
    assert "-W '[%h]:%p' glodrik-gw-inner" in a
    b = blocks["Host b"]
    assert "User h" in b and "IdentityFile" not in b
    assert "PreferredAuthentications password,keyboard-interactive" in b
    inner = blocks["Host glodrik-gw-inner"]
    assert "CertificateFile /broker/ssh/gateway-cert.pub" in inner and "glodrik-gw-outer" in inner
    assert "PasswordAuthentication no" in inner
    assert "ProxyCommand" not in blocks["Host glodrik-gw-outer"]
    assert cfg.index("Host *") > cfg.index("Host glodrik-gw-outer")
    assert "StrictHostKeyChecking no" in cfg and "UserKnownHostsFile /dev/null" in cfg


def test_broker_config_only_covers_scope():
    cfg = jobdir.broker_ssh_config(spec(lambda d: d.update(scope="strict")), {"b"})
    assert "Host a" not in cfg
    assert "glodrik-gw-inner" not in cfg  # only a uses the inner gateway (with the inventory scope, every
    # group's gateway is there for hosts added at run time)


def test_gateway_destinations():
    # a: via inner (which is reached via outer); b: via outer directly.
    assert jobdir.gateway_destinations(spec(), SCOPE) == ["10.1.0.1:2222", "10.2.0.1:22", "10.2.0.2:22"]
    assert jobdir.gateway_destinations(spec(lambda d: d.update(scope="strict")), {"b"}) == ["10.2.0.2:22"]
    # The inventory scope adds the gateways groups use, reached through others, for hosts added at run time.
    assert jobdir.gateway_destinations(spec(), {"b"}) == ["10.1.0.1:2222", "10.2.0.2:22"]


def test_ee_inventory_has_no_ssh_secrets():
    s = spec()
    inv = jobdir.inventory(s)["all"]
    assert inv["vars"] == {
        "ansible_ssh_common_args": "-F /runner/ssh/config",
        # connections on demand: Glodrik's ssh, told the host's groups
        "ansible_ssh_executable": "/runner/bin/glodrik-ssh",
        "ansible_ssh_extra_args": "--glodrik-groups={{ group_names | join(',') }}",
    }
    assert inv["hosts"]["a"] == {}
    assert inv["hosts"]["b"] == {}  # its become password comes from the broker, through the become plugins
    assert "pw" not in json.dumps(inv)
    assert inv["children"]["aaa_prio"]["vars"] == {"ansible_group_priority": 10}
    assert inv["children"]["parent"]["children"] == {"child": None}


def test_become_plugins(tmp_path):
    """Glodrik's sudo and su, in a plugin path Ansible is told about; they hold no secret."""
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    for method in ("sudo", "su"):
        src = (out / "plugins/become" / f"{method}.py").read_text()
        compile(src, method, "exec")
        assert f'"{method}.py"' in src and f'name = "{method}"' in src
    env = json.loads((out / "env/envvars").read_text())
    assert env["ANSIBLE_BECOME_PLUGINS"] == "/runner/plugins/become"


def project(tmp_path):
    d = tmp_path / "project"
    d.mkdir()
    (d / "site.yml").write_text("- hosts: all\n")
    return d


def test_render_ee_has_no_secrets(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    everything = "".join(p.read_text() for p in out.rglob("*") if p.is_file())
    assert "PRIVATE KEY" not in everything and '"pw"' not in everything and "bpw" not in everything
    env = json.loads((out / "env/envvars").read_text())
    assert "ControlPersist" not in env["ANSIBLE_SSH_ARGS"]
    assert stat.S_IMODE(out.stat().st_mode) == 0o700


def test_render_broker(tmp_path):
    s = spec(lambda d: d.update(scope="strict"))
    out = tmp_path / "broker"
    pub = jobdir.render_broker(s, out, {"b"})
    assert pub == out / "ssh/gateway.pub"
    assert (out / "pw/host-cred").read_text() == "pw"
    assert not list((out / "ssh/keys").iterdir())  # b only needs a password
    for p in ["ssh/config", "broker.json", "pw/host-cred"]:
        assert stat.S_IMODE((out / p).stat().st_mode) == 0o600, p
    cfg = json.loads((out / "broker.json").read_text())
    assert cfg["hosts"] == {
        "b": {"gateway": "outer", "password_file": "/broker/pw/host-cred", "become_file": "/broker/pw/host-cred.become"}
    }  # the gateway for the figures
    assert (out / "pw/host-cred.become").read_text() == "bpw"
    assert cfg["scope"] == "strict" and cfg["runtime"] is None and cfg["prewarm"] == ["b"]


def test_render_broker_for_hosts_added_at_run_time(tmp_path):
    """Inventory scope: the groups' credentials and the default go to the broker too, with what it needs to
    resolve a runtime host as the worker would; only the planned hosts open at once."""

    def mutate(d):
        d["credentials"]["tpl-cred"] = {"kind": "ssh", "username": "t", "password": "tpw"}
        d["default_credential"], d["default_credential_from"] = "tpl-cred", "template"

    s = spec(mutate)
    out = tmp_path / "broker"
    jobdir.render_broker(s, out, set(s.hosts), prewarm={"a"})
    cfg = json.loads((out / "broker.json").read_text())
    assert cfg["scope"] == "inventory" and cfg["prewarm"] == ["a"] and set(cfg["hosts"]) == {"a", "b"}
    rt = cfg["runtime"]
    assert rt["groups"]["child"] == {
        "order": [2, 1, "child"],
        "ancestors": ["parent"],
        "credential": "child-cred",
        "gateway": None,
    }
    assert rt["groups"]["aaa_prio"]["order"] == [1, 10, "aaa_prio"]
    assert rt["default_credential"] == "tpl-cred"
    assert rt["credentials"]["tpl-cred"] == {
        "options": ["User=t", "PreferredAuthentications=password,keyboard-interactive"],
        "password_file": "/broker/pw/tpl-cred",
    }
    assert "IdentityFile=/broker/ssh/keys/group-cred" in rt["credentials"]["group-cred"]["options"]
    assert (out / "pw/tpl-cred").read_text() == "tpw" and (out / "ssh/keys/group-cred").exists()


@pytest.mark.parametrize("kind", [["ed25519"], ["rsa", "-m", "PEM"]])
def test_render_broker_unlocks_keys(tmp_path, kind):
    """The broker gets a key without its passphrase; one its passphrase doesn't unlock is left out with a warning,
    and the other credentials work as before. A passphrase stored for a key without one does no harm."""

    def key(name, passphrase):
        path = tmp_path / name
        subprocess.run(["ssh-keygen", "-q", "-t", *kind, "-N", passphrase, "-f", str(path)], check=True)
        return path.read_text(), path.with_suffix(".pub").read_text().split()[:2]

    right, right_pub = key("right", "two words $x'\"")
    wrong, _ = key("wrong", "other")
    plain, plain_pub = key("plain", "")

    def mutate(d):
        c = d["credentials"]
        c["group-cred"].update(ssh_private_key=right, ssh_key_passphrase="two words $x'\"")
        c["prio-cred"].update(ssh_private_key=wrong, ssh_key_passphrase="not this", label="Web servers")
        c["child-cred"].update(ssh_private_key=plain, ssh_key_passphrase="needless")

    s = spec(mutate)
    assert "not this" in s.credentials["prio-cred"].secrets()  # masked
    out, warnings = tmp_path / "broker", []
    jobdir.render_broker(s, out, set(s.hosts), warnings=warnings)
    keys = out / "ssh/keys"
    assert sorted(p.name for p in keys.iterdir()) == ["child-cred", "group-cred"]  # and no askpass script
    for name, pub in (("group-cred", right_pub), ("child-cred", plain_pub)):
        assert stat.S_IMODE((keys / name).stat().st_mode) == 0o600
        shown = subprocess.run(["ssh-keygen", "-y", "-P", "", "-f", str(keys / name)], capture_output=True, text=True)
        assert shown.stdout.split()[:2] == pub, shown.stderr
    assert warnings == ["Credential Web servers: the key passphrase doesn't unlock its SSH key, so the key isn't used."]
    everything = "".join(p.read_text() for p in out.rglob("*") if p.is_file())
    assert "two words" not in everything and "not this" not in everything
    assert (out / "pw/host-cred").read_text() == "pw"


def test_scope_modes():
    from glodrik_worker.scope import allowed

    assert allowed(spec(), {"a"}) == {"a", "b"}  # every inventory host
    assert allowed(spec(lambda d: d.update(scope="strict")), {"a"}) == {"a"}
    with pytest.raises(SpecError):
        spec(lambda d: d.update(scope="loose"))


def test_ssh_wrapper_compiles():
    compile(jobdir.SSH_WRAPPER, "glodrik-ssh", "exec")


def test_parse_list_hosts():
    from glodrik_worker.scope import parse_list_hosts

    out = """
playbook: site.yml

  play #1 (targets): First\tTAGS: []
    pattern: ['targets']
    hosts (2):
      target9
      target8

  play #2 (all): Second\tTAGS: []
    pattern: ['all']
    hosts (1):
      delegate
"""
    assert parse_list_hosts(out) == {"target9", "target8", "delegate"}


def test_key_id():
    from glodrik_worker.issuer import key_id

    assert key_id("j1", ["10.0.0.1:22", "10.0.0.2:22"]) == "glodrik-job=j1;open=10.0.0.1:22,10.0.0.2:22"


def test_gateways_of_groups_for_hosts_added_at_run_time():
    """With the inventory scope, the broker knows every group's gateway (and the ones it's reached through),
    even if no inventory host in scope uses it."""
    s = spec()
    assert [g.name for g in jobdir.gateways_in_use(s, set())] == ["inner", "outer"]  # parent's gateway
    assert jobdir.gateways_in_use(spec(lambda d: d.update(scope="strict")), set()) == []
    assert jobdir.runtime_config(s)["gateways"] == {"inner": "glodrik-gw-inner", "outer": "glodrik-gw-outer"}


def test_certifier_signs_one_destination_per_request(tmp_path):
    from glodrik_worker.runner import Certifier

    broker = tmp_path / "broker"
    for d in ("certreq", "ssh/runtime"):
        (broker / d).mkdir(parents=True)
    (broker / "ssh/gateway.pub").write_text("ssh-ed25519 AAAA job")
    signed = []

    class Issuer:
        def sign(self, public_key, job_id, destinations, runtime_host=None):
            signed.append((job_id, destinations, runtime_host))
            if runtime_host == "refused":
                raise RuntimeError("strict scope: no hosts added at run time")
            cert = public_key.with_name(public_key.stem + "-cert.pub")
            cert.write_text("cert")
            return cert

    (broker / "certreq/1.json").write_text(json.dumps({"host": "fresh", "destination": "10.9.9.9:22"}))
    (broker / "certreq/2.json").write_text(json.dumps({"host": "refused", "destination": "10.9.9.8:22"}))
    c = Certifier(broker, "job-1", Issuer)
    c.poll()
    c.poll()  # each request once
    assert signed == [("job-1", ["10.9.9.9:22"], "fresh"), ("job-1", ["10.9.9.8:22"], "refused")]
    assert (broker / "ssh/runtime/1-cert.pub").read_text() == "cert"
    assert "strict scope" in (broker / "certreq/2.error").read_text()


def test_secret_survey_answers(tmp_path):
    """Extra variables in the EE like the others, and masked in the output like credentials' secrets."""
    s = spec(
        lambda d: d.update(
            project_dir=str(project(tmp_path)), extra_vars={"name": "web"}, secret_vars={"root_password": "s3cret-pw"}
        )
    )
    assert "s3cret-pw" in s.secrets()
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert json.loads((out / "env/extravars").read_text()) == {"name": "web", "root_password": "s3cret-pw"}
    for bad in ({"ansible_password": "x"}, {"a": 1}):
        with pytest.raises(SpecError, match="secret_vars"):
            spec(lambda d: d.update(secret_vars=bad))  # noqa: B023


def test_masked_values(tmp_path):
    """The hosts' tokens for host requests: in their variables, never in the output."""
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path)), masked=["tok-1", "tok-2"]))
    assert {"tok-1", "tok-2"} <= set(s.secrets())
    for bad in ("tok", [""], [1]):
        with pytest.raises(SpecError, match="masked"):
            spec(lambda d: d.update(masked=bad))  # noqa: B023


def test_api_errors_show_the_apis_reason():
    from glodrik_worker.serve import ApiError

    assert (
        str(ApiError(409, '{"detail": "credential lab-deploy: its secrets don\'t decrypt"}'))
        == "the backend answered 409: credential lab-deploy: its secrets don't decrypt"
    )
    assert str(ApiError(500, "Internal Server Error")) == "the backend answered 500: Internal Server Error"
    assert (
        str(ApiError(422, '{"detail": [{"loc": ["x"]}]}')) == 'the backend answered 422: {"detail": [{"loc": ["x"]}]}'
    )


@pytest.mark.parametrize(
    "cfg, enabled",
    [
        (None, None),  # no ansible.cfg
        ("[defaults]\nforks = 5\n", None),
        ("[defaults]\ncallbacks_enabled = ansible.posix.profile_tasks\n", None),  # nothing of Glodrik's: as it is
        (
            "[defaults]\ncallbacks_enabled = ansible.posix.profile_tasks, glodrik.report.report ; ours\n",
            "ansible.posix.profile_tasks",
        ),
        (
            "[defaults]\ncallbacks_enabled =\n    glodrik.report.report,\n    community.general.timestamp\n",
            "community.general.timestamp",
        ),
        ("[defaults]\ncallback_whitelist = glodrik.report.report\n", jobdir.NO_CALLBACKS),  # before 2.15's name
        ("[defaults]\ncallbacks_enabled = glodrik.report.report\n", jobdir.NO_CALLBACKS),  # never an empty list
        ("not an ini file [", None),
    ],
)
def test_report_callback_left_out_of_jobs(tmp_path, cfg, enabled):
    """A project's ansible.cfg may enable glodrik.report for runs elsewhere; Glodrik's own jobs leave it out."""
    if cfg is not None:
        (tmp_path / "ansible.cfg").write_text(cfg)
    env = jobdir.callbacks_env(tmp_path)
    assert env["GLODRIK_JOB"] == "1"
    assert env.get("ANSIBLE_CALLBACKS_ENABLED") == enabled


def test_application_credentials_in_the_ee(tmp_path):
    """A template's application credentials: variables in the playbook's environment, files in secrets/ with
    a variable naming their path; all of it masked."""
    s = spec(
        lambda d: d.update(
            project_dir=str(project(tmp_path)),
            environment={"SATELLITE_TOKEN": "s3cret"},
            files={"IPA_KEYTAB": "keytab-content"},
        )
    )
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    env = json.loads((out / "env/envvars").read_text())
    assert env["SATELLITE_TOKEN"] == "s3cret"
    assert env["IPA_KEYTAB"] == "/runner/secrets/file-IPA_KEYTAB"
    assert "ControlPersist" not in env["ANSIBLE_SSH_ARGS"]  # Glodrik's own stay
    keytab = out / "secrets/file-IPA_KEYTAB"
    assert keytab.read_text() == "keytab-content" and stat.S_IMODE(keytab.stat().st_mode) == 0o600
    assert {"s3cret", "keytab-content"} <= set(s.secrets())


@pytest.mark.parametrize(
    "environment", [{"ANSIBLE_SSH_ARGS": "x"}, {"GLODRIK_JOB": "0"}, {"PATH": "/x"}, {"1BAD": "x"}, {"OK": 1}]
)
def test_application_credentials_cant_set_glodriks_variables(environment):
    with pytest.raises(SpecError):
        spec(lambda d: d.update(environment=environment))


def test_built_in_playbooks_come_with_the_worker(tmp_path):
    """Run commands (the API's commands.py): its playbook is copied like a local project's."""
    s = spec(lambda d: (d.pop("project_dir"), d.update(built_in="run_commands", playbook="run_commands.yml")))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert "ansible.builtin.shell" in (out / "project/tasks/shell.yml").read_text()
    assert "ANSIBLE_PIPELINING" not in json.loads((out / "env/envvars").read_text())
    for bad in ({"built_in": "../etc"}, {"built_in": "run_commands", "project_dir": "/srv/x"}):
        with pytest.raises(SpecError):
            spec(lambda d, bad=bad: d.update(bad))


def test_an_update_of_glodrik_runs_the_ees_installer(tmp_path):
    """Its playbook only imports the installer's, with that one's collections (the API's updates.py)."""
    s = spec(lambda d: (d.pop("project_dir"), d.update(built_in="update_glodrik", playbook="update_glodrik.yml")))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert "/usr/share/glodrik/installer/update.yml" in (out / "project/update_glodrik.yml").read_text()
    env = json.loads((out / "env/envvars").read_text())
    assert env["ANSIBLE_COLLECTIONS_PATH"].startswith("/usr/share/glodrik/installer/collections:")
    assert env["ANSIBLE_PIPELINING"] == "True"
