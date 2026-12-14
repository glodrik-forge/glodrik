# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Alembic environment. The URL comes from the caller or GLODRIK_DATABASE_URL (or its _FILE)."""

from alembic import context
from sqlalchemy import create_engine

from glodrik_api.models import Base
from glodrik_api.settings import need_secret

config = context.config
url = config.attributes.get("url") or need_secret("GLODRIK_DATABASE_URL")

engine = create_engine(url)
with engine.connect() as connection:
    context.configure(connection=connection, target_metadata=Base.metadata, compare_type=True)
    with context.begin_transaction():
        context.run_migrations()
engine.dispose()
