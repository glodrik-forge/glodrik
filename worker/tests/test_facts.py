# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The fact cache: the spec's, the files written for Ansible, and what's read back (facts.py)."""

from __future__ import annotations

import json
import os

import pytest
from test_spec_and_jobdir import project, spec

from glodrik_worker import facts, jobdir
from glodrik_worker.spec import FactCache, SpecError

STORED = {"a": {"facts": {"ansible_distribution": "Fedora", "kept": 1}, "gathered_at": "2026-12-23T08:00:00+00:00"}}


def test_parsed_from_the_spec():
    s = spec(lambda d: d.update(fact_cache={"timeout": 14400, "facts": STORED}))
    assert s.fact_cache == FactCache(
        timeout=14400,
        facts={"a": {"ansible_distribution": "Fedora", "kept": 1}},
        gathered={"a": 1798012800.0},
    )
    assert spec().fact_cache is None


@pytest.mark.parametrize(
    "bad",
    [
        [],
        {"timeout": -1},
        {"timeout": True},
        {"facts": {"nobody": {"facts": {}, "gathered_at": "2026-12-23T08:00:00+00:00"}}},
        {"facts": {"a": {"facts": [], "gathered_at": "2026-12-23T08:00:00+00:00"}}},
        {"facts": {"a": {"facts": {}, "gathered_at": "yesterday"}}},
    ],
)
def test_bad_caches_rejected(bad):
    with pytest.raises(SpecError):
        spec(lambda d: d.update(fact_cache=bad))


def test_written_for_both_formats_with_their_time(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path)), fact_cache={"timeout": 60, "facts": STORED}))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    old, new = out / "artifacts/job-1/fact_cache/a", out / "artifacts/job-1/fact_cache/s1_a"
    assert json.loads(old.read_text()) == STORED["a"]["facts"]
    assert json.loads(json.loads(new.read_text())["__payload__"]) == STORED["a"]["facts"]
    assert os.stat(new).st_mtime == 1798012800.0  # Ansible's timeout counts from it
    env = json.loads((out / "env" / "envvars").read_text())
    assert env["ANSIBLE_CACHE_PLUGIN_TIMEOUT"] == "60"  # ansible-runner sets the plugin and its place


def test_without_the_cache_nothing_is_written(tmp_path):
    s = spec(lambda d: d.update(project_dir=str(project(tmp_path))))
    out = tmp_path / "ee"
    jobdir.render_ee(s, out)
    assert not (out / "artifacts").exists()
    assert "ANSIBLE_CACHE_PLUGIN_TIMEOUT" not in json.loads((out / "env" / "envvars").read_text())


def test_read_back_what_changed(tmp_path):
    cache = FactCache(facts={"a": {"x": 1}, "b": {"y": 2}, "c": {"z": 3}})
    facts.write(tmp_path, "j", cache)
    where = facts.directory(tmp_path, "j")
    # a: ansible-core 2.19+ added a cacheable fact, tagged; b: an older one gathered again; c: unchanged;
    # d: added at run time, not asked for; e: Ansible's empty file for facts that were too old.
    tagged = {"x": 1, "mine": {"value": "v", "tags": [], "__ansible_type": "_AnsibleTaggedStr"}}
    (where / "s1_a").write_text(json.dumps({"__payload__": json.dumps(tagged)}))
    (where / "b").write_text(json.dumps({"y": 3}))
    (where / "s1_d").write_text(json.dumps({"__payload__": json.dumps({"w": 1})}))
    (where / "s1_e").write_text(json.dumps({"__payload__": "{}"}))
    (where / "s1_c").write_text("not json")
    got = facts.read(tmp_path, "j", cache, {"a", "b", "c", "e"}, lambda v: v)
    assert got == {"a": {"x": 1, "mine": "v"}, "b": {"y": 3}}


def test_read_back_masked(tmp_path):
    cache = FactCache(facts={"a": {"token": "********"}})
    facts.write(tmp_path, "j", cache)
    (facts.directory(tmp_path, "j") / "s1_a").write_text(json.dumps({"__payload__": json.dumps({"token": "secret"})}))
    assert facts.read(tmp_path, "j", cache, {"a"}, lambda v: {k: "********" for k in v}) == {}


def test_untag():
    value = {"a": [{"value": 1, "__ansible_type": "_AnsibleTaggedInt"}], "b": {"c": 2, "__ansible_type": "X"}}
    assert facts.untag(value) == {"a": [1], "b": {"c": 2}}
