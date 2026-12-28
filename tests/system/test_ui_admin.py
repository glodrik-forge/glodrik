# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The UI in a browser, its second half: organizations and teams, surveys, schedules, notifications, tokens,
credentials, Galaxy servers, topology, execution environments, search, the overview, signing out and single sign-on.
test_ui.py has the first half; this file signs in on a page of its own.
"""

from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime

import pytest

from conftest import EE, HERE, MANAGEMENT_EE, dev_env
from ui_helpers import choose, expect, row, row_action, sign_in


def test_sign_in(page, api):
    """Signs in for the tests after it; test_ui.py tests signing in itself."""
    sign_in(page, api.username, api.password)
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
    page.get_by_role("link", name="Templates").click()  # where the next tests start
    expect(page.get_by_role("heading", name="Templates", level=1)).to_be_visible()


def test_organization_switcher(page, ui, api):
    """Each organization shows only its own teams; organizations aren't created from the switcher."""
    name = f"Org {uuid.uuid4().hex[:6]}"
    org = api.call("POST", "/organizations", {"name": name})
    page.reload()
    page.get_by_role("button", name="Organization", exact=True).click()
    expect(page.get_by_role("menuitem", name=re.compile("New organization"))).to_have_count(0)
    page.get_by_role("menuitem", name=name).click()
    expect(page.get_by_role("heading", name="No teams yet")).to_be_visible()
    page.get_by_role("button", name="Organization", exact=True).click()
    page.get_by_role("menuitem", name="Default").click()
    expect(page.get_by_role("treeitem", name=re.compile(r"^Default"))).to_be_visible()  # its teams again
    api.call("DELETE", f"/organizations/{org['id']}")


def test_foreman_source_and_copied_credential(page, ui, api):
    """A Foreman / Red Hat Satellite source's form: its credential and plugin options, no project. A copy keeps the
    stored password; for another server it asks for it."""
    n = uuid.uuid4().hex[:6]
    cred = api.call(
        "POST",
        "/credentials",
        {
            "name": f"sat {n}",
            "kind": "foreman",
            "url": "https://sat.example.com",
            "username": "u",
            "password": "pw-sat",
        },
    )
    inv = api.call("POST", "/inventories", {"name": f"sat {n}"})
    page.goto(f"{ui}/inventories/{inv['id']}/sources/new")
    page.locator("#s-name").fill("Satellite")
    page.locator("#s-kind").click()
    page.get_by_role("option", name="Foreman / Red Hat Satellite").click()
    expect(page.locator("#s-project")).to_have_count(0)
    page.locator("#s-login").click()
    page.get_by_role("option", name=re.compile(f"sat {n}")).click()
    page.locator("#s-options").fill("want_facts: true\ngroup_prefix: sat_\n")
    page.get_by_label("Sync after creating").uncheck()
    page.get_by_role("button", name="Add source").click()
    expect(page.get_by_role("row").filter(has_text="Satellite").first).to_contain_text("Foreman / Red Hat Satellite")
    (src,) = api.call("GET", f"/inventories/{inv['id']}/sources")
    assert (src["kind"], src["options"], src["credential_ids"]) == (
        "foreman",
        {"want_facts": True, "group_prefix": "sat_"},
        [cred["id"]],
    )
    page.goto(f"{ui}/inventories/{inv['id']}/sources/{src['id']}/edit")  # what's stored is shown and kept
    expect(page.locator("#s-login")).to_contain_text(f"sat {n}")
    expect(page.locator("#s-options")).to_have_value(re.compile("group_prefix: sat_"))
    page.get_by_label("Sync after saving").uncheck()
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_role("row").filter(has_text="Satellite").first).to_be_visible()
    assert api.call("GET", f"/inventories/{inv['id']}/sources/{src['id']}")["options"] == src["options"]

    page.goto(f"{ui}/credentials/{cred['id']}")
    page.get_by_role("button", name="More actions").click()
    page.get_by_role("menuitem", name="Copy credential").click()
    dialog = page.get_by_role("dialog", name="Copy credential")
    expect(dialog.get_by_role("textbox", name="Name of the copy")).to_have_value(f"sat {n} (copy)")
    dialog.get_by_role("button", name="Copy credential").click()
    expect(page.get_by_role("heading", name=f"sat {n} (copy)", level=1)).to_be_visible()
    copy = next(c for c in api.call("GET", "/credentials") if c["name"] == f"sat {n} (copy)")
    assert copy["has_password"] and copy["url"] == cred["url"]
    # Its stored password stays with its server: another one needs it again.
    page.goto(f"{ui}/credentials/{copy['id']}/edit")
    page.locator("#c-url").fill("https://other.example.com")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("the server changed: enter the credential's secrets again")).to_be_visible()


def test_new_organization_and_team(page, ui, api):
    """A new organization becomes the one shown; a new team is in the sidebar's menu at once, and choosing it keeps
    the whole organization's credentials in the list, not another team's."""
    n = uuid.uuid4().hex[:6]
    page.goto(f"{ui}/organization")
    page.get_by_role("button", name="New organization").click()
    page.get_by_label("Name").fill(f"New {n}")
    page.get_by_role("button", name="Create organization").click()
    expect(page.get_by_role("heading", name=f"New {n}", level=1)).to_be_visible()
    org = next(o for o in api.call("GET", "/organizations") if o["name"] == f"New {n}")
    teams, creds = [], []
    try:
        page.goto(f"{ui}/teams/new")
        page.get_by_label("Name").fill(f"Team {n}")
        page.get_by_role("button", name="Create team").click()
        expect(page.get_by_role("heading", name=f"Team {n}", level=1)).to_be_visible()
        teams = api.call("GET", f"/teams?organization={org['id']}")
        teams.append(api.call("POST", "/teams", {"organization_id": org["id"], "name": f"Other {n}"}))
        for name, owner in (
            ("shared", {"organization_id": org["id"]}),
            ("own", {"team_id": teams[0]["id"]}),
            ("foreign", {"team_id": teams[1]["id"]}),
        ):
            body = {"name": f"{name} {n}", "username": "u", "password": "pw", **owner}
            creds.append(api.call("POST", "/credentials", body))
        # No reload since the team was created.
        page.get_by_role("button", name="Team", exact=True).click()
        page.get_by_role("menuitem", name=f"Team {n}").click()
        page.get_by_role("link", name="Credentials", exact=True).click()
        expect(page.get_by_role("link", name=f"own {n}", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=f"shared {n}", exact=True)).to_be_visible()
        expect(page.get_by_role("link", name=f"foreign {n}", exact=True)).to_have_count(0)
    finally:
        for c in creds:
            api.call("DELETE", f"/credentials/{c['id']}")
        for t in teams:
            api.call("DELETE", f"/teams/{t['id']}")
        api.call("DELETE", f"/organizations/{org['id']}")
        page.evaluate("localStorage.removeItem('glodrik.organization'); localStorage.removeItem('glodrik.team')")
        page.goto(ui)


def test_team_switcher(page, ui, api, resources):
    """A team chosen in the sidebar narrows the lists to its objects and owns what's created."""
    team = resources["team"]
    body = {"name": f"other-{resources['n']}", "path": str(HERE / "project"), "team_id": api.team["id"]}
    other = api.call("POST", "/projects", body)  # another team's
    page.goto(f"{ui}/projects")
    page.get_by_role("button", name="Team", exact=True).click()
    page.get_by_role("menuitem", name=team, exact=True).click()
    rows = page.get_by_role("grid").get_by_role("row")
    expect(rows.filter(has_text=resources["project"])).to_have_count(1)
    expect(rows).to_have_count(3)  # the header, the team's one project and the organization's built-in one
    page.goto(f"{ui}/inventories/new")
    expect(page.locator("#i-owner")).to_have_text(team)
    page.get_by_role("button", name="Team", exact=True).click()
    page.get_by_role("menuitem", name="All teams").click()
    page.goto(f"{ui}/projects")
    expect(rows.filter(has_text=other["name"])).to_have_count(1)  # the other teams' projects again
    api.call("DELETE", f"/projects/{other['id']}")


def test_template_credential(page, ui, api, resources):
    """A template's machine credential: chosen in its form, and on its page where each host's comes from."""
    n = resources["n"]
    api.call(
        "POST",
        "/credentials",
        {"name": f"tpl-cred-{n}", "username": "deploy", "password": "not-used", "team_id": resources["team_id"]},
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Creds {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(),
        },
    )
    vault = api.call(
        "POST",
        "/credentials",
        {
            "name": f"tpl-vault-{n}",
            "kind": "vault",
            "username": "prod",
            "password": "not-used",
            "team_id": resources["team_id"],
        },
    )
    page.goto(f"{ui}/templates/{t['id']}/edit")
    team = resources["team"]
    choose(page, "t-credential", f"tpl-cred-{n} {team}")
    choose(page, "t-vault", f"tpl-vault-{n}: prod {team}")  # vault credentials: a list, each vault ID once
    expect(page.get_by_role("grid", name="Vault credentials")).to_contain_text(f"tpl-vault-{n}")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(rf"/templates/{t['id']}$"))
    assert api.call("GET", f"/templates/{t['id']}")["vault_credential_ids"] == [vault["id"]]
    card = page.get_by_role("region", name="Credentials", exact=True)
    expect(card.get_by_role("link", name=f"tpl-cred-{n}")).to_be_visible()
    expect(card.get_by_role("link", name=f"tpl-vault-{n}")).to_be_visible()


SURVEY_YAML = """pages:
  - title: Mood
    questions:
      - variable: mood
        type: choice
        required: true
        choices: [polite, casual]
  - title: Casual
    when: mood == "casual"
    questions:
      - variable: greeting
        type: choice
        default: servus
        choices: [servus, moin]
"""


def test_survey_in_the_form_and_the_launch_wizard(page, ui, api, resources):
    """A survey saved in its editor, then a launch through the wizard: the second
    page shows only for the first answer that asks for it, and the answers reach the play."""
    n = resources["n"]
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Survey {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    path = f"{ui}/templates/{t['id']}"
    page.goto(f"{path}?tab=survey")
    page.get_by_role("button", name="Edit survey").click()
    expect(page).to_have_url(f"{path}/survey/edit")
    page.get_by_role("button", name="YAML", exact=True).click()
    field = page.locator("#t-survey")
    field.fill(SURVEY_YAML.replace('when: mood == "casual"', 'when: mod == "casual"'))
    expect(page.get_by_text(re.compile(r"Line 9: pages\[1\]\.when: unknown variable mod"))).to_be_visible()
    field.fill(SURVEY_YAML)
    expect(page.get_by_role("button", name="Preview launch")).to_be_enabled()
    expect(page.get_by_text("Answers win over the extra variables.", exact=False)).to_have_count(0)
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_url(f"{path}?tab=survey")
    expect(page.get_by_role("region", name="Casual")).to_contain_text('mood == "casual"')

    page.get_by_role("button", name="Launch", exact=True).click()
    wizard = page.get_by_role("dialog")
    wizard.get_by_role("button", name="Next").click()
    expect(wizard.get_by_text("Required")).to_be_visible()  # Next checks the page
    choose(page, "survey-0-0", "polite")
    expect(wizard.get_by_role("button", name="Casual")).to_have_count(0)  # the page isn't asked
    choose(page, "survey-0-0", "casual")
    wizard.get_by_role("button", name="Next").click()
    choose(page, "survey-1-0", "moin")
    wizard.get_by_role("button", name="Next").click()
    expect(wizard.locator("pre, code").first).to_contain_text("greeting: moin")
    wizard.get_by_role("button", name="Launch", exact=True).click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    expect(page.get_by_text("successful", exact=True)).to_be_visible(timeout=120000)
    expect(page.get_by_text("greeting=moin")).to_be_visible()


def test_survey_switch_and_password_default(page, ui, api, resources):
    """A password question's default set in the survey editor: a launch that leaves it empty gets it. Turned off,
    the survey isn't asked at all."""
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Survey default {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
            "survey": {
                "questions": [
                    {"variable": "env", "label": "Environment", "required": True},
                    {"variable": "admin_password", "label": "Admin password", "type": "password", "required": True},
                ]
            },
        },
    )
    path = f"{ui}/templates/{t['id']}"
    page.goto(f"{path}/survey/edit")
    page.get_by_role("treeitem", name="Admin password").click()
    default = page.locator("#survey-question-default")
    expect(default).to_have_attribute("placeholder", "None")
    default.fill("default-pw")
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_url(f"{path}?tab=survey")
    assert api.call("GET", f"/templates/{t['id']}")["survey_password_defaults"] == ["admin_password"]
    page.goto(f"{path}?tab=survey&question=0.1")
    expect(page.get_by_role("region", name="Question details")).to_contain_text("Set")

    page.get_by_role("button", name="Launch", exact=True).click()
    wizard = page.get_by_role("dialog")
    wizard.locator("#survey-0-0").fill("dev")
    expect(wizard.locator("#survey-0-1")).to_have_attribute("placeholder", "Empty for the default")
    wizard.get_by_role("button", name="Next").click()
    wizard.get_by_role("button", name="Launch", exact=True).click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    job = api.call("GET", f"/jobs/{page.url.rsplit('/', 1)[1]}")
    assert job["extra_vars"] == {"env": "dev"} and job["secret_var_names"] == ["admin_password"]

    page.goto(f"{path}?tab=survey")
    page.get_by_role("switch", name="Survey enabled").click(force=True)  # PatternFly draws the toggle over it
    expect(page.get_by_text("The survey is off", exact=False)).to_be_visible()
    page.get_by_role("button", name="Launch", exact=True).click()  # no wizard: straight to the job
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    job = api.call("GET", f"/jobs/{page.url.rsplit('/', 1)[1]}")
    assert job["extra_vars"] == {} and job["secret_var_names"] == []

    page.goto(f"{path}?tab=survey")
    page.get_by_role("switch", name="Survey enabled").click(force=True)
    expect(page.get_by_text("The survey is off", exact=False)).to_have_count(0)
    page.goto(f"{path}/survey/edit")
    page.get_by_role("treeitem", name="Admin password").click()
    expect(default).to_have_attribute("placeholder", "Set: empty keeps it")
    page.get_by_role("button", name="Remove default").click()
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_url(f"{path}?tab=survey")
    assert api.call("GET", f"/templates/{t['id']}")["survey_password_defaults"] == []


def test_inventory_and_secrets_at_launch(page, ui, api, resources):
    """A machine credential that asks its password at launch, on a template without an inventory: the launch wizard
    asks for both; a relaunch asks for the password again."""
    n = resources["n"]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"asks-{n}", "username": "deploy", "password": "stored", "team_id": resources["team_id"]},
    )
    page.goto(f"{ui}/credentials/{cred['id']}/edit")
    page.locator("#c-password-ask").check()
    expect(page.locator("#c-password")).to_have_attribute("placeholder", "Prompt on launch")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(lambda url: not url.endswith("/edit"))
    expect(page.get_by_role("region", name="Login")).to_contain_text("Prompt on launch")
    got = api.call("GET", f"/credentials/{cred['id']}")
    assert got["ask_at_launch"] == ["password"] and not got["has_password"]

    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Any inventory {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "prompts": ["inventory"],
            "credential_id": cred["id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}")
    expect(page.get_by_role("region", name="Job", exact=True)).to_contain_text("chosen at launch")
    page.get_by_role("button", name="Launch", exact=True).click()
    wizard = page.get_by_role("dialog")
    asked = re.compile(r"/asked-credentials$")
    held = []
    page.route(asked, lambda route: held.append(route))
    wizard.locator("#launch-inventory").click()
    with page.expect_request(asked):
        page.get_by_role("option", name=re.compile(rf"^{re.escape(resources['inventory'])}\b")).click()
    # Next before it's known which secrets this inventory asks: it goes on once they are, not past them.
    wizard.get_by_role("button", name="Next").click()
    expect(wizard.get_by_role("button", name="Launch", exact=True)).to_have_count(0)
    for route in held:
        route.continue_()
    page.unroute(asked)
    secret = wizard.locator(f"#launch-secret-{cred['id']}-password")
    expect(secret).to_be_visible()
    wizard.get_by_role("button", name="Next").click()  # refused while empty
    expect(secret).to_be_visible()
    secret.fill("typed-at-launch")
    wizard.get_by_role("button", name="Next").click()
    wizard.get_by_role("button", name="Launch", exact=True).click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    first = page.url.rsplit("/", 1)[1]
    assert api.call("GET", f"/jobs/{first}")["inventory_id"] == resources["inventory_id"]

    page.get_by_role("button", name="Launch again").click()
    dialog = page.get_by_role("dialog", name=f"Relaunch Any inventory {n} #", exact=False)
    expect(dialog.get_by_role("button", name="Relaunch")).to_be_disabled()
    dialog.locator(f"#relaunch-{cred['id']}-password").fill("typed-again")
    dialog.get_by_role("button", name="Relaunch").click()
    page.wait_for_url(lambda url: re.search(r"/jobs/[0-9a-f-]+$", url) is not None and not url.endswith(first))
    assert api.call("GET", f"/jobs/{page.url.rsplit('/', 1)[1]}")["trigger"] == "relaunch"


def test_source_limit_and_verbosity(page, ui, api, resources):
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"Limited {n}", "team_id": resources["team_id"]})
    src = api.call(
        "POST",
        f"/inventories/{inv['id']}/sources",
        {"name": f"limited-{n}", "path": "hosts.yml", "project_id": resources["project_id"]},
    )
    try:
        page.goto(f"{ui}/inventories/{inv['id']}/sources/{src['id']}/edit")
        page.locator("#s-limit").fill("web:!web3")
        choose(page, "s-verbosity", "3 (Debug)")
        page.locator("#s-sync-after").uncheck()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/inventories/{inv['id']}\?tab=sources$"))
        expect(page.get_by_role("grid").get_by_text("web:!web3")).to_be_visible()
        got = api.call("GET", f"/inventories/{inv['id']}/sources/{src['id']}")
        assert (got["limit"], got["verbosity"], got["branch"]) == ("web:!web3", 3, None)
    finally:
        api.call("DELETE", f"/inventories/{inv['id']}")


def test_source_connection_defaults(page, ui, api, resources):
    """A source's machine credential and gateway, for the hosts it reports that get none of their own."""
    n = resources["n"]
    team = resources["team_id"]
    inv = api.call("POST", "/inventories", {"name": f"Defaults {n}", "team_id": team})
    src = api.call(
        "POST",
        f"/inventories/{inv['id']}/sources",
        {"name": f"defaults-{n}", "path": "hosts.yml", "project_id": resources["project_id"]},
    )
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"dmz login {n}", "kind": "ssh", "username": "u", "password": "p", "team_id": team},
    )
    gw = api.call("POST", "/gateways", {"name": f"dmz gw {n}", "address": "192.0.2.80", "team_id": team})
    try:
        page.goto(f"{ui}/inventories/{inv['id']}/sources/{src['id']}/edit")
        page.locator("#s-credential").click()
        page.get_by_role("option", name=re.compile(f"dmz login {n}")).click()
        page.locator("#s-gateway").click()
        page.get_by_role("option", name=re.compile(f"dmz gw {n}")).click()
        page.locator("#s-sync-after").uncheck()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/inventories/{inv['id']}\?tab=sources$"))
        got = api.call("GET", f"/inventories/{inv['id']}/sources/{src['id']}")
        assert (got["credential_id"], got["gateway_id"]) == (cred["id"], gw["id"])
    finally:
        api.call("DELETE", f"/inventories/{inv['id']}")
        api.call("DELETE", f"/gateways/{gw['id']}")
        api.call("DELETE", f"/credentials/{cred['id']}")


def test_worker_zones(page, ui, api, resources):
    """Topology › Zones: an admin makes, renames and deletes a zone; hosts, inventories and sources are set to it."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"Zoned {n}", "team_id": resources["team_id"]})
    host = api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": f"dmz-{n}", "address": "192.0.2.90"})
    src = api.call(
        "POST",
        f"/inventories/{inv['id']}/sources",
        {"name": f"zoned-{n}", "path": "hosts.yml", "project_id": resources["project_id"]},
    )
    zone = f"dmz-{n}"
    try:
        page.goto(f"{ui}/topology?tab=zones")
        page.get_by_role("button", name="New zone").click()
        page.locator("#zone-name").fill(zone)
        page.locator("#zone-description").fill("The DMZ")
        page.get_by_role("button", name="Add zone").click()
        row = page.get_by_role("row").filter(has_text=zone)
        expect(row).to_contain_text("The DMZ")
        row.get_by_role("button", name=f"Edit {zone}").click()
        page.locator("#zone-description").fill("The DMZ segment")
        page.get_by_role("button", name="Save").click()
        expect(row).to_contain_text("The DMZ segment")

        page.goto(f"{ui}/inventories/{inv['id']}/hosts/{host['id']}/edit")
        page.locator("#h-zone").click()
        page.get_by_role("option", name=zone).click()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/hosts/{host['id']}$"))
        expect(page.get_by_text("Worker zone")).to_be_visible()

        page.goto(f"{ui}/inventories/{inv['id']}/edit")
        page.locator("#i-zone").click()
        page.get_by_role("option", name=zone).click()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/inventories/{inv['id']}$"))

        page.goto(f"{ui}/inventories/{inv['id']}/sources/{src['id']}/edit")
        page.locator("#s-zone").click()
        page.get_by_role("option", name=zone).click()
        page.locator("#s-sync-after").uncheck()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/inventories/{inv['id']}\?tab=sources$"))
        zone_id = next(z["id"] for z in api.call("GET", "/zones") if z["name"] == zone)
        assert api.call("GET", f"/inventories/{inv['id']}/hosts/{host['id']}")["zone_id"] == zone_id
        assert api.call("GET", f"/inventories/{inv['id']}")["zone_id"] == zone_id
        assert api.call("GET", f"/inventories/{inv['id']}/sources/{src['id']}")["zone_id"] == zone_id

        api.call("DELETE", f"/inventories/{inv['id']}")
        page.goto(f"{ui}/topology?tab=zones")
        row.get_by_role("button", name=f"More actions for {zone}").click()
        page.get_by_role("menuitem", name="Delete").click()
        page.get_by_role("button", name="Delete zone").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(row).to_have_count(0)
        assert all(z["name"] != zone for z in api.call("GET", "/zones"))
    finally:
        if any(i["id"] == inv["id"] for i in api.call("GET", "/inventories")):
            api.call("DELETE", f"/inventories/{inv['id']}")
        for z in api.call("GET", "/zones"):
            if z["name"] == zone:
                api.call("DELETE", f"/zones/{z['id']}")


def test_fact_cache(page, ui, api, resources):
    """A template with the fact cache (on by default): its second job gets the facts the first stored; the host's
    Facts tab shows them, finds them, lists what changed and clears them."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"facts-{n}", "team_id": resources["team_id"]})
    host = api.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": f"box-{n}", "address": "192.0.2.43", "vars": {"ansible_connection": "local"}},
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Facts {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": inv["id"],
            "playbook": "facts.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}/edit")
    expect(page.get_by_role("checkbox", name="Fact cache")).to_be_checked()
    for _ in range(2):
        job = api.call("POST", f"/templates/{t['id']}/launch", {})
        assert api.wait_finished(job["id"])["status"] == "successful"

    page.goto(f"{ui}/inventories/{inv['id']}/hosts/{host['id']}?tab=facts")
    summary = page.get_by_role("region", name="Summary")
    expect(summary.get_by_role("link", name=f"Job #{job['number']}")).to_be_visible()
    expect(summary).to_contain_text("Operating system")
    facts = page.get_by_role("region", name="All facts")
    facts.get_by_label("Search facts").fill("glodrik_test_runs")
    expect(facts).to_contain_text("1 found")
    expect(facts.get_by_role("treeitem")).to_have_text("glodrik_test_runs: 2")
    changes = page.get_by_role("region", name="Changes", exact=True)
    expect(changes.get_by_role("link", name=f"Job #{job['number']}")).to_be_visible()
    expect(changes.get_by_role("row", name=re.compile(r"glodrik_test_runs\s+1\s+2"))).to_be_visible()

    summary.get_by_role("button", name="Clear facts").click()
    page.get_by_role("dialog").get_by_role("button", name="Clear facts").click()
    expect(page.get_by_role("heading", name="No facts")).to_be_visible()
    expect(changes).to_contain_text("glodrik_test_runs")


def test_run_commands(page, ui, api, resources):
    """Every team's Run commands: a host selected on the inventory's Hosts tab, the wizard with the limit filled in,
    the module and the command, then the job with the command's output. Its fixed fields stay locked on the form."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"commands-{n}", "team_id": resources["team_id"]})
    for name in (f"one-{n}", f"two-{n}"):
        api.call(
            "POST",
            f"/inventories/{inv['id']}/hosts",
            {"name": name, "address": "192.0.2.44", "vars": {"ansible_connection": "local"}},
        )
    [t] = api.call("GET", f"/templates?team={resources['team_id']}&built_in=run_commands")
    api.call("PATCH", f"/templates/{t['id']}", {"execution_environment_id": api.ee(EE)})

    page.goto(f"{ui}/templates/{t['id']}/edit")
    expect(page.locator("#t-name")).to_be_disabled()
    expect(page.locator("#t-playbook")).to_be_disabled()
    expect(page.get_by_role("button", name="Inventory: prompt on launch")).to_have_attribute("aria-pressed", "true")

    # Always there: in the list and its rows, before anything is selected.
    page.goto(f"{ui}/inventories?q=commands-{n}")
    expect(page.locator(".glodrik-panel").get_by_role("button", name="Run commands", exact=True)).to_be_visible()
    expect(page.get_by_role("button", name=f"Run commands commands-{n}")).to_be_visible()
    page.goto(f"{ui}/inventories/{inv['id']}?tab=hosts")
    expect(page.locator(".glodrik-panel").get_by_role("button", name="Run commands", exact=True)).to_be_visible()
    page.get_by_role("row", name=re.compile(f"one-{n}")).get_by_role("checkbox").check()
    page.get_by_role("button", name="Run commands on 1 selected").click()
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("#launch-limit")).to_have_value(f"one-{n}")
    dialog.get_by_role("button", name="Next").click()
    dialog.locator("#survey-0-0").click()
    page.get_by_role("option", name="shell", exact=True).click()
    dialog.locator("#survey-0-1").fill("echo ran-$((20 + 3))")
    dialog.get_by_role("button", name="Next").click()
    dialog.get_by_role("button", name="Launch").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    expect(page.get_by_text("successful", exact=True)).to_be_visible(timeout=120000)
    expect(page.locator(".pf-v6-c-log-viewer")).to_contain_text("ran-23", timeout=30000)
    assert [h["host"] for h in api.call("GET", f"/jobs/{page.url.rsplit('/', 1)[1]}/hosts")] == [f"one-{n}"]


def test_remove_permissions(page, ui, api, resources):
    """Edit and remove inherited permissions, then clear the overrides through Edit."""
    n = resources["n"]
    group = api.call("POST", "/groups", {"organization_id": api.team["organization_id"], "name": f"Operators {n}"})
    grant = {"group_id": group["id"], "role": "operator", "scope_type": "team", "scope_id": resources["team_id"]}
    api.call("POST", "/grants", grant)
    [t] = api.call("GET", f"/templates?team={resources['team_id']}&built_in=run_commands")

    page.goto(f"{ui}/templates/{t['id']}?tab=permissions")
    assignment = page.get_by_role("row").filter(has_text=f"Operators {n}")
    assignment.get_by_role("button", name=f"Edit Operators {n}").click()
    dialog = page.get_by_role("dialog", name="Edit permissions")
    expect(dialog.get_by_label("Run", exact=True)).to_be_checked()
    dialog.get_by_label("Run", exact=True).uncheck()
    dialog.get_by_role("button", name="Save").click()
    expect(assignment.get_by_role("gridcell", name="View", exact=True)).to_be_visible()
    expect(assignment.get_by_text("Operator", exact=True)).to_have_count(0)
    [removal] = [
        g for g in api.call("GET", f"/grants?scope_type=template&scope_id={t['id']}") if g["group_id"] == group["id"]
    ]
    assert (removal["role"], removal["removes"]) == ("removal", ["run"])

    assignment.get_by_role("button", name=f"More actions for Operators {n}").click()
    page.get_by_role("menuitem", name="Remove", exact=True).click()
    page.get_by_role("dialog", name="Remove permissions?").get_by_role("button", name="Remove", exact=True).click()
    expect(assignment.get_by_text("No permissions", exact=True)).to_be_visible()
    assignment.get_by_role("button", name=f"More actions for Operators {n}").click()
    delete = page.get_by_role("menuitem", name=re.compile(r"^Delete"))
    expect(delete).to_be_disabled()
    expect(delete).to_contain_text("This restriction blocks inherited access.")
    page.keyboard.press("Escape")

    assignment.get_by_role("button", name=f"Edit Operators {n}").click()
    dialog = page.get_by_role("dialog", name="Edit permissions")
    dialog.get_by_label("View", exact=True).check()
    dialog.get_by_label("Run", exact=True).check()
    dialog.get_by_role("button", name="Save").click()
    expect(assignment.get_by_text("Operator", exact=True)).to_be_visible()

    # A local override can still be cleared through Edit after its inherited role is gone.
    api.call(
        "POST",
        "/grants",
        {**grant, "role": "removal", "removes": ["run"], "scope_type": "template", "scope_id": t["id"]},
    )
    [role] = [
        g
        for g in api.call("GET", f"/grants?scope_type=team&scope_id={resources['team_id']}")
        if g["group_id"] == group["id"]
    ]
    api.call("DELETE", f"/grants/{role['id']}")
    page.reload()
    expect(assignment.get_by_text("No permissions", exact=True)).to_be_visible()
    assignment.get_by_role("button", name=f"More actions for Operators {n}").click()
    expect(page.get_by_role("menuitem", name="Delete", exact=True)).to_be_visible()
    page.keyboard.press("Escape")
    assignment.get_by_role("button", name=f"Edit Operators {n}").click()
    dialog = page.get_by_role("dialog", name="Edit permissions")
    dialog.get_by_label("Use inherited permissions").check()
    dialog.get_by_role("button", name="Save").click()
    expect(assignment).to_have_count(0)


def test_visual_survey_editor(page, ui, api, resources):
    name = f"Visual survey {resources['n']}"
    saved = api.call(
        "POST",
        "/templates",
        {
            "name": name,
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    endpoint = f"/templates/{saved['id']}"
    page.goto(f"{ui}{endpoint}/survey/edit")
    page.get_by_role("button", name="Add section", exact=True).click()
    page.locator("#survey-section-title").fill("Deployment")
    page.get_by_role("button", name="Add question", exact=True).click()
    page.locator("#survey-question-variable").fill("platform")
    page.locator("#survey-question-label").fill("Cloud provider")
    page.locator("#survey-question-type").click()
    page.get_by_text("Choice", exact=True).click()
    page.locator("#survey-question-required").check()
    page.get_by_role("button", name="Add choice", exact=True).click()
    page.get_by_label("Value of choice 1").fill("aws")
    page.get_by_label("Label of choice 1").fill("AWS")
    page.get_by_role("button", name="Add choice", exact=True).click()
    page.get_by_label("Value of choice 2").fill("vmware")
    page.get_by_label("Label of choice 2").fill("VMware")
    page.get_by_role("button", name="Move choice 2 up", exact=True).click()
    expect(page.get_by_label("Value of choice 1")).to_have_value("vmware")

    page.get_by_role("button", name="YAML", exact=True).click()
    field = page.get_by_role("textbox", name="Survey YAML")
    yaml = field.input_value()
    assert yaml.index("vmware") < yaml.index("aws")
    page.get_by_role("button", name="Visual", exact=True).click()
    page.get_by_role("button", name="YAML", exact=True).click()
    expect(field).to_have_value(yaml)
    field.fill("pages: [")
    page.get_by_role("button", name="Visual", exact=True).click()
    expect(page.get_by_role("heading", name=re.compile("This draft can’t be edited visually"))).to_be_visible()
    expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
    page.get_by_role("button", name="YAML", exact=True).click()
    expect(field).to_have_value("pages: [")
    field.fill(f"# Deploy options\n{yaml}")
    page.get_by_role("button", name="Visual", exact=True).click()

    page.get_by_role("button", name="Add section", exact=True).click()
    page.locator("#survey-section-title").fill("AWS")
    condition = 'platform == "aws"\nand platform is defined'
    page.locator("textarea#survey-section-when").fill(condition)
    page.get_by_role("button", name="Add question", exact=True).click()
    page.locator("#survey-question-variable").fill("region")
    page.locator("#survey-question-default").fill("eu-central-1")
    page.get_by_role("treeitem", name="Deployment", exact=True).click()
    page.get_by_role("button", name="Add question", exact=True).click()
    page.get_by_role("button", name="Remove question", exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Remove question", exact=True).click()
    page.get_by_role("button", name="YAML", exact=True).click()
    expect(field).to_have_value(re.compile(r"^# Deploy options"))
    page.get_by_role("button", name="Visual", exact=True).click()
    page.get_by_role("button", name="Preview launch").click()
    expect(page.get_by_role("dialog", name=f"Preview of {name}")).to_be_visible()
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Save changes").click()
    expect(page).to_have_url(f"{ui}{endpoint}?tab=survey")
    template = api.call("GET", endpoint)
    assert template["survey_source"].startswith("# Deploy options")
    pages = template["survey"]["pages"]
    assert len(pages[0]["questions"]) == 1
    assert [c["value"] for c in pages[0]["questions"][0]["choices"]] == ["vmware", "aws"]
    assert pages[1]["when"] == condition
    assert pages[1]["questions"][0]["default"] == "eu-central-1"


def test_survey_overview(page, ui, api, resources):
    """Inspect a saved survey's branches and question details without launching a job."""
    name = f"Survey visibility {resources['n']}"
    saved = api.call(
        "POST",
        "/templates",
        {
            "name": name,
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
            "survey": {
                "pages": [
                    {
                        "title": "Platform",
                        "questions": [
                            {
                                "variable": "platform",
                                "label": "Where should the server run?",
                                "type": "choice",
                                "required": True,
                                "choices": [
                                    {"label": "AWS", "value": "aws"},
                                    {"label": "Azure", "value": "azure"},
                                    {"label": "VMware", "value": "vmware"},
                                ],
                            }
                        ],
                    },
                    {
                        "title": "AWS",
                        "when": 'platform == "aws"',
                        "questions": [
                            {
                                "variable": "region",
                                "type": "choice",
                                "default": "eu-central-1",
                                "choices": ["eu-central-1", "us-east-1"],
                            },
                            {
                                "variable": "instance_type",
                                "type": "choice",
                                "choices": ["small", {"value": "large", "when": 'region == "eu-central-1"'}],
                            },
                            {"variable": "subnet", "label": "Subnet", "when": 'region == "eu-central-1"'},
                            {
                                "variable": "security_group",
                                "label": "Security group",
                                "when": 'region == "eu-central-1"',
                            },
                        ],
                    },
                    {
                        "title": "Azure",
                        "when": 'platform == "azure"',
                        "questions": [{"variable": "location", "required": True}],
                    },
                    {
                        "title": "VMware",
                        "when": 'platform == "vmware"',
                        "questions": [
                            {"variable": "datastore", "required": True},
                            {
                                "variable": "cpus",
                                "type": "integer",
                                "default": 2,
                                "min": 1,
                                "max": 16,
                                "when": "datastore is defined",
                            },
                        ],
                    },
                    {"title": "Storage", "questions": [{"variable": "disk_size", "type": "integer"}]},
                    {
                        "title": "Access",
                        "questions": [{"variable": "admin_password", "label": "Admin password", "type": "password"}],
                    },
                ]
            },
        },
    )
    path = f"{ui}/templates/{saved['id']}"
    page.goto(f"{path}?tab=survey")
    page.set_viewport_size({"width": 1586, "height": 992})
    try:
        expect(page.get_by_text("10 questions · 6 sections")).to_be_visible()
        visible = page.get_by_role("region", name="Visibility map")
        expect(visible.get_by_role("region", name="AWS")).to_contain_text('platform == "aws"')
        expect(visible.get_by_role("region", name="Access")).not_to_contain_text("Always visible")
        expect(visible.locator(".glodrik-survey-otherwise")).to_have_count(0)  # a required choice, all values covered
        expect(visible.get_by_role("region", name="AWS").locator(".glodrik-tags").first).to_contain_text("us-east-1")
        assert visible.locator(".glodrik-survey-question-text").evaluate_all(
            'rows => rows.every(row => getComputedStyle(row).display === "grid")'
        )
        paths = visible.locator(".glodrik-survey-paths")
        expect(paths.locator(".glodrik-survey-continuation-arrow")).to_have_count(2)
        expect(paths).to_be_visible()
        expect(visible.get_by_role("region", name="Access").locator(".glodrik-survey-branch-arrow")).to_have_count(0)
        first = visible.get_by_role("button", name=re.compile(r"^Where should the server run"))
        first.click()
        expect(page).to_have_url(re.compile(r"question=0\.0"))
        details = page.get_by_role("region", name="Question details")
        expect(details.locator(".glodrik-badge-success")).to_have_text("true")
        expect(details.get_by_role("region", name="Choices")).to_contain_text("VMware")
        controls = details.get_by_role("region", name="Controls visibility of")
        expect(controls).to_contain_text('platform == "vmware"')
        if artifacts := getattr(page, "survey_artifacts", None):
            page.screenshot(path=artifacts / "survey-dark.png")
            visible.get_by_role("region", name="Access").scroll_into_view_if_needed()
            page.screenshot(path=artifacts / "survey-flow-dark.png")
        controls.get_by_role("link", name="AWS").click()
        expect(page).to_have_url(re.compile(r"question=1\.0"))
        expect(details).to_contain_text("eu-central-1")
        expect(details.locator(".glodrik-badge-neutral")).to_have_text("false")
        expect(details.get_by_role("region", name="Visibility", exact=True)).to_contain_text('platform == "aws"')
        inset = visible.get_by_role("group", name='If region == "eu-central-1"')
        expect(inset.get_by_role("button")).to_have_count(2)
        expect(inset.get_by_role("button", name=re.compile(r"^Subnet"))).not_to_contain_text("If")
        inset.get_by_role("button", name=re.compile(r"^Security group")).click()
        expect(page).to_have_url(re.compile(r"question=1\.3"))
        expect(details.get_by_role("region", name="Visibility", exact=True)).to_contain_text('region == "eu-central-1"')
        if artifacts := getattr(page, "survey_artifacts", None):
            page.screenshot(path=artifacts / "survey-inset-dark.png")
        inset.get_by_role("link", name='region == "eu-central-1"').click()
        expect(page).to_have_url(re.compile(r"question=1\.0"))
        single = visible.get_by_role("group", name="If datastore is defined")
        expect(single.get_by_role("button")).to_have_count(1)
        single.get_by_role("button", name=re.compile(r"^cpus")).click()
        expect(page).to_have_url(re.compile(r"question=3\.1"))
        single.get_by_role("link", name="datastore is defined").click()
        expect(page).to_have_url(re.compile(r"question=3\.0"))
        page.get_by_role("button", name="List", exact=True).click()
        expect(page).to_have_url(re.compile(r"view=list"))
        expect(details).to_be_visible()
        page.get_by_role("textbox", name="Find a question").fill("cpus")
        table = page.get_by_role("grid", name="Survey questions")
        expect(table.get_by_role("row")).to_have_count(2)
        table.get_by_role("button", name="cpus", exact=True).click()
        expect(details).to_contain_text("Maximum")
        expect(details).to_contain_text("16")
        details.get_by_role("button", name="Close the details").click()
        expect(details).to_have_count(0)
        page.get_by_role("button", name="Preview launch").click()
        preview = page.get_by_role("dialog", name=f"Preview of {name}")
        expect(preview.get_by_role("heading", name=f"Preview of {name}")).to_be_visible()
        close = preview.get_by_role("button", name="Close", exact=True)
        expect(close).to_have_count(1)
        if artifacts := getattr(page, "survey_artifacts", None):
            preview.screenshot(path=artifacts / "survey-preview-dark.png")
        close.click()
        expect(preview).to_be_hidden()
        page.get_by_role("button", name="Preview launch").click()
        choose(page, "survey-0-0", "AWS")
        preview.get_by_role("button", name="Next", exact=True).click()
        expect(preview.locator("#survey-1-0")).to_be_visible()
        preview.get_by_role("button", name="Next", exact=True).click()
        preview.get_by_role("button", name="Next", exact=True).click()
        preview_field = preview.get_by_label("Admin password", exact=True)
        preview_field_height = preview_field.evaluate("el => el.getBoundingClientRect().height")
        preview.get_by_role("button", name="Next", exact=True).click()
        expect(preview.get_by_text("A launch would set these variables.")).to_be_visible()
        expect(preview.get_by_role("button", name="Cancel")).to_have_count(0)
        preview.get_by_role("button", name="Done").click()
        expect(preview).to_be_hidden()
        expect(page).to_have_url(re.compile(rf"{path}\?tab=survey"))
        page.get_by_role("button", name="Preview launch").click()
        page.keyboard.press("Escape")
        expect(preview).to_be_hidden()
        page.get_by_role("button", name="Edit survey").click()
        expect(page).to_have_url(f"{path}/survey/edit")
        expect(page.get_by_role("heading", name="Edit survey")).to_be_visible()
        expect(page.get_by_role("tree", name="Sections and questions")).to_be_visible()
        assert page.get_by_role("region", name="Sections").evaluate("el => el.parentElement.clientWidth") > 960
        page.get_by_role("treeitem", name="Where should the server run?", exact=True).click()
        assert (
            page.locator("#survey-question-label").evaluate("el => el.getBoundingClientRect().height")
            == preview_field_height
        )
        expect(page.locator("textarea#survey-question-when")).to_have_attribute("rows", "1")
        page.set_viewport_size({"width": 1586, "height": 700})
        expect(page.get_by_role("button", name="Add question")).to_be_in_viewport(ratio=1)
        expect(page.get_by_role("button", name="Save changes")).to_be_in_viewport(ratio=1)
        for panel in (".glodrik-survey-editor-outline", ".glodrik-survey-editor-settings"):
            assert page.locator(panel).evaluate("el => el.scrollHeight > el.clientHeight")
        page.wait_for_function(
            "() => { const main = document.querySelector('main'); return main.scrollHeight <= main.clientHeight + 1; }"
        )
        page.set_viewport_size({"width": 1586, "height": 992})
        page.get_by_role("button", name="YAML", exact=True).click()
        expect(page.get_by_role("textbox", name="Survey YAML")).to_have_value(re.compile("platform"))
        expect(page.get_by_role("button", name="Save changes")).to_be_enabled()
        if artifacts := getattr(page, "survey_artifacts", None):
            page.get_by_role("button", name="Visual", exact=True).click()
            page.get_by_role("treeitem", name="Where should the server run?", exact=True).click()
            page.screenshot(path=artifacts / "survey-editor-dark.png")
        page.get_by_role("button", name="Cancel", exact=True).click()
        expect(page).to_have_url(f"{path}?tab=survey")
        page.get_by_role("button", name="Switch to light theme").click()
        if artifacts := getattr(page, "survey_artifacts", None):
            page.get_by_role("button", name="Edit survey").click()
            expect(page.get_by_role("button", name="Save changes")).to_be_enabled()
            page.get_by_role("treeitem", name="Where should the server run?", exact=True).click()
            page.screenshot(path=artifacts / "survey-editor-light.png")
            page.get_by_role("button", name="Cancel", exact=True).click()
            page.get_by_role("button", name="Preview launch").click()
            preview.screenshot(path=artifacts / "survey-preview-light.png")
            close.click()
        first.click()
        expect(details).to_be_visible()
        assert first.locator("strong").evaluate(r"""el => {
            const channels = getComputedStyle(el).color.match(/\d+/g).map(Number);
            return Math.max(...channels.slice(0, 3)) < 100;
        }""")
        if artifacts := getattr(page, "survey_artifacts", None):
            page.screenshot(path=artifacts / "survey-light.png")
            inset.scroll_into_view_if_needed()
            page.screenshot(path=artifacts / "survey-inset-light.png")
            visible.get_by_role("region", name="Access").scroll_into_view_if_needed()
            page.screenshot(path=artifacts / "survey-flow-light.png")
        page.set_viewport_size({"width": 390, "height": 850})
        page.wait_for_function(
            "() => { const main = document.querySelector('main'); return main.scrollWidth <= main.clientWidth + 1; }"
        )
        expect(paths).to_be_hidden()
        expect(visible.get_by_role("region", name="AWS").get_by_role("link", name='platform == "aws"')).to_be_visible()
        expect(inset.get_by_role("link", name='region == "eu-central-1"')).to_be_visible()
        expect(single.get_by_role("link", name="datastore is defined")).to_be_visible()
        first.click()
        first.click()
        expect(details.get_by_role("heading", name="Question details")).to_be_in_viewport()
        details.get_by_role("button", name="Close the details").click()
        expect(first).to_be_focused()
        page.get_by_role("button", name="Edit survey").click()
        expect(page.locator("textarea#survey-section-when")).to_be_visible()
        page.wait_for_function(
            "() => { const main = document.querySelector('main'); return main.scrollWidth <= main.clientWidth + 1; }"
        )
    finally:
        page.set_viewport_size({"width": 1400, "height": 900})
        dark = page.get_by_role("button", name="Switch to dark theme")
        if dark.is_visible():
            dark.click()


def test_schedule_form_and_list(page, ui, api, resources):
    """A schedule made in its form from a template's Schedules tab: the next runs show while the rule is
    typed, the list shows it, and its switch pauses it."""
    schedules = page.get_by_role("grid", name="Schedules", exact=True)  # not the Recent changes below it
    n = resources["n"]
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Scheduled {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}?tab=schedules")
    # Without schedules the tab looks the same: planned runs, the list saying none are configured.
    expect(page.get_by_role("region", name="Planned runs")).to_contain_text("0 runs")
    expect(page.get_by_text("No schedules yet")).to_be_visible()
    page.get_by_role("button", name="New schedule").first.click()
    page.locator("#s-name").fill(f"Nightly {n}")
    page.locator("#s-frequency").click()
    page.get_by_role("option", name="Monthly").click()
    page.locator("#s-month-weekday").check()
    page.locator("#s-nth").click()
    page.get_by_role("option", name="the last").click()
    page.locator("#s-nth-weekday").click()
    page.get_by_role("option", name="Friday").click()
    page.locator("#s-timezone").fill("vienna")  # the time zones narrow to what's typed
    page.get_by_role("option", name="Europe/Vienna").click()
    runs = page.get_by_role("region", name="Next runs")
    expect(runs).to_contain_text("Every month on the last Friday at 03:00")
    page.locator("#s-times").fill("25:00")
    expect(page.get_by_role("button", name="Create schedule")).to_be_disabled()
    page.locator("#s-times").fill("22:15")
    expect(runs).to_contain_text("at 22:15")
    page.get_by_role("button", name="Create schedule").click()
    page.wait_for_url(re.compile(rf"/templates/{t['id']}\?tab=schedules$"))
    expect(row(schedules, f"Nightly {n}")).to_contain_text("the last Friday at 22:15")
    page.get_by_role("switch", name=f"Nightly {n} active").click(force=True)  # PatternFly draws the toggle over it
    expect(row(schedules, f"Nightly {n}")).to_contain_text("paused")
    # Planned runs: the next seven days of the enabled schedules; a day narrows the list to those running on it.
    today = datetime.now(UTC).date().isoformat()
    api.call(
        "POST",
        "/schedules",
        {
            "name": f"Daily {n}",
            "template_id": t["id"],
            "timezone": "UTC",
            "rule": {"frequency": "days", "start": f"{today}T00:30"},
        },
    )
    page.reload()
    planned = page.get_by_role("region", name="Planned runs")
    expect(planned).to_contain_text(f"Daily {n}")
    planned.get_by_role("button").filter(has_text=f"Daily {n}").first.click()
    expect(row(schedules, f"Daily {n}")).to_be_visible()
    expect(schedules.get_by_role("row").filter(has_text=f"Nightly {n}")).to_have_count(0)  # paused: never planned
    page.get_by_role("button", name="Clear all filters").click()
    expect(row(schedules, f"Nightly {n}")).to_be_visible()
    expect(page.locator(".glodrik-schedule-name .glodrik-tone-automation")).to_have_count(2)
    expect(page.get_by_role("region", name="Recent changes")).to_contain_text(f"Nightly {n}")  # the tab's own changes
    # A row opens nothing; edited (the pencil) from the tab, the form goes back to the tab, through the template
    # in the breadcrumb.
    expect(row(schedules, f"Daily {n}").get_by_role("link", name=f"Daily {n}", exact=True)).to_have_count(0)
    row_action(schedules, f"Daily {n}", "Edit")
    expect(page.get_by_role("navigation", name="Current section")).to_contain_text(f"Scheduled {n}")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(rf"/templates/{t['id']}\?tab=schedules$"))
    page.get_by_role("link", name="Schedules", exact=True).click()
    expect(row(schedules, f"Nightly {n}")).to_contain_text(f"Scheduled {n}")


def test_notifications_on_the_organization_and_a_team(page, ui, resources):
    """The organization's and a team's Notifications tabs load, with their recent changes."""
    for url in (f"{ui}/organization?tab=notifications", f"{ui}/teams/{resources['team_id']}?tab=notifications"):
        page.goto(url)
        expect(page.get_by_role("heading", name="Recent changes")).to_be_visible()
        expect(page.locator("main .pf-v6-c-alert.pf-m-danger")).to_have_count(0)


def test_notifications_on_a_template(page, ui, api, resources):
    """A notifier attached on a template's page, its events chosen there, seen from the notifier, and its mail
    previewed."""
    n = resources["n"]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"mail-{n}", "kind": "smtp", "url": "smtp+insecure://127.0.0.1:2", "team_id": resources["team_id"]},
    )
    notifier = api.call(
        "POST",
        "/notifiers",
        {
            "name": f"ops-{n}",
            "credential_id": cred["id"],
            "team_id": resources["team_id"],
            "sender": "glodrik@example.com",
            "recipients": ["ops@example.com"],
        },
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Notified {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}")
    page.get_by_role("tab", name="Notifications").click()
    expect(page).to_have_url(re.compile(r"tab=notifications"))
    card = page.locator("main")
    # The tab: notifiers per event as tiles, then the list; added notifiers start with "Failed".
    expect(card.get_by_text("No notifiers attached")).to_be_visible()
    card.get_by_role("button", name="Add notifier").click()
    page.get_by_role("option", name=re.compile(f"ops-{n}")).click()
    expect(card.get_by_label(f"Failed to ops-{n}")).to_be_checked()
    card.get_by_label(f"Started to ops-{n}").click()
    expect(card.get_by_label(f"Started to ops-{n}")).to_be_checked()
    tiles = page.get_by_role("region", name="Notifiers per event")
    expect(tiles.get_by_role("button", name="Failed: 1 notifier")).to_be_visible()
    tiles.get_by_role("button", name="Succeeded: 0 notifiers").click()  # a tile is the Event filter
    expect(card.get_by_text("No notifier matches")).to_be_visible()
    tiles.get_by_role("button", name="Succeeded: 0 notifiers").click()
    # The notifier's page: where it's attached, for which events.
    card.get_by_role("link", name=f"ops-{n}").click()
    page.wait_for_url(re.compile(r"/notifications/[0-9a-f-]+$"))
    expect(page.get_by_role("heading", name=f"ops-{n}", level=1)).to_be_visible()
    expect(page.get_by_role("region", name="Attached to")).to_contain_text("Failed, Started")
    # The mail as it would be sent: HTML in a sandboxed frame, and its plain text.
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Preview the mail").click()
    preview = page.get_by_role("dialog", name="Preview the mail")
    expect(preview).to_contain_text("Subject: [Glodrik]")
    expect(page.frame_locator("iframe[title='Mail preview']").get_by_text("AUTOMATION REPORT")).to_be_visible()
    preview.get_by_role("button", name="Plain text").click()
    expect(preview.locator("pre")).to_contain_text("You receive this")
    preview.get_by_role("button", name="Close").click()
    # Removing it from the template asks first, naming the notifier and what stops; the notifier stays.
    page.goto(f"{ui}/templates/{t['id']}?tab=notifications")
    row_action(page, f"ops-{n}", "Remove")
    confirm = page.get_by_role("dialog", name="Remove notification?")
    expect(confirm.get_by_role("list", name="Notifier")).to_contain_text(f"ops-{n}")
    expect(confirm).to_contain_text("Failed, Started")
    confirm.get_by_role("button", name="Remove notification").click()
    expect(card.get_by_text("No notifiers attached")).to_be_visible()
    # Attached to the template's team, it shows here too: read-only, with where it's set.
    sub = api.call(
        "POST",
        "/notification-subscriptions",
        {"notifier_id": notifier["id"], "scope_type": "team", "scope_id": resources["team_id"], "events": ["failed"]},
    )
    page.reload()
    inherited = row(page.get_by_role("grid", name="Notifications", exact=True), f"ops-{n}")  # not Recent changes
    expect(inherited).to_contain_text("Team · ")
    expect(inherited.get_by_label(f"Failed to ops-{n}")).to_be_disabled()
    expect(inherited.get_by_role("button", name=re.compile(r"^(Kebab toggle|More actions for )"))).to_have_count(0)
    api.call("DELETE", f"/notification-subscriptions/{sub['id']}")


def test_a_teams_notifier(page, ui, api, resources):
    """A Teams notifier made in the form: a Workflows URL only (stored, not shown), and its card previewed."""
    n = resources["n"]
    page.goto(f"{ui}/notifications")
    expect(page.get_by_role("region", name="Notifiers by type")).to_be_visible()
    page.get_by_role("button", name="New notifier").first.click()
    expect(page.get_by_role("heading", name="New notifier", level=1)).to_be_visible()
    choose(page, "n-kind", "Microsoft Teams")
    page.locator("#n-name").fill(f"teams-{n}")
    choose(page, "n-owner", resources["team"])
    page.locator("#n-webhook").fill("https://intranet.example.com/hook")
    expect(page.get_by_text("Not a Workflows webhook URL")).to_be_visible()
    expect(page.get_by_role("button", name="Create notifier")).to_be_disabled()
    page.locator("#n-webhook").fill(
        "https://prod-12.westeurope.logic.azure.com:443/workflows/x/triggers/manual/paths/invoke?sig=s"
    )
    page.get_by_role("button", name="Create notifier").click()
    page.wait_for_url(re.compile(r"/notifications/[0-9a-f-]+$"))
    channel = page.get_by_role("region", name="Teams channel")
    expect(channel).to_contain_text("Microsoft Teams")
    expect(channel).to_contain_text("prod-12.westeurope.logic.azure.com")
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Preview the message").click()
    preview = page.get_by_role("dialog", name="Preview the message")
    expect(preview.locator(".glodrik-ac-card")).to_contain_text("GLODRIK")
    preview.get_by_role("button", name="Close").click()
    page.get_by_role("tab", name="Jobs").click()
    expect(page.get_by_text("No job runs in this period")).to_be_visible()
    page.get_by_role("tab", name="Deliveries").click()
    expect(page.get_by_text("Nothing sent yet")).to_be_visible()
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Delete notifier").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete notifier").click()
    page.wait_for_url(re.compile(r"/notifications$"))
    expect(page.get_by_role("link", name=f"teams-{n}", exact=True)).to_have_count(0)


def test_a_slack_notifier(page, ui, api, resources):
    """A Slack notifier made in the form: an incoming webhook URL only, and its message previewed."""
    n = resources["n"]
    page.goto(f"{ui}/notifications/new")
    choose(page, "n-kind", "Slack")
    page.locator("#n-name").fill(f"slack-{n}")
    choose(page, "n-owner", resources["team"])
    page.locator("#n-webhook").fill("https://prod-12.westeurope.logic.azure.com/workflows/x")
    expect(page.get_by_role("button", name="Create notifier")).to_be_disabled()
    page.locator("#n-webhook").fill("https://hooks.slack.com/services/T0001/B0002/secret")
    page.get_by_role("button", name="Create notifier").click()
    page.wait_for_url(re.compile(r"/notifications/[0-9a-f-]+$"))
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Preview the message").click()
    preview = page.get_by_role("dialog", name="Preview the message")
    expect(preview.locator(".glodrik-slack-header")).to_be_visible()
    preview.get_by_role("button", name="Close").click()
    # Editing: the stored webhook is locked, so saving without unlocking keeps it.
    page.get_by_role("button", name="Edit notifier").click()
    expect(page.locator("#n-webhook")).to_have_value("ENCRYPTED")
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(r"/notifications/[0-9a-f-]+$"))
    # In the list: where it posts, nothing sent yet; the Deliveries legend filters by what was sent.
    page.goto(f"{ui}/notifications?q=slack-{n}")
    expect(row(page, f"slack-{n}")).to_contain_text("hooks.slack.com/T0001")
    expect(row(page, f"slack-{n}")).to_contain_text("Nothing")
    deliveries = page.get_by_role("region", name="Deliveries")
    deliveries.get_by_text(re.compile(r"^Failed")).click()
    expect(page.get_by_role("link", name=f"slack-{n}", exact=True)).to_have_count(0)
    deliveries.get_by_text(re.compile(r"^Failed")).click()
    expect(page.get_by_role("link", name=f"slack-{n}", exact=True)).to_be_visible()
    row_action(page, f"slack-{n}", "Delete")
    page.get_by_role("dialog").get_by_role("button", name="Delete notifier").click()
    expect(page.get_by_role("row").filter(has_text=f"slack-{n}")).to_have_count(0)


def test_api_tokens(page, ui, api):
    """A personal API token from the account menu: shown once with how to get the CLI, usable, revocable."""
    n = uuid.uuid4().hex[:6]
    page.goto(f"{ui}/templates")
    page.get_by_role("button", name="Account").click()
    page.get_by_role("menuitem", name="API tokens").click()
    dialog = page.get_by_role("dialog", name="API tokens")
    dialog.get_by_label("Name").fill(f"laptop-{n}")
    choose(page, "pat-expiry", "30 days")
    dialog.get_by_role("button", name="Create token").click()
    expect(dialog).to_contain_text("isn't shown again")
    expect(dialog).to_contain_text(f"{ui}/api/cli/glodrik.pyz")
    token = re.search(r"glodrik_pat_[A-Za-z0-9_-]+", dialog.inner_text())[0]
    req = urllib.request.Request(f"{api.url}/api/me", headers={"Authorization": f"Bearer {token}"})
    with urllib.request.urlopen(req, timeout=30) as r:
        assert r.status == 200
    row(dialog, f"laptop-{n}").get_by_role("button", name=f"More actions for laptop-{n}").click()  # the row's menu
    page.get_by_role("menuitem", name="Revoke token").click()  # asking first
    page.get_by_role("dialog", name="Revoke token?").get_by_role("button", name="Revoke token").click()
    expect(row(dialog, f"laptop-{n}")).to_have_count(0)
    dialog.get_by_role("button", name="Close", exact=True).first.click()  # the dialog's close icon


def test_default_credentials(page, ui, api, resources):
    """The organization's Defaults tab: the organization first, then its teams (a team's credential greyed
    out with why in the organization's menu); a team's default machine
    and vault credentials set with the row's Edit, the organization's default vault credentials of other vault IDs
    beside them; a template of the team shows the defaults its jobs also get."""
    n, team = resources["n"], resources["team"]
    org = api.team["organization_id"]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"default-{n}", "username": "deploy", "password": "not-used", "team_id": resources["team_id"]},
    )
    vault = api.call(
        "POST",
        "/credentials",
        {
            "name": f"team-vault-{n}",
            "kind": "vault",
            "username": "prod",
            "password": "not-used",
            "team_id": resources["team_id"],
        },
    )
    org_vault = api.call(
        "POST",
        "/credentials",
        {
            "name": f"org-vault-{n}",
            "kind": "vault",
            "username": "shared",
            "password": "not-used",
            "organization_id": org,
        },
    )
    before = api.call("GET", f"/organizations/{org}")["default_vault_credential_ids"]
    api.call("PATCH", f"/organizations/{org}", {"default_vault_credential_ids": [*before, org_vault["id"]]})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Defaults {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(),
        },
    )
    try:
        page.goto(f"{ui}/organization?tab=credentials")
        table = page.locator('table[aria-label="Defaults"] tbody tr')
        expect(table.first).to_contain_text("Organization")
        expect(table.first).to_contain_text(f"org-vault-{n}")
        # A team's credential is greyed out for the organization, with why.
        table.first.get_by_label(re.compile(r"^Edit ")).first.click()
        dialog = page.get_by_role("dialog", name="Defaults")
        dialog.locator("#default-credential").click()
        option = page.get_by_role("option", name=re.compile(f"default-{n}"))
        expect(option).to_be_disabled()
        expect(option).to_contain_text("Not shared with whole organization")
        dialog.locator("#default-credential").click()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_have_count(0)
        page.get_by_label("Find a team").fill(team)
        expect(table).to_have_count(1)
        expect(row(page, team)).to_contain_text(f"org-vault-{n} from ")
        row_action(page, team, "Edit")
        dialog = page.get_by_role("dialog", name="Defaults")
        dialog.locator("#default-credential").click()
        page.get_by_role("option", name=re.compile(f"default-{n}")).click()
        choose(page, "default-vault", f"team-vault-{n}: prod {team}")
        dialog.get_by_role("button", name="Save").click()
        expect(dialog).to_have_count(0)
        expect(row(page, team)).to_contain_text(f"default-{n}")
        expect(row(page, team)).to_contain_text(f"team-vault-{n}")
        assert api.call("GET", f"/teams/{resources['team_id']}")["default_vault_credential_ids"] == [vault["id"]]

        page.goto(f"{ui}/templates/{t['id']}")
        card = page.get_by_role("region", name="Credentials", exact=True)
        expect(card).to_contain_text(f"team-vault-{n} from {team}")
        expect(card).to_contain_text(f"org-vault-{n} from ")
    finally:
        api.call("DELETE", f"/templates/{t['id']}")
        api.call(
            "PATCH",
            f"/teams/{resources['team_id']}",
            {"default_credential_id": None, "default_vault_credential_ids": []},
        )
        api.call("PATCH", f"/organizations/{org}", {"default_vault_credential_ids": before})
        for c in (cred, vault, org_vault):
            api.call("DELETE", f"/credentials/{c['id']}")


def test_default_execution_environment(page, ui, api, resources):
    """A team's default execution environment, set with the Defaults tab's Edit: a new template has the default chosen
    already, its page says where the environment comes from, and the environment's page lists the team as a use."""
    n, team = resources["n"], resources["team"]
    ee = api.call(
        "POST",
        "/execution-environments",
        {"name": f"team-ee-{n}", "image": f"localhost/team-ee-{n}:1", "pull": "never", "team_id": resources["team_id"]},
    )
    template = None
    try:
        page.goto(f"{ui}/organization?tab=credentials")
        page.get_by_label("Find a team").fill(team)
        row_action(page, team, "Edit")
        dialog = page.get_by_role("dialog", name="Defaults")
        expect(dialog.locator("#default-ee")).to_contain_text(re.compile(r"(from .+|Built in)$"))
        choose(page, "default-ee", f"team-ee-{n} {team}")
        dialog.get_by_role("button", name="Save").click()
        expect(dialog).to_have_count(0)
        expect(row(page, team)).to_contain_text(f"team-ee-{n}")

        template = api.call(
            "POST",
            "/templates",
            {
                "name": f"Default EE {n}",
                "team_id": resources["team_id"],
                "project_id": resources["project_id"],
                "playbook": "hello.yml",
                "limit": "all",
                "inventory_id": resources["inventory_id"],
            },
        )
        page.goto(f"{ui}/templates/{template['id']}/edit")
        expect(page.locator("#t-ee")).to_contain_text(f"team-ee-{n} from {team}")
        page.goto(f"{ui}/templates/{template['id']}")
        expect(page.get_by_role("main")).to_contain_text(f"localhost/team-ee-{n}:1 from {team}")

        page.goto(f"{ui}/environments/{ee['id']}")
        used = page.get_by_role("grid", name="Used by")
        expect(used).to_contain_text(team)
        expect(used).to_contain_text("Team default")
    finally:
        if template:
            api.call("DELETE", f"/templates/{template['id']}")
        api.call("PATCH", f"/teams/{resources['team_id']}", {"default_execution_environment_id": None})
        api.call("DELETE", f"/execution-environments/{ee['id']}")


def test_source_vault_credentials(page, ui, api, resources):
    """An inventory source's vault credentials, chosen in its form like a template's."""
    n, team = resources["n"], resources["team"]
    inv = api.call("POST", "/inventories", {"name": f"Vaulted {n}", "team_id": resources["team_id"]})
    src = api.call(
        "POST",
        f"/inventories/{inv['id']}/sources",
        {"name": f"vaulted-{n}", "path": "hosts.yml", "project_id": resources["project_id"]},
    )
    vault = api.call(
        "POST",
        "/credentials",
        {
            "name": f"src-vault-{n}",
            "kind": "vault",
            "username": "prod",
            "password": "not-used",
            "team_id": resources["team_id"],
        },
    )
    try:
        page.goto(f"{ui}/inventories/{inv['id']}/sources/{src['id']}/edit")
        choose(page, "s-vault", f"src-vault-{n}: prod {team}")
        expect(page.get_by_role("grid", name="Vault credentials")).to_contain_text(f"src-vault-{n}")
        page.locator("#s-sync-after").uncheck()
        page.get_by_role("button", name="Save changes").click()
        page.wait_for_url(re.compile(rf"/inventories/{inv['id']}\?tab=sources$"))
        got = api.call("GET", f"/inventories/{inv['id']}/sources/{src['id']}")["vault_credential_ids"]
        assert got == [vault["id"]]
        row_action(page, src["name"], "Delete")
        dialog = page.get_by_role("dialog", name="Remove source?")
        expect(dialog.get_by_role("list", name="Inventory source")).to_contain_text(src["name"])
        dialog.get_by_role("button", name="Cancel", exact=True).click()
        expect(dialog).to_be_hidden()
    finally:
        api.call("DELETE", f"/inventories/{inv['id']}")
        api.call("DELETE", f"/credentials/{vault['id']}")


def test_galaxy_servers(page, ui, api, resources):
    """The organization's Galaxy servers tab: added with the toolbar's button, ordered and removed in the row's menu."""
    n = resources["n"]
    org = api.team["organization_id"]
    before = api.call("GET", f"/organizations/{org}")["galaxy_credential_ids"]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"hub-{n}", "kind": "galaxy", "url": f"https://hub-{n}.example/api/galaxy/", "organization_id": org},
    )
    try:
        page.goto(f"{ui}/organization?tab=galaxy")
        page.get_by_role("button", name="Add Galaxy server").click()
        dialog = page.get_by_role("dialog", name="Add Galaxy server")
        dialog.locator("#galaxy-server").click()
        page.get_by_role("option", name=re.compile(f"hub-{n}")).click()
        dialog.get_by_role("button", name="Add server").click()
        expect(dialog).to_have_count(0)
        expect(row(page, f"hub-{n}")).to_contain_text(str(len(before) + 1))
        if before:
            row(page, f"hub-{n}").get_by_label(f"Move up hub-{n}").click()
            expect(row(page, f"hub-{n}")).to_contain_text(str(len(before)))
        row_action(page, f"hub-{n}", "Remove from the list")
        page.get_by_role("dialog", name="Remove Galaxy server?").get_by_role("button", name="Remove server").click()
        expect(row(page, f"hub-{n}")).to_have_count(0)
    finally:
        api.call("PATCH", f"/organizations/{org}", {"galaxy_credential_ids": before})
        api.call("DELETE", f"/credentials/{cred['id']}")


def test_the_frontend_forwards(ui, api):
    """nginx forwards /api to the backend, except the workers' endpoints; a test run's copy larger than the other
    calls' 1 MB gets through (the backend answers, not nginx). nginx's own errors are JSON for /api and a page with
    its image for browsers, with the status kept."""
    texts = json.loads((HERE.parents[1] / "frontend/src/errors.json").read_text())

    def fetch(url: str, method: str = "GET", data: bytes | None = None) -> tuple[int, str, bytes]:
        req = urllib.request.Request(url, method=method, data=data, headers={"Authorization": f"Bearer {api.token}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status, r.headers.get_content_type(), r.read()
        except urllib.error.HTTPError as e:
            return e.code, e.headers.get_content_type(), e.read()

    def status(url: str, method: str = "GET", data: bytes | None = None) -> int:
        return fetch(url, method, data)[0]

    job = f"/api/internal/jobs/{uuid.uuid4()}/spec"
    assert status(f"{api.url}{job}") in (401, 403)  # the backend itself: a worker token is needed
    for path in (job, "/api/internal/workers/heartbeat", "/api//internal/jobs/x/spec", "/api/%69nternal/jobs/x/spec"):
        assert status(f"{ui}{path}") == 404, path
    code, kind, body = fetch(f"{ui}{job}")
    assert (kind, json.loads(body)) == ("application/json", {"detail": texts["404"]["text"]})
    assert status(f"{ui}/api/health") == 200
    big = b"x" * (3 * 1024 * 1024)
    assert status(f"{ui}/api/test-runs/{uuid.uuid4()}/upload", "PUT", big) == 404  # no such run: the backend's answer
    code, kind, body = fetch(f"{ui}/api/folders", "POST", big)  # nginx: other calls stay at 1 MB
    assert (code, kind, json.loads(body)) == (413, "application/json", {"detail": texts["413"]["text"]})
    code, kind, body = fetch(f"{ui}/assets/no-such-file.js")
    assert (code, kind) == (404, "text/html")
    assert b'src="/errors/404.webp"' in body and texts["404"]["title"].encode() in body
    assert fetch(f"{ui}/errors/404.webp")[:2] == (200, "image/webp")


def test_the_worker_port_forwards(ui, ui_worker_port, api):
    """nginx's port for workers on other machines has the workers' endpoints and the health check, nothing else."""

    def status(path: str) -> int:
        req = urllib.request.Request(
            f"http://127.0.0.1:{ui_worker_port}{path}", headers={"Authorization": f"Bearer {api.token}"}
        )
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    assert status(f"/api/internal/jobs/{uuid.uuid4()}/spec") in (401, 403)  # the backend: a worker token is needed
    assert status("/api/health") == 200
    for path in ("/", "/api/session", "/api/projects", "/api/internal/../projects", "/api/internal/%2e%2e/projects"):
        assert status(path) == 404, path


def test_error_pages(page, ui, api):
    """An unknown address and an object that doesn't exist (or no longer) show the 404 page in the app."""
    page.goto(f"{ui}/no/such/page")
    expect(page.get_by_role("heading", name="404 · Page not found")).to_be_visible()
    page.goto(f"{ui}/templates/{uuid.uuid4()}")
    expect(page.get_by_role("heading", name="404 · Page not found")).to_be_visible()
    page.goto(f"{ui}/inventories/{uuid.uuid4()}/edit")
    expect(page.get_by_role("heading", name="404 · Page not found")).to_be_visible()
    page.get_by_role("link", name="Go to the overview").click()
    expect(page).to_have_url(f"{ui}/overview")


def test_topology(page, ui, ui_name, api, resources):
    """Every component in the diagram, a box opening its tab; workers, brokers and gateways as lists; a gateway
    created, edited and deleted there, and a gateway group of two."""
    gw = api.call(
        "POST",
        "/gateways",
        {"name": f"zone-{resources['n']}", "address": "192.0.2.77", "organization_id": api.team["organization_id"]},
    )
    try:
        page.goto(f"{ui}/topology")
        diagram = page.get_by_role("group", name="Topology diagram")
        for name in ("Frontend", "Backend", "PostgreSQL", "Valkey", f"zone-{resources['n']}"):
            expect(diagram.get_by_role("button", name=re.compile(f"^{re.escape(name)}: "))).not_to_have_count(0)
        expect(diagram.get_by_role("button", name=re.compile(r"^\d+ brokers?: running on "))).not_to_have_count(0)
        services = page.locator('table[aria-label="Services"] tbody tr')
        expect(services.filter(has_text="PostgreSQL")).to_contain_text("running")
        # The frontend container reports itself (its reporter, through nginx): a row and its graphs.
        frontend = services.filter(has_text=ui_name)
        expect(frontend.first).to_contain_text("connections", timeout=15000)
        # Performance graphs above the list, from the metrics store: a backend instance's first, PostgreSQL's chosen.
        perf = page.get_by_role("region", name="Performance")
        expect(perf.get_by_role("region", name="Requests")).to_be_visible()
        perf.get_by_label("Component").click()
        page.get_by_role("option", name="PostgreSQL").click()
        expect(page).to_have_url(re.compile(r"component=postgresql"))
        size = perf.get_by_role("region", name="Database size")
        expect(size.locator("canvas")).to_have_count(1, timeout=30000)  # values every 2 s in the tests' stack
        perf.get_by_role("button", name="Day", exact=True).click()
        expect(page).to_have_url(re.compile(r"period=24h"))
        expect(size.locator("canvas")).to_have_count(1)
        perf.get_by_label("Component").click()
        page.get_by_role("option", name=f"Frontend {ui_name}").click()
        expect(perf.get_by_role("region", name="Memory").locator("canvas")).to_have_count(1, timeout=30000)
        perf.get_by_label("Component").click()
        page.get_by_role("option", name="Clients").click()
        expect(perf.get_by_role("region", name="API response time")).to_be_visible()
        diagram.get_by_role("button", name=re.compile(r"brokers?: running on ")).first.click()
        expect(page.get_by_role("tab", name="Brokers", selected=True)).to_be_visible()
        page.get_by_role("tab", name="Workers").click()
        first = page.locator('table[aria-label="Workers"] tbody tr').first
        expect(first).to_contain_text("online")
        expect(first).to_contain_text(re.compile(r"\d+ jobs? at a time"))
        first.get_by_role("button", name=re.compile("^Edit")).click()
        choose(page, "parallel-jobs", "3")
        page.get_by_role("button", name="Save").click()
        expect(first).to_contain_text("3 jobs at a time", timeout=40000)  # once the worker took it over
        first.get_by_role("button", name=re.compile("^Edit")).click()
        choose(page, "parallel-jobs", re.compile("^Suggested "))
        page.get_by_role("button", name="Save").click()
        expect(page.get_by_role("dialog")).to_have_count(0)
        expect(
            page.get_by_role("region", name="Performance").get_by_role("region", name="CPU").locator("canvas")
        ).to_have_count(1, timeout=30000)
        page.get_by_role("tab", name="Gateways").click()
        expect(
            page.get_by_role("region", name="Performance").get_by_role("region", name="Workers reaching it")
        ).to_be_visible()
        page.get_by_label("Find a gateway").fill(f"zone-{resources['n']}")
        # The workers check it every 15 s; nothing answers at that address. The badge's tooltip has each worker's check.
        expect(row(page, f"zone-{resources['n']}")).to_contain_text("unreachable", timeout=60000)
        row(page, f"zone-{resources['n']}").get_by_text("unreachable").hover()
        expect(page.get_by_role("tooltip")).to_contain_text("system-test: timed out")
        expect(row(page, f"zone-{resources['n']}")).to_contain_text("192.0.2.77:2222")

        # New gateway, reached through the one above; edited, then deleted. The outer one can't go while the new one
        # connects through it.
        inner = f"inner-{resources['n']}"
        page.get_by_role("button", name="New gateway").click()
        expect(page).to_have_url(re.compile(r"/topology/gateways/new$"))
        page.locator("#gw-name").fill(inner)
        choose(page, "gw-owner", resources["team"])
        page.locator("#gw-address").fill("bad address")
        expect(page.get_by_text("A host name or IP address")).to_be_visible()
        expect(page.get_by_role("button", name="Create gateway")).to_be_disabled()
        page.locator("#gw-address").fill("192.0.2.78")
        page.locator("#gw-via").click()
        page.get_by_role("option", name=re.compile(rf"^zone-{resources['n']}: 192\.0\.2\.77 ")).click()
        page.get_by_role("button", name="Create gateway").click()
        expect(page).to_have_url(re.compile(r"/topology\?tab=gateways&component=gateway"))
        page.get_by_label("Find a gateway").fill(inner)
        expect(row(page, inner)).to_contain_text("192.0.2.78:2222")
        expect(row(page, inner)).to_contain_text(f"zone-{resources['n']}")
        row_action(page, inner, "Edit")
        expect(page.locator("#gw-name")).to_have_value(inner)
        page.locator("#gw-port").fill("2200")
        page.get_by_role("button", name="Save changes").click()
        page.get_by_label("Find a gateway").fill(inner)
        expect(row(page, inner)).to_contain_text("192.0.2.78:2200")

        # A gateway group of both: no address of its own; a member can't go while it's in the group.
        pool = f"pool-{resources['n']}"
        page.get_by_role("button", name="New gateway").click()
        page.locator("#gw-name").fill(pool)
        choose(page, "gw-kind", "Gateway group")
        choose(page, "gw-owner", resources["team"])
        expect(page.locator("#gw-address")).to_have_count(0)
        expect(page.get_by_role("button", name="Create gateway")).to_be_disabled()
        for member in (f"zone-{resources['n']}", inner):
            page.locator("#gw-members").click()
            page.get_by_role("option", name=re.compile(rf"^{re.escape(member)}: ")).click()
        expect(page.locator('table[aria-label="Gateways"]')).to_contain_text("192.0.2.78:2200")
        page.get_by_role("button", name="Create gateway").click()
        expect(page).to_have_url(re.compile(r"/topology\?tab=gateways&component=gateway"))
        page.get_by_label("Find a gateway").fill(pool)
        expect(row(page, pool)).to_contain_text("group of 2 gateways")
        expect(row(page, pool)).to_contain_text(inner)
        row(page, pool).get_by_text(re.compile(r"^(unreachable|not checked)$")).hover()
        expect(page.get_by_role("tooltip")).to_contain_text(f"{inner}: ")
        page.get_by_label("Find a gateway").fill(inner)
        row_action(page, inner, "Delete")
        dialog = page.get_by_role("dialog", name="Delete gateway?")
        expect(dialog).to_contain_text(f"while it's in gateway group {pool}")
        expect(dialog.get_by_role("button", name="Delete gateway")).to_be_disabled()
        dialog.get_by_role("button", name="Cancel").click()
        page.get_by_label("Find a gateway").fill(pool)
        row_action(page, pool, "Delete")
        page.get_by_role("dialog", name="Delete gateway group?").get_by_role(
            "button", name="Delete gateway group"
        ).click()
        expect(page.get_by_text("No gateway matches")).to_be_visible()
        page.get_by_label("Find a gateway").fill(f"zone-{resources['n']}")
        row_action(page, f"zone-{resources['n']}", "Delete")
        dialog = page.get_by_role("dialog", name="Delete gateway?")
        expect(dialog).to_contain_text(f"gateway {inner} connects through it")
        expect(dialog.get_by_role("button", name="Delete gateway")).to_be_disabled()
        dialog.get_by_role("button", name="Cancel").click()
        page.get_by_label("Find a gateway").fill(inner)
        row_action(page, inner, "Delete")
        page.get_by_role("dialog", name="Delete gateway?").get_by_role("button", name="Delete gateway").click()
        expect(page.get_by_text("No gateway matches")).to_be_visible()
    finally:
        for name in (f"pool-{resources['n']}", f"inner-{resources['n']}"):
            for g in api.call("GET", "/gateways"):
                if g["name"] == name:
                    api.call("DELETE", f"/gateways/{g['id']}")
        api.call("DELETE", f"/gateways/{gw['id']}")


def test_rolling_update(page, ui, api):
    """An API host on an older version, offline: the topology names the update under way; forgotten, it's gone."""
    name = f"old-api-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        [
            *("podman", "exec", "glodrik-dev-postgres", "psql", "-q", "-U", "glodrik", "-d", api.db, "-c"),
            f"INSERT INTO api_hosts (name, version, seen_at) VALUES ('{name}', '0.0.1', now() - interval '1 hour')",
        ],
        check=True,
        capture_output=True,
    )
    page.goto(f"{ui}/topology")
    notice = page.get_by_text(re.compile(r"Rolling update: Glodrik .* 0\.0\.1 on " + name))
    expect(notice).to_be_visible()
    expect(page.get_by_text(f"available once {name} runs it")).to_be_visible()
    page.get_by_role("button", name=f"Forget {name}").click()
    dialog = page.get_by_role("dialog", name="Forget API host?")
    expect(dialog).to_contain_text(name)
    dialog.get_by_role("button", name="Forget API host").click()
    expect(notice).to_have_count(0)


def test_external_runs(page, ui, api):
    """A team admin's reporting token from the Organization page, shown once with the setup; a run reported with
    it shows in the jobs as External, with where it ran."""
    import json as _json

    n = uuid.uuid4().hex[:6]
    page.goto(f"{ui}/organization")
    page.get_by_role("tab", name="External runs").click()
    page.get_by_role("button", name="New reporting token").click()
    page.get_by_role("dialog").get_by_label("Name").fill(f"ctl-{n}")
    page.get_by_role("dialog").get_by_role("button", name="Create token").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text("isn't shown again")
    expect(dialog).to_contain_text(f"ansible-galaxy collection install {ui}/api/external/collection")
    token = re.search(r"glodrik_rt_[A-Za-z0-9_-]+", dialog.inner_text())[0]
    dialog.get_by_role("button", name="Done").click()
    expect(row(page, f"ctl-{n}")).to_contain_text("Never")
    page.get_by_label("Find a token").fill(f"ctl-{n}")  # the list's search, beside its filters
    expect(page.locator('table[aria-label="Reporting tokens"] tbody tr')).to_have_count(1)

    def report(path, body):
        req = urllib.request.Request(
            f"{api.url}/api/external/runs{path}",
            method="POST",
            data=_json.dumps(body).encode(),
            headers={"Authorization": f"Bearer {token}", "Content-Type": "application/json"},
        )
        with urllib.request.urlopen(req, timeout=30) as r:
            return _json.loads(r.read())

    run = report(
        "",
        {
            "playbook": f"ext-{n}.yml",
            "controller": "ctl1.example.com",
            "user": "ops",
            "cwd": "/srv/ansible",
            "git": {"commit": "b" * 40, "branch": "main", "dirty": True},
        },
    )
    report(
        f"/{run['id']}/events",
        {
            "events": [
                {
                    "counter": 1,
                    "event": "playbook_on_task_start",
                    "stdout": "TASK [Deploy] ****",
                    "event_data": {"task": "Deploy", "task_uuid": "t1"},
                },
                {
                    "counter": 2,
                    "event": "runner_on_ok",
                    "stdout": "changed: [web1]",
                    "event_data": {"host": "web1", "task": "Deploy", "task_uuid": "t1", "res": {"changed": True}},
                },
            ]
        },
    )
    report(f"/{run['id']}/finish", {"status": "successful", "rc": 0, "event_count": 2})
    page.goto(f"{ui}/jobs?template=external")
    expect(row(page, f"ext-{n}.yml").get_by_text("External", exact=True)).to_be_visible()
    expect(row(page, f"ext-{n}.yml").get_by_role("button", name=re.compile(r"^Relaunch"))).to_have_count(0)
    row(page, f"ext-{n}.yml").get_by_role("link", name=f"ext-{n}.yml").click()
    expect(page.get_by_text("ops@ctl1.example.com")).to_be_visible()
    expect(page.get_by_text("uncommitted changes")).to_be_visible()
    expect(page.get_by_text("changed: [web1]")).to_be_visible()
    expect(page.get_by_role("button", name="Cancel")).to_have_count(0)
    page.goto(f"{ui}/organization")
    page.get_by_role("tab", name="External runs").click()
    row_action(page, f"ctl-{n}", "Revoke")
    page.get_by_role("dialog", name="Revoke token?").get_by_role("button", name="Revoke token").click()
    expect(row(page, f"ctl-{n}")).to_have_count(0)


def test_execution_environments(page, ui, api):
    """A new execution environment from its list, on its form page: its page shows what the worker's inspection
    found, and which workers have the image; the list's State chart filters; a registry credential has its own
    type."""
    n = uuid.uuid4().hex[:6]
    page.goto(f"{ui}/environments")
    expect(page.get_by_role("region", name="Environments by ansible-core")).to_be_visible()
    expect(page.get_by_role("button", name="Live updates")).to_have_attribute("aria-pressed", "true")  # as Projects
    page.get_by_role("button", name="New environment").click()
    expect(page.get_by_role("heading", name="New environment", level=1)).to_be_visible()
    page.locator("#ee-name").fill(f"ui-ee-{n}")
    page.locator("#ee-owner").click()
    page.get_by_role("option").first.click()
    page.locator("#ee-image").fill("Not An Image")
    expect(page.get_by_text("Not an image reference")).to_be_visible()
    expect(page.get_by_role("button", name="Create environment")).to_be_disabled()
    page.locator("#ee-image").fill(EE)
    page.get_by_role("button", name="Create environment").click()
    page.wait_for_url(re.compile(r"/environments/[0-9a-f-]+$"))
    expect(page.get_by_role("heading", name=f"ui-ee-{n}")).to_be_visible()
    # Inspected by the worker; Live updates shows it without a reload.
    expect(page.get_by_role("button", name="Live updates")).to_be_visible()
    expect(page.get_by_text("Ready", exact=True)).to_be_visible(timeout=120_000)
    inspection = page.get_by_role("region", name="Inspection")
    expect(inspection).to_contain_text("ansible-core")
    expect(inspection).to_contain_text(re.compile(r"2\.\d+\.\d+"))
    expect(page.get_by_role("region", name="Used by")).to_contain_text("Nothing uses it yet")
    expect(page.get_by_role("grid", name="Collections")).to_be_visible()
    expect(page.get_by_role("region", name="Recent changes")).to_contain_text("Execution environment created")
    page.get_by_role("tab", name="Jobs").click()
    expect(page.get_by_text("No job runs in this period")).to_be_visible()
    # Edit on its form page, back to its page.
    page.get_by_role("button", name="Edit environment").click()
    expect(page.get_by_role("heading", name="Edit environment", level=1)).to_be_visible()
    page.locator("#ee-description").fill("for the UI test")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("for the UI test")).to_be_visible()
    # The State legend filters the list.
    page.goto(f"{ui}/environments?q=ui-ee-{n}")
    expect(row(page, f"ui-ee-{n}")).to_contain_text("Ready")
    page.get_by_role("region", name="State").get_by_text(re.compile(r"^Inspection failed")).click()
    expect(page.get_by_role("link", name=f"ui-ee-{n}", exact=True)).to_have_count(0)
    page.get_by_role("region", name="State").get_by_text(re.compile(r"^Ready")).click()
    expect(page.get_by_role("link", name=f"ui-ee-{n}", exact=True)).to_be_visible()
    # Deleting it: nothing uses it.
    row_action(page, f"ui-ee-{n}", "Delete")
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(f"ui-ee-{n}")
    dialog.get_by_role("button", name="Delete environment").click()
    expect(page.get_by_role("link", name=f"ui-ee-{n}", exact=True)).to_have_count(0)
    # Registry credentials: https:// and the host, a login.
    page.goto(f"{ui}/credentials/new")
    choose(page, "c-kind", "Container registry")
    expect(page.get_by_role("textbox", name="Registry")).to_be_visible()
    page.get_by_role("button", name="Cancel").click()


def test_windows_credential(page, ui, api, resources):
    """A machine credential's fields follow its platform and connection; what's no longer shown is removed."""
    n = resources["n"]
    page.goto(f"{ui}/credentials/new")
    page.locator("#c-name").fill(f"win-{n}")
    choose(page, "c-owner", resources["team"])
    expect(page.locator("#c-ssh_private_key")).to_be_visible()  # Unix, the default
    choose(page, "c-platform", "Windows")
    expect(page.locator("#c-ssh_private_key")).to_have_count(0)
    page.locator("#c-username").fill("LAB\\deploy")
    create = page.get_by_role("button", name="Create credential")
    expect(create).to_be_enabled()  # the rest may come from hosts' and groups' variables
    choose(page, "c-auth", "Kerberos")
    page.locator("#c-password").fill("not-used")
    expect(create).to_be_disabled()  # Kerberos: user@domain
    page.locator("#c-username").fill("deploy@lab.test")
    expect(create).to_be_enabled()
    page.locator("#c-username").fill("LAB\\deploy")
    page.locator("#c-password").fill("")
    choose(page, "c-auth", "CredSSP")
    expect(create).to_be_disabled()
    expect(page.locator("#c-client_certificate")).to_have_count(0)
    page.locator("#c-password").fill("not-used")
    page.get_by_role("button", name="Connection settings").click()
    expect(page.get_by_label("Ignore certificate validation")).to_be_visible()
    choose(page, "c-protocol", "HTTP")
    expect(page.get_by_label("Ignore certificate validation")).to_have_count(0)
    choose(page, "c-message_encryption", "Always")
    page.locator("#c-port").fill("5999")
    create.click()
    login = page.get_by_role("region", name="Login")
    for text in ("LAB\\deploy", "Windows", "Default: WinRM (psrp)", "CredSSP", "HTTP", "5999", "Always"):
        expect(login).to_contain_text(text)
    cred = next(c for c in api.call("GET", "/credentials") if c["name"] == f"win-{n}")
    assert {k: v for k, v in cred["connection"].items() if v is not None} == {
        "auth": "credssp",
        "protocol": "http",
        "port": 5999,
        "message_encryption": "always",
    }
    # With a client certificate the password goes, and the protocol's choice.
    page.get_by_role("button", name="Edit credential").click()
    choose(page, "c-auth", "Client certificate")
    expect(page.locator("#c-protocol")).to_have_count(0)  # HTTPS only
    page.locator("#c-client_certificate").fill(
        "-----BEGIN CERTIFICATE-----\nx\n-----END CERTIFICATE-----\n"
        "-----BEGIN PRIVATE KEY-----\nx\n-----END PRIVATE KEY-----\n"
    )
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_role("heading", name=f"win-{n}", level=1)).to_be_visible()  # saved: the credential's page
    expect(page.get_by_role("region", name="Login")).to_contain_text("Client certificate")
    cred = api.call("GET", f"/credentials/{cred['id']}")
    assert (cred["has_password"], cred["has_client_certificate"], cred["connection"]["protocol"]) == (False, True, None)
    api.call("DELETE", f"/credentials/{cred['id']}")


def test_credentials(page, ui, api, resources):
    """A credential's form page, its page with where it's used, editing it, and deleting it once nothing uses it."""
    n, team = resources["n"], resources["team"]
    api.call(
        "POST",
        "/credentials",
        {"name": f"unused-{n}", "username": "x", "password": "x", "team_id": resources["team_id"]},
    )
    page.goto(f"{ui}/credentials")
    expect(page.get_by_role("region", name="Credentials by type")).to_be_visible()
    # The Usage chart's legend sets the Usage filter.
    page.get_by_role("region", name="Usage").get_by_text(re.compile(r"^Unused")).click()
    expect(page.get_by_role("link", name=f"unused-{n}", exact=True)).to_be_visible()
    page.get_by_role("region", name="Usage").get_by_text(re.compile(r"^In use")).click()
    expect(page.get_by_role("link", name=f"unused-{n}", exact=True)).to_have_count(0)
    page.get_by_role("button", name="New credential").click()
    expect(page.get_by_role("heading", name="New credential", level=1)).to_be_visible()
    page.locator("#c-name").fill(f"[UI] deploy {n}")
    choose(page, "c-owner", team)
    page.locator("#c-username").fill("deploy")
    page.locator("#c-password").fill("not-used")
    page.get_by_role("button", name="Create credential").click()
    expect(page.get_by_role("heading", name=f"[UI] deploy {n}", level=1)).to_be_visible()
    expect(page.get_by_text(f"Owner: {team}")).to_be_visible()
    login = page.get_by_role("region", name="Login")
    expect(login).to_contain_text("deploy")
    expect(page.get_by_role("region", name="Used by")).to_contain_text("Nothing uses it yet")
    cred = next(c for c in api.call("GET", "/credentials") if c["name"] == f"[UI] deploy {n}")
    api.call(
        "POST",
        f"/inventories/{resources['inventory_id']}/hosts",
        {"name": f"uses-{n}", "address": "192.0.2.9", "credential_id": cred["id"]},
    )
    page.reload()
    expect(page.get_by_role("region", name="Used by").get_by_role("link", name=f"uses-{n}")).to_be_visible()
    page.get_by_role("button", name="Edit credential").click()
    expect(page.get_by_role("heading", name="Edit credential", level=1)).to_be_visible()
    # A stored secret is locked as ENCRYPTED: the key unlocks it for a new one, the arrow back keeps the stored one.
    expect(page.locator("#c-password")).to_have_value("ENCRYPTED")
    expect(page.locator("#c-password")).to_be_disabled()
    page.get_by_role("button", name="Replace Password").click()
    expect(page.locator("#c-password")).to_be_editable()
    page.locator("#c-password").fill("typed by mistake")
    page.get_by_role("button", name="Keep the stored Password").click()
    expect(page.locator("#c-password")).to_have_value("ENCRYPTED")
    page.locator("#c-username").fill("deploy2")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_role("region", name="Login")).to_contain_text("deploy2")
    # The jobs given it: none yet, as no job has run since it was set.
    page.get_by_role("tab", name="Jobs").click()
    expect(page).to_have_url(re.compile(r"tab=jobs"))
    expect(page.get_by_text("No job runs in this period")).to_be_visible()
    expect(page.get_by_role("button", name="Live updates")).to_be_visible()
    page.get_by_role("tab", name="Permissions").click()
    expect(page.get_by_role("grid", name=f"Access to [UI] deploy {n}")).to_be_visible()
    # Deleting waits until nothing uses it; the list has no Access in its rows.
    page.get_by_role("tab", name="Details").click()
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Delete credential").click()
    dialog = page.get_by_role("dialog")
    expect(dialog).to_contain_text(f"uses-{n}")
    expect(dialog.get_by_role("button", name="Delete credential")).to_be_disabled()
    dialog.get_by_role("button", name="Cancel").click()
    host = next(
        h for h in api.call("GET", f"/inventories/{resources['inventory_id']}/hosts") if h["name"] == f"uses-{n}"
    )
    api.call("DELETE", f"/inventories/{resources['inventory_id']}/hosts/{host['id']}")
    page.goto(f"{ui}/credentials?q={n}")
    page.get_by_role("button", name=f"More actions for [UI] deploy {n}").click()
    expect(page.get_by_role("menuitem", name="Access")).to_have_count(0)
    page.get_by_role("menuitem", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete credential").click()
    expect(page.get_by_role("link", name=f"[UI] deploy {n}")).to_have_count(0)


def test_search(page, ui, api, resources):
    """Search anything: Ctrl+K opens the dialog with the input focused; hits by kind; the arrow keys and Enter
    open one; pages by name; a filter by kind, "Show more" (with a kind chosen for
    that kind only); "Open list" to a kind's list,
    whose search comes from the URL; Escape closes."""
    page.goto(ui)
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
    page.keyboard.press("Control+k")
    dialog = page.get_by_role("dialog", name="Search Glodrik")
    box = dialog.get_by_role("combobox", name="Search Glodrik")
    expect(box).to_be_focused()
    box.fill(f"ui-{resources['n']}")
    results = dialog.get_by_role("listbox", name="Results")
    expect(results.get_by_role("group", name="Projects")).to_contain_text(resources["project"])
    expect(results.get_by_role("group", name="Inventories")).to_contain_text(resources["inventory"])
    expect(results.get_by_role("option", name=re.compile(resources["project"])).first).to_have_attribute(
        "aria-selected", "true"
    )
    box.press("ArrowDown")  # the next kind's "Open list" comes before its hits
    expect(results.get_by_role("option", name="Open the inventories list")).to_have_attribute("aria-selected", "true")
    box.press("ArrowDown")
    box.press("Enter")
    expect(page).to_have_url(re.compile(f"/inventories/{resources['inventory_id']}$"))
    expect(dialog).to_be_hidden()
    # A host by its address, a page by its name.
    page.keyboard.press("Control+k")
    box.fill("192.0.2.1")
    expect(results.get_by_role("group", name="Hosts")).to_contain_text("unused")
    box.fill("audi")
    results.get_by_role("option", name="Audit log").click()
    expect(page).to_have_url(re.compile(r"/audit$"))
    # Three hits per kind at first; "Show more" adds the next ones, with a kind chosen only that kind's.
    n = resources["n"]
    for i in range(4):
        api.call(
            "POST",
            f"/inventories/{resources['inventory_id']}/hosts",
            {"name": f"ui-{n}-web{i}", "address": f"192.0.2.{10 + i}"},
        )
    page.keyboard.press("Control+k")
    box.fill(f"ui-{n}")
    hosts = results.get_by_role("group", name="Hosts")
    expect(hosts.get_by_role("option")).to_have_count(3)
    expect(dialog.get_by_role("status")).to_have_text(re.compile(r"^\d+ of \d+ results across \d+ resource types$"))
    expect(dialog.get_by_role("button", name="Show 1 more result")).to_be_visible()  # also with all kinds
    dialog.get_by_role("button", name="Hosts 4").click()
    expect(results.get_by_role("group")).to_have_count(1)
    expect(dialog.get_by_role("status")).to_have_text("3 of 4 results")
    dialog.get_by_role("button", name="Show 1 more result").click()
    expect(hosts.get_by_role("option")).to_have_count(4)
    expect(dialog.get_by_role("button", name=re.compile("^Show"))).to_have_count(0)
    dialog.get_by_role("button", name=re.compile(r"^All \d+$")).click()
    expect(hosts.get_by_role("option")).to_have_count(4)
    projects = results.get_by_role("group", name="Projects")
    expect(projects.get_by_role("option")).to_have_count(2)  # its one hit and "Open list"
    projects.get_by_role("option", name="Open the projects list").click()
    expect(page).to_have_url(re.compile(f"/projects\\?q=ui-{n}$"))
    page.keyboard.press("Control+k")
    box.fill("zz-nothing-matches-this")
    expect(dialog).to_contain_text("Nothing found")
    page.keyboard.press("Escape")
    expect(dialog).to_be_hidden()
    # The lists take their search from the URL.
    page.goto(f"{ui}/inventories?q={resources['inventory']}")
    expect(
        page.get_by_role("searchbox", name="Find an inventory").or_(page.get_by_label("Find an inventory")).first
    ).to_have_value(resources["inventory"])
    page.goto(f"{ui}/credentials?q=zz-nothing-matches-this")
    expect(page.get_by_text("No credential matches")).to_be_visible()


def test_overview(page, ui):
    """The start page: the period's figures, the charts, what needs attention, what runs, the latest runs."""
    page.goto(ui)
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()
    for region in (
        "Completed jobs",
        "Success rate",
        "Typical run",
        "Active jobs",
        "Job activity",
        "Execution duration",
        "Current activity",
        "Recent jobs",
        "Upcoming schedules",
        "Project sources",
        "Inventory sources",
    ):
        expect(page.get_by_role("region", name=region).first).to_be_visible()
    attention = page.get_by_role("region", name=re.compile(r"^(Needs attention|Recent failures)$"))
    expect(attention).to_be_visible()
    # Every card heading links its list the same way; a failure's name opens it (no "View …" links).
    expect(attention.get_by_role("link", name="Open the failed jobs list")).to_be_visible()
    expect(page.get_by_role("link", name=re.compile(r"^View "))).to_have_count(0)
    failed_job = attention.locator('li a[href*="/jobs/"]')
    if failed_job.count():
        failed_job.first.click()
        expect(page).to_have_url(re.compile(r"/jobs/[0-9a-f-]+\?status=failed&status=unreachable$"))
        page.go_back()
    page.get_by_role("button", name="30 days").click()
    expect(page.get_by_role("button", name="30 days")).to_have_attribute("aria-pressed", "true")
    page.get_by_role("contentinfo").get_by_role("button", name="Keyboard shortcuts").click()
    keys = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(keys).to_contain_text("Everywhere")
    expect(keys).not_to_contain_text("On this page")
    page.keyboard.press("Escape")
    page.get_by_role("region", name="Recent jobs").get_by_role("link", name="Open the jobs list").click()
    expect(page).to_have_url(re.compile(r"/jobs$"))


def test_machines(page, ui, api, stack, tmp_path):
    """Topology › Machines: a machine the installer registered is updated from the UI. The job runs on another worker,
    with the new version's management EE (here with a stand-in for the installer), and the machine counts as updated
    once its own worker reports that version. Near the end: the team Glodrik stays afterwards."""
    name, version, image = f"vm-{uuid.uuid4().hex[:6]}", "99.1.0", MANAGEMENT_EE.rpartition(":")[0] + ":99.1.0"
    (tmp_path / "update.yml").write_text(
        "- hosts: all\n  gather_facts: false\n  connection: local\n  tasks:\n"
        "    - ansible.builtin.command: cat /usr/share/glodrik/installer/VERSION\n"
    )
    (tmp_path / "Containerfile").write_text(
        f"FROM {MANAGEMENT_EE}\nCOPY update.yml /usr/share/glodrik/installer/update.yml\n"
    )
    subprocess.run(["podman", "build", "-q", "-t", image, str(tmp_path)], check=True, capture_output=True)
    if api.podman != ["podman"]:  # the worker's image has a podman of its own
        save = subprocess.Popen(["podman", "save", "-q", image], stdout=subprocess.PIPE)
        load = [*api.podman[:2], "-i", *api.podman[2:], "load", "-q"]
        subprocess.run(load, stdin=save.stdout, check=True, capture_output=True)
        assert save.wait() == 0

    def beat(version: str) -> None:
        req = urllib.request.Request(
            f"{api.url}/api/internal/workers/{name}/heartbeat",
            method="POST",
            data=json.dumps({"role": "playbooks", "version": version}).encode(),
            headers={"Authorization": f"Bearer {api.env['GLODRIK_WORKER_TOKEN']}", "Content-Type": "application/json"},
        )
        urllib.request.urlopen(req, timeout=10).close()

    now = next(w["version"] for w in api.call("GET", "/topology")["workers"] if w["name"] == "system-test")
    machine = {"name": name, "instance": name, "address": "192.0.2.91", "port": 22, "version": now}
    register = [*stack["command"]("api", "python3.15", "-m", "glodrik_api", "ensure-machines")]
    subprocess.run(
        [*register, json.dumps([{**machine, "services": ["glodrik_workers"]}])],
        env=api.env,
        check=True,
        capture_output=True,
    )
    beat(now)
    page.goto(f"{ui}/topology")
    page.get_by_role("tab", name="Machines").click()
    machines = page.locator('table[aria-label="Machines"]')
    line = machines.get_by_role("row").filter(has_text=name)
    expect(line).to_contain_text("It has no machine credential.")
    expect(page.get_by_role("button", name="Update all")).to_be_disabled()

    template = next(t for t in api.call("GET", "/templates") if t["built_in"] == "update_glodrik")
    credential = api.call(
        "POST",
        "/credentials",
        {"name": f"update-{name}", "team_id": template["team_id"], "username": "admin", "password": "x"},
    )
    api.call("PATCH", f"/templates/{template['id']}", {"credential_id": credential["id"]})
    expect(line).to_contain_text(f"update-{name}")
    page.get_by_role("button", name=f"Update {name}").click()
    dialog = page.get_by_role("dialog", name=f"Update {name}")
    dialog.get_by_label("Another version").check()
    dialog.get_by_role("textbox", name="Version").fill(version)
    beat(now)
    dialog.get_by_role("button", name="Update", exact=True).click()
    expect(dialog).to_have_count(0)
    step = page.locator(f'table[aria-label="Update to Glodrik {version}"] tbody tr').filter(has_text=name)
    expect(step).to_contain_text("checking", timeout=90_000)
    beat(version)
    expect(step).to_contain_text("successful", timeout=20_000)
    expect(line).to_contain_text(version)
    run = api.call("GET", "/machines")["run"]
    assert run["status"] == "successful"
    job = api.call("GET", f"/jobs/{run['steps'][0]['job_id']}")
    assert job["ee_image"] == image and job["worker"] == "system-test"

    page.get_by_role("button", name=f"More actions for {name}").click()
    page.get_by_role("menuitem", name="Forget").click()
    page.get_by_role("dialog", name="Forget machine?").get_by_role("button", name="Forget machine").click()
    expect(page.get_by_role("tab", name="Machines")).to_have_count(0)
    subprocess.run(["podman", "rmi", image], capture_output=True)


def test_sign_out(page, ui):
    """Signing out in one tab signs out the others too; the session is gone, not only the page."""
    other = page.context.new_page()
    other.goto(f"{ui}/templates")
    expect(other.get_by_role("button", name="Account")).to_be_visible()
    page.get_by_role("button", name="Account").click()
    page.get_by_role("menuitem", name="Sign out").click()
    expect(page.get_by_label("Username")).to_be_visible()
    expect(other.get_by_label("Username")).to_be_visible()  # the other tab followed
    other.close()
    page.goto(f"{ui}/templates")  # the session is gone, not only the page
    expect(page.get_by_label("Username")).to_be_visible()


def keycloak() -> dict | None:
    """The dev env's single sign-on settings, if its Keycloak answers (deploy/dev/dev.py up)."""
    env = dev_env()
    if env.get("GLODRIK_OIDC_NAME") != "Keycloak":  # none, or authentik (dev.py up --sso authentik)
        return None
    try:
        urllib.request.urlopen(f"{env['GLODRIK_OIDC_ISSUER']}/.well-known/openid-configuration", timeout=5)
    except OSError:
        return None
    return env


def sso_sign_in(browser, ui, username, password, path="/templates"):
    """Signs in through Keycloak in a browser of its own: the page, signed in."""
    pg = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()
    pg.set_default_timeout(15000)
    pg.goto(f"{ui}{path}")
    pg.get_by_role("link", name="Sign in with Keycloak").click()
    pg.locator("#username").fill(username)
    pg.locator("#password").fill(password)
    pg.locator("#kc-login").click()
    return pg


def test_single_sign_on(page, ui, api):
    """Signing in through the dev Keycloak: users are created, admins and directory
    groups come from Keycloak's groups, and the page asked for opens after signing in."""
    env = keycloak()
    if env is None:
        pytest.skip("the dev Keycloak isn't up (dev/dev.py up)")
    n = uuid.uuid4().hex[:6]
    group = api.call(
        "POST",
        "/groups",
        {"organization_id": api.team["organization_id"], "name": f"Linux ops {n}", "directory_groups": ["linux-ops"]},
    )
    browser = page.context.browser

    lee = sso_sign_in(browser, ui, "lee", env["GLODRIK_DEMO_PASSWORD"], "/templates")
    expect(lee.get_by_role("heading", name="Templates", level=1)).to_be_visible()  # where they wanted to go
    lee.get_by_role("button", name="Account").click()
    expect(lee.get_by_role("menuitem", name="Sign out")).to_be_visible()
    expect(lee.get_by_role("menuitem", name="Change password")).to_have_count(0)  # no password in Glodrik
    lee.context.close()
    users = {u["username"]: u for u in api.call("GET", "/users")}
    assert users["lee"]["sso"] and not users["lee"]["is_admin"] and users["lee"]["name"] == "Lee Ops"
    assert users["lee"]["email"] == "lee@example.com"
    members = api.call("GET", f"/groups/{group['id']}/members")
    assert [(m["username"], m["source"]) for m in members] == [("lee", "oidc")]

    # Keycloak's glodrik-admins are system admins: kim sees the users, lee as signing in through SSO.
    kim = sso_sign_in(browser, ui, "kim", env["GLODRIK_DEMO_PASSWORD"], "/users")
    expect(kim.get_by_role("heading", name="Users", level=1)).to_be_visible()
    expect(row(kim, "lee").get_by_text("Single sign-on", exact=True)).to_be_visible()
    row_action(kim, "lee", "Edit")
    expect(kim.get_by_text("Signs in through single sign-on")).to_be_visible()
    expect(kim.locator("#u-password")).to_have_count(0)  # no password in Glodrik
    kim.get_by_role("button", name="Cancel").click()
    # The group's members, from the directory.
    kim.goto(f"{ui}/organization?tab=groups")
    expect(row(kim, f"Linux ops {n}").get_by_text("linux-ops")).to_be_visible()
    kim.get_by_role("link", name=f"Linux ops {n}", exact=True).click()
    kim.get_by_role("tab", name="Members").click()
    expect(row(kim, "lee").get_by_text("Directory")).to_be_visible()
    kim.context.close()

    # A failed sign-in comes back to the login page with the reason.
    pg = browser.new_context().new_page()
    pg.goto(f"{ui}/api/oidc/callback?state=made-up&code=x")
    expect(pg.get_by_text("the sign-in took too long or was finished already")).to_be_visible()
    expect(pg.get_by_role("link", name="Sign in with Keycloak")).to_be_visible()
    pg.context.close()
    api.call("DELETE", f"/groups/{group['id']}")


def test_no_browser_errors(page):
    assert page.problems == []
