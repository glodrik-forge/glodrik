# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The worker's secrets, from variables or files."""

import pytest

from glodrik_worker.serve import secret_env


def test_secret_from_variable_or_file(tmp_path):
    path = tmp_path / "token"
    path.write_text("from a file\n")
    assert secret_env("TOKEN", {"TOKEN": "from the environment"}) == "from the environment"
    assert secret_env("TOKEN", {"TOKEN_FILE": str(path)}) == "from a file"


def test_secret_problems_are_named(tmp_path):
    empty = tmp_path / "empty"
    empty.write_text("\n")
    for env, message in (
        ({}, "TOKEN is not set"),
        ({"TOKEN": "x", "TOKEN_FILE": str(empty)}, "TOKEN and TOKEN_FILE are both set"),
        ({"TOKEN_FILE": str(tmp_path / "missing")}, "TOKEN_FILE: .*No such file"),
        ({"TOKEN_FILE": str(empty)}, "is empty"),
    ):
        with pytest.raises(SystemExit, match=message):
            secret_env("TOKEN", env)
