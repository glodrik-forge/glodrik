#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# The backend's checks, run as root in the Python image with the repository at /src.
set -euo pipefail

dnf -y -q install openssh
cd /src/api
python3 -m venv .venv
python3 -m venv /opt/lint
.venv/bin/pip install --quiet --require-hashes -r requirements-dev.txt
.venv/bin/pip install --quiet --no-deps -e .
/opt/lint/bin/pip install --quiet --require-hashes -r ../requirements-lint.txt
/opt/lint/bin/mypy --python-executable .venv/bin/python
# One test session per CPU, each with its own database; a test file stays in one session (its module fixtures).
.venv/bin/pytest -n auto --dist loadfile
