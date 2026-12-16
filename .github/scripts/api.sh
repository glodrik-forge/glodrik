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

# The Library's tests once more, with its files in an S3 bucket (SeaweedFS, started by ci.yml).
if [ -n "${GLODRIK_TEST_S3:-}" ]; then
  export GLODRIK_LIBRARY_S3_ENDPOINT=$GLODRIK_TEST_S3 GLODRIK_LIBRARY_S3_BUCKET=glodrik-library \
    GLODRIK_LIBRARY_S3_REGION=us-east-1 GLODRIK_LIBRARY_S3_ACCESS_KEY=glodrik-ci \
    GLODRIK_LIBRARY_S3_SECRET_KEY=glodrik-ci-key GLODRIK_LIBRARY_S3_PREFIX=ci
  .venv/bin/python /src/.github/scripts/s3_bucket.py
  .venv/bin/pytest -n auto --dist loadfile tests/test_library.py tests/test_summaries.py
fi
