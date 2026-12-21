# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The UI tests' steps (test_ui*.py); their fixtures are in conftest.py."""

from __future__ import annotations

import re

import pytest

sync_api = pytest.importorskip("playwright.sync_api")


def row(pg, text):
    return pg.get_by_role("row").filter(has_text=text)


def row_action(pg, text, action):
    """A row's action: Edit (pencil) is in the row (RowActions), the rest in its "…", Delete last."""
    if action == "Edit":
        row(pg, text).get_by_label(re.compile(rf"^{action} ")).first.click()
        return
    row(pg, text).get_by_role("button", name=re.compile(r"^(Kebab toggle|More actions for )")).click()
    pg.get_by_role("menuitem", name=action).click()


def expect(locator):
    return sync_api.expect(locator)


def choose(pg, field_id, option):
    """Picks an option of a MenuSelect (our menus, not the browser's select) by its whole label."""
    pg.locator(f"#{field_id}").click()
    pg.get_by_role("option", name=option, exact=True).click()


def ee_option(api, ee_id):
    """An execution environment's option in a menu: its name, then its version and owner (not the default's choice,
    its name tagged with where it comes from)."""
    name = api.call("GET", f"/execution-environments/{ee_id}")["name"]
    return re.compile(rf"^{re.escape(name)} (?!from |Built in$)")


def sign_in(pg, username, password):
    pg.get_by_label("Username").fill(username)
    pg.get_by_label("Password").fill(password)
    pg.get_by_role("button", name="Sign in", exact=True).click()


def show_teams(page):
    """Switches "Show teams" at the folder pane's bottom."""
    page.get_by_text("Show teams").click()
