# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The migrations give the schema the models describe."""

from alembic import command
from alembic.config import Config

from conftest import ROOT


def test_migrations_match_the_models(database_url):
    cfg = Config(str(ROOT / "alembic.ini"))
    cfg.attributes["url"] = database_url
    command.check(cfg)  # raises when a migration is missing
