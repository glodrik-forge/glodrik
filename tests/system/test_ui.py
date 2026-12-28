# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The UI in a browser, its first half: signing in, folders, templates, launching and live output, jobs, projects,
the Library, inventories, users and access. test_ui_admin.py has the other half.

Runs the frontend's container image (nginx with the built UI), as deployed,
against the system tests' API. Needs Playwright with Chromium
(pip install playwright; playwright install chromium); skipped without it.
No lab needed: the template runs a localhost playbook.
"""

from __future__ import annotations

import json
import re
import subprocess
import urllib.error
import urllib.request
import uuid
from datetime import datetime
from pathlib import Path
from urllib.parse import urlparse

import pytest

from conftest import EE, HERE
from ui_helpers import choose, ee_option, expect, row, row_action, show_teams, sign_in, sync_api


def test_sign_in(page, api):
    docs = "https://docs.glodrik.com/"
    expect(page.get_by_role("link", name="Documentation")).to_have_attribute("href", docs)
    sign_in(page, api.username, "not the password")
    expect(page.get_by_text("Wrong username or password.")).to_be_visible()
    sign_in(page, api.username.upper(), api.password)  # usernames are case-insensitive
    expect(page.get_by_role("heading", name="Overview", level=1)).to_be_visible()  # the start page
    expect(page.get_by_role("button", name="Account")).to_contain_text(api.username)
    expect(page.locator("footer").get_by_role("link", name="Documentation")).to_have_attribute("href", docs)
    # A new tab shares the session (the HttpOnly cookie): no second sign-in.
    tab = page.context.new_page()
    tab.goto(f"{page.url.split('/overview')[0]}/projects")
    expect(tab.get_by_role("heading", name="Projects", level=1)).to_be_visible()
    expect(tab.get_by_label("Username")).to_have_count(0)
    assert not tab.evaluate("document.cookie")  # scripts can't read it
    tab.close()
    page.get_by_role("link", name="Templates").click()  # where the next tests start
    expect(page.get_by_role("heading", name="Templates", level=1)).to_be_visible()


def test_hide_teams(page, resources):
    """Hiding teams (per browser) hangs every team's folders from the root, which then also is the top level."""
    team = resources["team"]
    page.reload()
    expect(page.get_by_role("treeitem", name=re.compile(re.escape(team)))).to_be_visible()
    show_teams(page)
    expect(page.get_by_role("treeitem", name=re.compile(re.escape(team)))).to_have_count(0)
    expect(page.get_by_text("Include subfolders")).to_be_visible()  # the root too, now
    page.get_by_text("Include subfolders").click()
    expect(page).to_have_url(re.compile(r"sub=0"))
    page.reload()  # remembered in this browser
    expect(page.get_by_role("treeitem", name=re.compile(re.escape(team)))).to_have_count(0)
    show_teams(page)
    expect(page.get_by_role("treeitem", name=re.compile(re.escape(team)))).to_be_visible()


def test_folders_and_templates(page, resources, api):
    n, team = resources["n"], resources["team"]
    top, sub = f"Deploys {n}", "Nightly"

    page.reload()  # the team was created after the page loaded the teams
    # The tree lists the teams; folders and templates live in them. At the top, a new folder asks for its team.
    expect(page.get_by_role("treeitem", name=re.compile(re.escape(team)))).to_be_visible()
    page.get_by_role("button", name="New folder").click()
    page.get_by_role("dialog").get_by_label("Team").click()
    page.get_by_role("option", name=team, exact=True).click()
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    page.get_by_role("treeitem", name=re.compile(re.escape(team))).click()
    # A new team has its Run commands template only.
    expect(
        page.get_by_role("grid", name="Templates").get_by_role("link", name="Run commands", exact=True)
    ).to_be_visible()

    page.get_by_role("button", name="New folder").click()
    expect(page.get_by_role("dialog").get_by_role("list", name="Where")).to_have_text(team)
    page.get_by_label("Name").fill(top)
    page.get_by_role("button", name="Create folder").click()
    page.get_by_role("treeitem", name=re.compile(re.escape(top))).click()
    expect(page.get_by_role("navigation", name="Breadcrumb")).to_contain_text(f"{team}{top}")

    page.get_by_role("button", name="New folder").click()
    expect(page.get_by_role("dialog").get_by_role("list", name="Where")).to_have_text(f"{team} / {top}")
    page.get_by_label("Name").fill(sub)
    page.get_by_role("button", name="Create folder").click()
    page.get_by_role("treeitem", name=re.compile(rf"^{sub}")).click()
    expect(page.get_by_role("navigation", name="Breadcrumb")).to_contain_text(sub)
    expect(page.get_by_text("No templates here")).to_be_visible()

    # A template is made on a page of its own, preset to the open folder, and opens on its page.
    ee = api.ee()  # the organization's execution environment with the EE's image, there before the form loads
    page.get_by_role("button", name="New template").click()
    page.wait_for_url(re.compile(r"/templates/new\?"))
    page.get_by_label("Name").fill(f"Hello {n}")
    expect(page.locator("#t-folder")).to_contain_text(f"{top} / {sub}")
    choose(page, "t-project", f"{resources['project']} {team}")
    page.locator("#t-playbook").fill("hello.yml")
    choose(page, "t-inventory", f"{resources['inventory']} {team}")
    choose(page, "t-ee", ee_option(api, ee))
    # The limit is never empty (all: every host); with its prompt, a launch may change it.
    expect(page.locator("#t-limit")).to_have_value("all")
    page.locator("#t-limit").fill(" ")
    expect(page.get_by_role("button", name="Create template")).to_be_disabled()
    page.locator("#t-limit").fill("all")
    expect(page.get_by_text("No prompts on launch")).to_be_visible()
    expect(page.get_by_role("region", name="Survey")).to_have_count(0)  # on the template's page, not in the form
    page.get_by_role("button", name="Preview launch").click()
    dialog = page.get_by_role("dialog", name=f"Preview of Hello {n}")
    expect(dialog.get_by_text("A launch starts at once")).to_be_visible()
    dialog.get_by_role("button", name="Done").click()
    limit_prompt = page.get_by_role("button", name="Limit: prompt on launch")
    limit_prompt.click()
    expect(limit_prompt).to_have_attribute("aria-pressed", "true")
    # Run options: diff mode for every job, the job type for a launch to choose; forks must be a number.
    expect(page.locator("#t-job-type")).to_have_text("Run")
    page.get_by_label("Diff mode", exact=True).check()
    page.get_by_role("button", name="Job type: prompt on launch").click()
    expect(page.get_by_role("button", name="Force handlers: prompt on launch")).to_have_count(0)
    # The header counts the prompts; selected, it outlines their fields.
    count = page.get_by_role("button", name="2 prompts on launch")
    count.click()
    expect(count).to_have_attribute("aria-pressed", "true")
    # Tags: typed ones become labels (Enter), Backspace in the empty field takes the last one back.
    skip_tags = page.locator("#t-skip-tags")
    skip_tags.fill("slow")
    skip_tags.press("Enter")
    expect(page.get_by_role("button", name="Remove slow")).to_be_visible()
    skip_tags.fill("a,b")
    expect(page.get_by_text("One tag per entry: no commas")).to_be_visible()
    skip_tags.fill("")
    skip_tags.press("Backspace")
    expect(page.get_by_role("button", name="Remove slow")).to_have_count(0)
    page.locator("#t-forks").fill("x")
    expect(page.get_by_role("button", name="Create template")).to_be_disabled()
    page.locator("#t-forks").fill("0")
    page.get_by_role("textbox", name="Extra variables").fill("greeting: [servus")
    expect(page.get_by_role("button", name="Create template")).to_be_disabled()
    preview = page.get_by_role("button", name="Preview launch")
    expect(preview).to_be_disabled()
    page.get_by_role("textbox", name="Extra variables").fill("greeting: servus")
    # The launch dialog as this form would make it, before it's saved: nothing is launched or changed.
    page.locator("#t-limit").fill("unsaved")
    preview.click()
    dialog = page.get_by_role("dialog", name=f"Preview of Hello {n}")
    expect(dialog.locator("#launch-limit")).to_have_value("unsaved")
    expect(dialog.locator("#launch-job-type")).to_have_text("Run")
    expect(dialog.locator("#launch-inventory")).to_have_count(0)  # not a prompt
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.get_by_role("definition").first).to_have_text("unsaved")
    expect(dialog.get_by_role("button", name="Launch")).to_have_count(0)
    dialog.get_by_role("button", name="Done").click()
    expect(dialog).to_have_count(0)
    expect(page).to_have_url(re.compile(r"/templates/new\?"))
    page.locator("#t-limit").fill("all")
    page.get_by_role("button", name="Create template").click()
    page.wait_for_url(re.compile(r"/templates/[0-9a-f-]+$"))
    expect(page.get_by_role("heading", name=f"Hello {n}")).to_be_visible()
    expect(page.get_by_text("Not launched yet")).to_be_visible()
    expect(page.get_by_role("region", name="Job", exact=True)).to_contain_text("Prompt on launchLimitJob type")
    run_options = page.get_by_role("region", name="Run options")
    expect(run_options).to_contain_text("Job typeRunJob tagsNone: every task")
    expect(run_options.get_by_role("definition").nth(3)).to_have_text("Enabled")  # diff mode
    # The way back is the breadcrumb, to the template's folder; no back link on the page.
    expect(page.locator(".glodrik-back")).to_have_count(0)
    page.get_by_role("navigation", name="Current section").get_by_role("link", name="Templates").click()
    expect(row(page, "hello.yml")).to_contain_text("Never run")

    # Move it up into the parent folder: the subfolder is empty, the parent lists it (subfolders included or not).
    row(page, "hello.yml").get_by_role("checkbox").check()  # moving is for the selected (no row action)
    page.get_by_role("button", name="Move 1").click()
    choose(page, "move-target", f"{team} / {top}")
    page.get_by_role("dialog").get_by_role("button", name="Move template").click()
    expect(page.get_by_text("No templates here")).to_be_visible()
    page.get_by_role("navigation", name="Breadcrumb").get_by_text(top).click()
    expect(row(page, "hello.yml")).to_be_visible()
    page.get_by_text("Include subfolders").click()
    expect(row(page, "hello.yml")).to_be_visible()
    page.get_by_text("Include subfolders").click()

    # A folder with something in it can't be deleted; an empty one can. Their actions are beside their name.
    page.get_by_role("button", name=f"More actions for {top}").click()
    page.get_by_role("menuitem", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete folder").click()
    expect(page.get_by_role("dialog")).to_contain_text("folder is not empty")
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    page.get_by_role("treeitem", name=re.compile(rf"^{sub}")).click()
    page.get_by_role("button", name=f"More actions for {sub}").click()
    page.get_by_role("menuitem", name="Delete").click()
    page.get_by_role("dialog").get_by_role("button", name="Delete folder").click()
    expect(page.get_by_role("treeitem", name=re.compile(rf"^{sub}"))).to_have_count(0)

    # Search from the top finds it in any team, with its folder.
    page.get_by_role("navigation", name="Breadcrumb").get_by_text("All templates").click()
    page.get_by_label("Find a template").fill(f"hello {n}")
    expect(row(page, "hello.yml")).to_have_count(1)
    expect(row(page, "hello.yml")).to_contain_text(f"{team} / {top}")


def test_launch_and_live_output(page, resources):
    row(page, "hello.yml").get_by_role("button", name="Launch").click()
    # The template prompts for its limit: the dialog starts with the template's, and an empty one goes no further.
    dialog = page.get_by_role("dialog")
    expect(dialog.locator("#launch-limit")).to_have_value("all")
    dialog.locator("#launch-limit").fill("")
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.get_by_role("button", name="Launch")).to_have_count(0)
    dialog.locator("#launch-limit").fill("all")
    # The job type is a prompt too, starting from the template's (Check: the command task would be skipped).
    expect(dialog.locator("#launch-job-type")).to_have_text("Run")
    dialog.get_by_role("button", name="Next").click()
    expect(dialog.get_by_role("definition").first).to_have_text("all")
    dialog.get_by_role("button", name="Launch").click()
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
    expect(page.get_by_role("region", name="Job", exact=True)).to_contain_text("Optionsdiff")
    expect(page.get_by_text("successful", exact=True)).to_be_visible(timeout=120000)
    expect(page.get_by_text("hello-from-glodrik").or_(page.get_by_text("greeting=servus")).first).to_be_visible()
    expect(page.get_by_text("greeting=servus")).to_be_visible()

    # From the job back to the list: the breadcrumb.
    page.get_by_role("navigation", name="Current section").get_by_role("link", name="Jobs").click()
    expect(page.get_by_role("row").nth(1)).to_contain_text("successful", ignore_case=True)
    # The Jobs page's tree: the job is where its template is filed.
    page.get_by_role("treeitem", name=re.compile(re.escape(resources["team"]))).click()
    page.get_by_role("treeitem", name=re.compile(re.escape(f"Deploys {resources['n']}"))).click()
    expect(page.get_by_role("navigation", name="Breadcrumb")).to_contain_text(f"Deploys {resources['n']}")
    expect(page.get_by_role("row").nth(1)).to_contain_text("hello.yml")
    page.get_by_text("Include subfolders").click()  # the template is in the folder itself
    expect(page).to_have_url(re.compile(r"sub=0"))
    expect(page.get_by_role("row").nth(1)).to_contain_text("hello.yml")


def test_job_tabs_and_filters(page):
    """The hello job: hosts and tasks tabs, and output filters that live in the URL."""
    page.get_by_role("region", name="Workspace").get_by_role("link", name="Jobs").click()
    page.get_by_role("row").filter(has_text=re.compile("successful", re.I)).first.get_by_role("link").first.click()
    output = page.locator(".pf-v6-c-log-viewer")
    expect(output).to_contain_text("greeting=servus", timeout=30000)
    # Results in their colours, as Ansible shows them; in the recap only the counts above 0.
    expect(output.locator(".ansi-green-fg", has_text="ok: [localhost]").first).to_be_visible()
    recap = output.locator(".pf-v6-c-log-viewer__list-item", has_text="ok=2")
    expect(recap.locator(".ansi-green-fg", has_text="ok=2")).to_be_visible()
    expect(recap.locator("[class*=ansi-]", has_text="failed=0")).to_have_count(0)
    # The results donut (Glodrik's chart kit): drawn, with its legend and the total in the middle.
    donut = page.locator(".glodrik-donut")
    expect(donut.get_by_role("img", name=re.compile("Task results"))).to_be_visible()
    expect(donut.locator("canvas")).to_have_count(1)
    expect(donut).to_contain_text("ok (2)")

    page.get_by_role("tab", name=re.compile(r"^Tasks\s*2$")).click()
    expect(row(page, "Say hello")).to_contain_text("ansible.builtin.command")
    expect(row(page, "Say hello")).to_contain_text("hello.yml:")
    page.get_by_role("tab", name=re.compile(r"^Hosts\s*1$")).click()
    expect(row(page, "localhost")).to_contain_text("ok 2")
    expect(row(page, "localhost").locator(".glodrik-result-ok", has_text="ok 2")).to_be_visible()  # a result badge
    row(page, "localhost").get_by_role("link", name="localhost").click()  # a host opens its output
    expect(page).to_have_url(re.compile(r"[?&]host=localhost"))
    expect(output).to_contain_text("greeting=servus")

    page.get_by_role("button", name=re.compile(r"^failed 0")).click()
    expect(page).to_have_url(re.compile(r"status=failed"))
    expect(output).to_contain_text("PLAY RECAP")  # headers and recap stay
    expect(output).not_to_contain_text("greeting=servus")
    page.get_by_role("button", name="Clear filters").click()
    expect(output).to_contain_text("greeting=servus")
    expect(page).not_to_have_url(re.compile(r"status=|host="))


def test_template_variables(page, ui, api, resources, tmp_path):
    """A template's Variables tab: Ansible works out a host's variables per play in the template's EE, each with the
    layer it comes from; Glodrik's connection shows as references. No host is contacted."""
    n = resources["n"]
    key = tmp_path / "id"
    subprocess.run(["ssh-keygen", "-q", "-t", "ed25519", "-N", "", "-f", str(key)], check=True)
    cred = api.call(
        "POST", "/credentials", {"name": f"vars-deploy-{n}", "username": "deploy", "ssh_private_key": key.read_text()}
    )
    gw = api.call("POST", "/gateways", {"name": f"vars-dmz-{n}", "address": "192.0.2.10", "port": 2222})
    inv = api.call("POST", "/inventories", {"name": f"vars-{n}"})
    api.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": "target9", "address": "192.0.2.21", "vars": {"location": "vienna"}},
    )
    api.call(
        "POST",
        f"/inventories/{inv['id']}/groups",
        {"name": "targets", "hosts": ["target9"], "credential_id": cred["id"], "gateway_id": gw["id"]},
    )
    proj = api.call("POST", "/projects", {"name": f"vars-{n}", "path": str(HERE / "project")})
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"vars-{n}",
            "project_id": proj["id"],
            "playbook": "reach.yml",
            "limit": "all",
            "inventory_id": inv["id"],
            "execution_environment_id": api.ee(),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}?tab=variables")
    expect(page.get_by_role("heading", name="Choose a host")).to_be_visible()
    page.locator("#variables-host").click()
    page.get_by_role("option", name="target9", exact=True).click()
    page.get_by_role("button", name="Show variables").click()
    play = page.get_by_role("region", name=re.compile(r"^Play 1: "))
    expect(play).to_be_visible(timeout=60000)
    expect(page).to_have_url(re.compile(r"preview=[0-9a-f-]+"))
    expect(play.get_by_role("row").filter(has_text="location")).to_contain_text("inventory: host target9")
    connection = page.get_by_role("region", name="Connection")
    expect(connection).to_contain_text("from group targets")
    # The credential and gateway as links with their icons (the gateway's to the topology, for admins).
    expect(connection.locator(".glodrik-kind-link a")).to_have_count(2)
    for link in connection.locator(".glodrik-kind-link").all():
        expect(link.locator("svg").first).to_be_visible()
    connection.get_by_role("link").nth(1).click()
    expect(page).to_have_url(re.compile(r"/topology\?tab=gateways&component=gateway"))
    page.go_back()
    play = page.get_by_role("region", name=re.compile(r"^Play 1: "))
    expect(play).to_be_visible()
    page.get_by_role("textbox", name="Find a variable").fill("vienna")
    expect(play.get_by_role("row").filter(has_text="location")).to_be_visible()


def test_job_page_shows_who_launched(page, api):
    page.get_by_role("region", name="Workspace").get_by_role("link", name="Jobs").click()
    page.get_by_role("row").filter(has_text=re.compile("successful", re.I)).first.get_by_role("link").first.click()
    expect(page.get_by_role("region", name="Run")).to_contain_text(f"Launched by{api.username}")  # the Run card


def test_task_error_line_breaks(page, ui, api, resources):
    """A failed task's message with "\\n" in the output: a click on its line shows the line breaks, another hides
    them."""
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Fails {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": resources["inventory_id"],
            "playbook": "fail.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    page.goto(f"{ui}/jobs/{job['id']}")
    lines = page.locator(".pf-v6-c-log-viewer__list-item")
    fatal = lines.filter(has_text="fatal: [localhost]: FAILED!")
    expect(fatal).to_contain_text(r"failing on purpose\nfor the job pages", timeout=30000)
    expect(fatal.locator(".ansi-red-fg")).to_be_visible()
    expect(lines.filter(has_text=re.compile(r'^\d+for the job pages"\}$'))).to_have_count(0)
    fatal.click()
    expect(lines.filter(has_text=re.compile(r'^\d+for the job pages"\}$'))).to_have_count(1)
    expect(fatal).not_to_contain_text(r"\n")
    lines.filter(has_text=re.compile(r'^\d+for the job pages"\}$')).click()
    expect(fatal).to_contain_text(r"failing on purpose\nfor the job pages")


def test_relaunch_on_failed_hosts_and_copies(page, ui, api, resources):
    """A job with a failed host: Launch again on the failed hosts only, as the limit. Copy a template into a folder
    from its page's menu, an inventory with its hosts and groups and a project from their lists' rows; each opens
    the copy."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"fails-{n}", "team_id": resources["team_id"]})
    for host in ("target7", "target8"):
        api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": host, "address": "127.0.0.1"})
    api.call(
        "POST",
        f"/inventories/{inv['id']}/groups",
        {"name": "targets", "hosts": ["target7", "target8"], "vars": {"ansible_connection": "local"}},
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Fails on one {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": inv["id"],
            "playbook": "fail_on_host.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    api.call("POST", "/folders", {"name": f"Copies {n}", "team_id": resources["team_id"]})
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "failed"
    page.goto(f"{ui}/jobs/{job['id']}")
    page.get_by_role("button", name="Launch again").click()
    menu = page.get_by_role("menu")
    expect(menu.get_by_role("menuitem", name="All hosts")).to_be_visible()
    menu.get_by_role("menuitem", name=re.compile("^Failed hosts only")).click()
    page.wait_for_url(re.compile(rf"/jobs/(?!{job['id']})[0-9a-f-]+$"))
    expect(page.get_by_role("region", name="Job", exact=True)).to_contain_text("Limittarget8")
    expect(page.get_by_text("failed", exact=True)).to_be_visible(timeout=120000)  # target8 fails on purpose
    page.get_by_role("tab", name=re.compile(r"^Hosts\s*1$")).click()
    expect(row(page, "target8")).to_be_visible()

    page.goto(f"{ui}/templates/{t['id']}")
    page.get_by_role("button", name="More actions", exact=True).click()
    page.get_by_role("menuitem", name="Copy template").click()
    dialog = page.get_by_role("dialog", name="Copy template")
    expect(dialog.get_by_role("textbox", name="Name of the copy")).to_have_value(f"Fails on one {n} (copy)")
    dialog.locator("#copy-folder").click()
    page.get_by_role("option", name=re.compile(rf"Copies {n}$")).click()
    dialog.get_by_role("button", name="Copy template").click()
    expect(dialog).to_have_count(0)
    expect(page.get_by_role("heading", name=f"Fails on one {n} (copy)", level=1)).to_be_visible()
    expect(page.get_by_role("link", name=re.compile(rf"Copies {n}"))).to_be_visible()  # its folder

    # From the lists: each row's menu has Copy too.
    page.goto(f"{ui}/inventories")
    page.get_by_role("textbox", name="Find an inventory").fill(f"fails-{n}")
    row_action(page, f"fails-{n}", "Copy")
    dialog = page.get_by_role("dialog", name="Copy inventory")
    dialog.get_by_role("textbox", name="Name of the copy").fill(f"fails-{n}")
    dialog.get_by_role("button", name="Copy inventory").click()
    expect(dialog.get_by_text("name already exists")).to_be_visible()  # the dialog stays with the error
    dialog.get_by_role("textbox", name="Name of the copy").fill(f"fails-{n} (2)")
    dialog.get_by_role("button", name="Copy inventory").click()
    expect(page.get_by_role("heading", name=f"fails-{n} (2)", level=1)).to_be_visible()
    page.get_by_role("tab", name="Hosts").click()
    expect(row(page, "target8")).to_be_visible()
    page.get_by_role("tab", name="Groups").click()
    expect(row(page, "targets")).to_be_visible()

    page.goto(f"{ui}/projects")
    page.get_by_role("textbox", name="Find a project").fill(resources["project"])
    row_action(page, resources["project"], "Copy")
    dialog = page.get_by_role("dialog", name="Copy project")
    expect(dialog.get_by_role("textbox", name="Name of the copy")).to_have_value(f"{resources['project']} (copy)")
    dialog.get_by_role("textbox", name="Name of the copy").fill(f"copied-{n}")  # not found by the project's name
    dialog.get_by_role("button", name="Copy project").click()
    expect(page.get_by_role("heading", name=f"copied-{n}", level=1)).to_be_visible()


def test_disable_hosts(page, ui, api, resources):
    """A host switched off in the Hosts tab: jobs leave it out, and the inventory counts it. Selected hosts go on
    again together."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"off-{n}", "team_id": resources["team_id"]})
    for host in ("target7", "target8"):
        api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": host, "address": "127.0.0.1"})
    api.call(
        "POST",
        f"/inventories/{inv['id']}/groups",
        {"name": "targets", "hosts": ["target7", "target8"], "vars": {"ansible_connection": "local"}},
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Skips the off one {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": inv["id"],
            "playbook": "fail_on_host.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/inventories/{inv['id']}?tab=hosts")
    # PatternFly draws the toggle over the switch.
    row(page, "target8").get_by_role("switch", name="target8 enabled").click(force=True)
    expect(row(page, "target8").get_by_text("Disabled", exact=True)).to_be_visible()
    expect(row(page, "target7").get_by_text("Disabled", exact=True)).to_have_count(0)
    page.goto(f"{ui}/inventories/{inv['id']}")
    expect(page.get_by_text("1 disabled", exact=True)).to_be_visible()

    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    assert job["status"] == "successful"  # target8, which fails on purpose, was left out
    assert [h["host"] for h in api.call("GET", f"/jobs/{job['id']}/hosts")] == ["target7"]

    page.goto(f"{ui}/inventories/{inv['id']}?tab=hosts")
    page.get_by_role("checkbox", name="Select all rows").check()
    page.get_by_role("button", name="Enable 2 selected").click()
    expect(row(page, "target8").get_by_text("Disabled", exact=True)).to_have_count(0)
    expect(row(page, "target8").get_by_role("switch", name="target8 enabled")).to_be_checked()


def test_launch_by_webhook(page, ui, api, resources):
    """A template's webhook for any system: a secret made on its Permissions tab, turned on in its form, a call with
    the secret launches it for the template's team, the body answering the survey, and the job says so."""
    n = resources["n"]
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Hooked {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": resources["inventory_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
            "survey": {"questions": [{"variable": "device", "required": True}]},
        },
    )
    page.goto(f"{ui}/templates/{t['id']}")
    page.get_by_role("tab", name="Permissions").click()
    card = page.get_by_role("region", name="Webhook secrets")
    expect(card.get_by_text("Webhooks are off: calls are refused.")).to_be_visible()
    expect(card.locator(".glodrik-tag", has_text=resources["team"])).to_be_visible()

    card.get_by_role("button", name="New secret").click()
    dialog = page.get_by_role("dialog", name="New webhook secret")
    dialog.get_by_role("textbox", name="Name").fill("netbox")
    expect(dialog.locator("#w-source")).to_contain_text("Any system")
    expect(dialog.locator("#w-credential")).to_have_count(0)  # only a git server's
    dialog.get_by_role("button", name="Create secret").click()
    dialog = page.get_by_role("dialog", name="Webhook secret created")
    values = dialog.get_by_role("list", name="Webhook for netbox")
    secret = values.locator("li").nth(1).locator(".glodrik-mono").inner_text()
    expect(values).to_contain_text("Authorization: Bearer <secret>")
    dialog.get_by_role("button", name="Done").click()
    row = card.get_by_role("row").filter(has_text="netbox")
    expect(row).to_contain_text("Any system")

    page.goto(f"{ui}/templates/{t['id']}/edit")
    page.get_by_role("checkbox", name="Enable webhooks").check()
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(rf"/templates/{t['id']}$"))
    expect(page.get_by_role("link", name="1 webhook secret")).to_be_visible()

    # The body's keys answer the survey.
    req = urllib.request.Request(
        f"{api.url}/api/webhooks/templates/{t['id']}",
        data=json.dumps({"device": "sw1", "event": "created"}).encode(),
        method="POST",
        headers={"Content-Type": "application/json", "Authorization": f"Bearer {secret}"},
    )
    with urllib.request.urlopen(req, timeout=30) as r:  # noqa: S310 - the test stack's API
        answer = json.loads(r.read())
    assert answer["result"] == "launched"
    job = api.wait_finished(answer["job_id"])
    assert job["status"] == "successful" and job["extra_vars"] == {"device": "sw1"}
    page.goto(f"{ui}/jobs/{job['id']}")
    expect(page.get_by_text("Webhook: call (secret netbox)")).to_be_visible()
    expect(page.get_by_text(", for the template's team")).to_be_visible()


def test_host_requests(page, ui, api, resources):
    """Host requests turned on in the template's form; on its Permissions tab, where hosts send them and, in Edit,
    how hosts prove who they are (the certificate rules' editor) and the address the host reports. The host's page
    shows a new token once; the host's request with it launches the template for that host, and the job says where
    it connected. A newer token replaces it."""
    n = resources["n"]
    inv = api.call("POST", "/inventories", {"name": f"clients-{n}", "team_id": resources["team_id"]})
    host = api.call(
        "POST",
        f"/inventories/{inv['id']}/hosts",
        {"name": f"pc-{n}", "address": "192.0.2.42", "vars": {"ansible_connection": "local"}},
    )
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Requested {n}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": inv["id"],
            "playbook": "hello.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    page.goto(f"{ui}/templates/{t['id']}/edit")
    page.get_by_role("checkbox", name="Allow host requests").check()
    page.get_by_role("button", name="Save changes").click()
    page.wait_for_url(re.compile(rf"/templates/{t['id']}$"))
    expect(page.get_by_role("link", name="token", exact=True)).to_be_visible()

    page.get_by_role("tab", name="Permissions").click()
    card = page.get_by_role("region", name="Host requests")
    path = f"/api/host-requests/templates/{t['id']}"
    expect(card.get_by_text(api.env["GLODRIK_HOST_REQUEST_URL"] + path)).to_be_visible()
    expect(card.locator(".glodrik-tag", has_text=resources["team"])).to_be_visible()
    expect(card).to_contain_text("The inventory's address")
    card.get_by_role("button", name="Edit").click()
    dialog = page.get_by_role("dialog", name="Edit host requests")
    choose(page, "hr-auth", "Client certificate")
    rules = dialog.get_by_role("grid", name="Certificate rules")
    expect(dialog.get_by_role("textbox", name="Value of rule 1")).to_have_value("{{ inventory_hostname }}")
    dialog.get_by_role("button", name="Add rule").click()
    dialog.get_by_role("textbox", name="Value of rule 2").fill("{{ glodrik_fqdn | lower }}")
    expect(dialog.get_by_text("Only variables as {{ name }}, without filters or expressions.")).to_be_visible()
    expect(dialog.get_by_role("button", name="Save")).to_be_disabled()
    rules.get_by_role("button", name="Remove rule 2").click()
    choose(page, "hr-auth", "Token")
    dialog.get_by_role("checkbox", name="Use the address the host reports").check()
    dialog.get_by_role("button", name="Save").click()
    expect(dialog).to_have_count(0)
    expect(card).to_contain_text("The address the host reports")

    # The host's token, shown once on its page.
    page.goto(f"{ui}/inventories/{inv['id']}/hosts/{host['id']}")
    page.get_by_role("button", name="New token").click()
    page.get_by_role("dialog", name="New host request token?").get_by_role("button", name="Create token").click()
    made = page.get_by_role("dialog", name="Host request token created")
    token = made.get_by_role("list", name=f"Host request token for pc-{n}").locator("li").nth(1)
    token = token.locator(".glodrik-mono").inner_text()
    made.get_by_role("button", name="Done").click()

    # No proxy in the test stack: the request goes to the API with the secret the proxy's port adds.
    def ask(with_token: str) -> urllib.request.Request:
        return urllib.request.Request(
            api.url + path,
            data=json.dumps({"host": f"pc-{n}", "address": "127.0.0.1"}).encode(),
            method="POST",
            headers={
                "Content-Type": "application/json",
                "Authorization": f"Bearer {with_token}",
                "X-Glodrik-Host-Request-Secret": api.env["GLODRIK_HOST_REQUEST_SECRET"],
            },
        )

    with urllib.request.urlopen(ask(token), timeout=30) as r:  # noqa: S310 - the test stack's API
        answer = json.loads(r.read())
    assert answer["result"] == "launched"
    job = api.wait_finished(answer["job_id"])
    assert job["limit"] == f"pc-{n}"
    page.goto(f"{ui}/jobs/{job['id']}")
    expect(page.get_by_text(f"Host request from pc-{n}")).to_be_visible()
    expect(page.get_by_text(", for the template's team")).to_be_visible()
    expect(page.get_by_text(f", as pc-{n} reported")).to_be_visible()

    # A new token replaces it.
    page.goto(f"{ui}/inventories/{inv['id']}/hosts/{host['id']}")
    page.get_by_role("button", name="New token").click()
    asked = page.get_by_role("dialog", name="New host request token?")
    expect(asked.get_by_text("Its current token stops working.")).to_be_visible()
    asked.get_by_role("button", name="Create token").click()
    page.get_by_role("dialog", name="Host request token created").get_by_role("button", name="Done").click()
    with pytest.raises(urllib.error.HTTPError) as refused:
        urllib.request.urlopen(ask(token), timeout=30)  # noqa: S310 - the test stack's API
    assert refused.value.code == 401


def test_job_live_updates(page, ui, api, resources):
    """A running job's page has the other pages' Live updates: paused, its output and status stay as they are;
    resumed, it catches up. Once the job is done there's nothing left to update, and the button goes."""
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Slow {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": resources["inventory_id"],
            "playbook": "slow.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.call("POST", f"/templates/{t['id']}/launch", {})
    page.goto(f"{ui}/jobs/{job['id']}")
    live = page.get_by_role("button", name="Live updates")
    paused = page.get_by_role("button", name="Paused")
    expect(live).to_have_attribute("aria-pressed", "true")
    lines = page.locator(".pf-v6-c-log-viewer__list-item")
    expect(lines.filter(has_text="first message")).to_have_count(1, timeout=60000)
    live.click()
    expect(paused).to_have_attribute("aria-pressed", "false")
    api.wait_finished(job["id"])
    page.wait_for_timeout(4000)  # longer than a refresh
    expect(lines.filter(has_text="second message")).to_have_count(0)
    expect(page.get_by_role("button", name="Cancel")).to_be_visible()  # the status as it was: running
    paused.click()
    expect(lines.filter(has_text="second message")).to_have_count(1)
    expect(page.get_by_role("main")).to_contain_text("Successful", ignore_case=True)
    expect(live).to_have_count(0, timeout=30000)
    expect(paused).to_have_count(0)


def test_compare_runs(page, ui, api, resources):
    """Two runs of a template: the job page compares with the run before, the page shows the extra variable that
    differs, the grid with all results, and a cell's output of both runs with the differing line marked; two runs
    chosen in a Jobs tab compare too."""
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Compare {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": resources["inventory_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "prompts": ["extra_vars"],
            "execution_environment_id": api.ee(EE),
        },
    )
    first = api.wait_finished(
        api.call("POST", f"/templates/{t['id']}/launch", {"extra_vars": {"greeting": "servus"}})["id"]
    )
    second = api.wait_finished(
        api.call("POST", f"/templates/{t['id']}/launch", {"extra_vars": {"greeting": "hallo"}})["id"]
    )

    page.goto(f"{ui}/jobs/{second['id']}")
    page.get_by_role("button", name=f"Compare with #{first['number']}").click()
    expect(page).to_have_url(re.compile(rf"/jobs/compare\?a={first['id']}&b={second['id']}"))
    expect(page.get_by_role("heading", name="Compare runs")).to_be_visible()
    differs = page.get_by_role("grid", name="Launched differently")
    expect(row(page, "greeting")).to_contain_text("servus")
    expect(row(page, "greeting")).to_contain_text("hallo")
    expect(differs).to_be_visible()
    # Same results: with only differences, nothing; all of them show the grid.
    expect(page.get_by_role("region", name="Tasks")).to_contain_text("The same results")
    page.get_by_text("Only differences").click()
    grid = page.get_by_role("grid", name="Tasks by host")
    expect(grid).to_contain_text("Show a variable")
    grid.get_by_role("button", name="Show a variable on localhost").click()
    details = page.get_by_role("region", name="Show a variable", exact=True)
    expect(details.locator(".glodrik-compare-marked")).to_have_count(2)
    expect(details.locator(".glodrik-compare-marked").first).to_contain_text("greeting=servus")
    expect(details.locator(".glodrik-compare-marked").last).to_contain_text("greeting=hallo")

    # Two runs chosen in the template's Jobs tab: Compare, the earlier one first.
    page.goto(f"{ui}/templates/{t['id']}?tab=jobs")
    runs = page.get_by_role("grid", name="Jobs")
    for n in (first["number"], second["number"]):
        runs.get_by_role("row").filter(has_text=f"#{n}").get_by_role("checkbox").check()
    page.get_by_role("button", name="Compare", exact=True).click()
    expect(page).to_have_url(re.compile(rf"/jobs/compare\?a={first['id']}&b={second['id']}"))


def test_search_kept_going_back(page, ui, api, resources):
    """The lists' search text is in the URL: fast typing loses nothing, and going back finds it again."""
    notifier = api.call(  # without any, there's no search
        "POST",
        "/notifiers",
        {
            "name": f"search-{resources['n']}",
            "team_id": resources["team_id"],
            "kind": "slack",
            "webhook_url": "https://hooks.slack.com/services/T0/B0/none",
        },
    )
    for path, box in (
        ("projects", "Find a project"),
        ("inventories", "Find an inventory"),
        ("credentials", "Find a credential"),
        ("environments", "Find an environment"),
        ("notifications", "Find a notifier"),
        ("users", "Find a user"),
    ):
        page.goto(f"{ui}/{path}")
        field = page.get_by_role("textbox", name=box)
        field.press_sequentially("no such thing")
        expect(field).to_have_value("no such thing")
        expect(page).to_have_url(re.compile(r"[?&]q=no(\+|%20)such(\+|%20)thing"))
        page.get_by_role("link", name="Overview", exact=True).first.click()
        expect(page).to_have_url(re.compile("/overview"))
        expect(field).to_have_count(0)
        page.go_back()
        expect(field).to_have_value("no such thing")
        field.fill("")
        expect(page).not_to_have_url(re.compile(r"[?&]q="))
    api.call("DELETE", f"/notifiers/{notifier['id']}")
    page.goto(f"{ui}/overview")


def test_projects_list(page, resources):
    """Counts by status, search, a status filter and its removable label."""
    name = resources["project"]
    page.get_by_role("region", name="Workspace").get_by_role("link", name="Projects", exact=True).click()
    expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()
    # Source status: the projects by state, its legend filters the list; sync activity of the last 7 days.
    health = page.get_by_role("region", name="Project source status")
    expect(health).not_to_contain_text("Current status")
    expect(page.get_by_role("button", name="Live updates")).to_have_attribute("aria-pressed", "true")  # as the Overview
    expect(health.locator("canvas")).to_have_count(1)
    expect(page.get_by_role("region", name="Sync activity").locator("canvas")).to_have_count(1)
    local = health.get_by_role("button", name=re.compile(r"^Local \(\d+\)$"))
    local.click()
    expect(local).to_have_attribute("aria-pressed", "true")
    expect(page.get_by_role("grid", name="Projects").get_by_role("row").filter(has_text="Synced")).to_have_count(0)
    # The charts count what the filters leave, the status filter too: no synced projects, so no syncs.
    expect(health.get_by_role("button", name="Synced (0)", exact=True)).to_be_visible()
    expect(page.get_by_role("region", name="Sync activity")).to_contain_text("Successful (0)")
    local.click()
    page.get_by_role("textbox", name="Find a project").fill(name)
    projects = page.get_by_role("grid", name="Projects")
    expect(projects.get_by_role("row")).to_have_count(2)  # the header and the project
    expect(row(page, name)).to_contain_text("Local")
    expect(
        row(page, name).locator(".glodrik-badge-neutral", has_text="Local")
    ).to_be_visible()  # a badge: grey, nothing to sync
    # The pencil opens the edit page directly; Delete is in the "…" only, and asks first.
    expect(row(page, name).get_by_role("button", name=re.compile("^Delete "))).to_have_count(0)
    row_action(page, name, "Delete")
    dialog = page.get_by_role("dialog", name="Delete project?")
    expect(dialog.get_by_role("list", name="Project")).to_contain_text(name)
    page.get_by_role("dialog").get_by_role("button", name="Cancel").click()
    row_action(page, name, "Edit")
    expect(page).to_have_url(re.compile(r"/projects/[0-9a-f-]+/edit$"))
    expect(page.get_by_role("heading", name="Edit project", level=1)).to_be_visible()
    page.go_back()
    # Going back finds the search again.
    expect(page.get_by_role("textbox", name="Find a project")).to_have_value(name)
    # The health counts what the search leaves: only this project, a local one.
    expect(health.get_by_role("button", name="Local (1)", exact=True)).to_be_visible()
    expect(health.get_by_role("button", name="Synced (0)", exact=True)).to_be_visible()
    # The one table footer (TableFooter): "1 - 1 of 1" with the arrows, no count of its own beside it.
    footer = page.locator(".glodrik-table-footer")
    expect(footer).not_to_contain_text("1 project")
    expect(footer.locator(".pf-v6-c-pagination")).to_contain_text(re.compile(r"1\s*-\s*1\s*of\s*1"))
    expect(footer.get_by_role("button", name=re.compile("next page", re.I))).to_be_disabled()
    page.get_by_role("button", name="Status").first.click()  # the filter (the column's header sorts)
    page.get_by_role("menuitem", name="Failed").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("heading", name="No project matches")).to_be_visible()
    page.get_by_role("button", name="Clear all filters").first.click()
    expect(row(page, name)).to_be_visible()

    # Keys: / searches, j moves to a row, Enter opens it; ? lists the keys; n starts a new project.
    page.get_by_role("heading", name="Projects", level=1).click()  # out of the search field
    page.keyboard.press("/")
    expect(page.get_by_role("textbox", name="Find a project")).to_be_focused()
    page.keyboard.type(name)
    expect(projects.get_by_role("row")).to_have_count(2)
    page.get_by_role("heading", name="Projects", level=1).click()
    page.keyboard.press("?")
    keys = page.get_by_role("dialog", name="Keyboard shortcuts")
    expect(keys).to_contain_text("Sync the project")  # this page's keys
    expect(keys).to_contain_text("Search")  # and those of every page
    page.keyboard.press("Escape")
    # No hint and no count under the list; the footer's "Keyboard shortcuts" opens the same help.
    expect(page.get_by_text("for keyboard keys")).to_have_count(0)
    page.get_by_role("contentinfo").get_by_role("button", name="Keyboard shortcuts").click()
    expect(keys).to_contain_text("Sync the project")
    page.keyboard.press("Escape")
    page.keyboard.press("j")
    expect(row(page, name).get_by_role("link", name=name, exact=True)).to_be_focused()
    page.keyboard.press("Enter")
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
    page.go_back()
    expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()
    page.keyboard.press("n")
    expect(page.get_by_role("heading", name="New project", level=1)).to_be_visible()
    page.get_by_role("button", name="Cancel").click()


def test_project_page(page, resources, api):
    """A project's page: header, the source and settings cards, and the Permissions and Jobs tabs."""
    name = resources["project"]
    page.get_by_role("region", name="Workspace").get_by_role("link", name="Projects", exact=True).click()
    page.get_by_role("textbox", name="Find a project").fill(name)
    page.get_by_role("link", name=name, exact=True).click()
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
    expect(page.get_by_role("region", name="Source control")).to_contain_text("Local directory")
    expect(page.get_by_role("region", name="Sync behavior")).to_have_count(0)  # only git projects sync
    expect(page.get_by_role("main")).to_contain_text(f"Owner: {resources['team']}")
    page.get_by_role("tab", name="Permissions").click()
    expect(page.get_by_role("region", name="Assignments", exact=True)).to_be_visible()  # the tiles, then the list
    page.get_by_role("button", name="About project roles").click()
    expect(page.get_by_role("dialog")).to_contain_text("Viewer")
    page.keyboard.press("Escape")
    # Grant a user Use, change it to Editor, then remove their permissions.
    username = f"project-viewer-{resources['n']}"
    user = api.call("POST", "/users", {"username": username, "password": "project member password!"})
    page.get_by_role("button", name="Grant access").click()
    expect(page.get_by_role("region", name="Users", exact=True)).to_be_visible()  # a card per kind, as a form
    expect(page.get_by_role("button", name="Grant access")).to_be_disabled()
    page.get_by_label("Find a user", exact=True).fill(username)
    page.get_by_role("option", name=re.compile(username)).click()
    page.get_by_role("button", name=f"Role of {username}").click()
    page.get_by_role("option", name=re.compile(r"^Use")).click()  # each role with what it allows
    expect(page.get_by_text("1 new assignment")).to_be_visible()
    page.get_by_role("button", name="Grant access").click()
    access = page.get_by_role("grid", name=f"Access to {name}")
    direct = access.get_by_role("row").filter(has_text=username).filter(has_text="Direct")
    expect(direct).to_contain_text("Use")
    expect(page.get_by_role("button", name="Direct: 1")).to_be_visible()
    direct.get_by_role("button", name=f"Edit {username}").click()
    page.get_by_role("dialog").get_by_text("Change role", exact=True).click()
    page.get_by_role("dialog").get_by_label("Editor", exact=True).check()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(direct).to_contain_text("Editor")
    direct.get_by_role("button", name=f"More actions for {username}").click()
    page.get_by_role("menuitem", name="Remove", exact=True).click()
    confirm = page.get_by_role("dialog")
    expect(confirm.get_by_role("list", name="Assignment")).to_contain_text(username)
    expect(confirm).to_contain_text("Editor")
    confirm.get_by_role("button", name="Remove", exact=True).click()
    expect(direct.get_by_text("No permissions", exact=True)).to_be_visible()
    direct.get_by_role("button", name=f"More actions for {username}").click()
    page.get_by_role("menuitem", name="Delete", exact=True).click()
    deleting = page.get_by_role("dialog", name="Delete assignment?")
    expect(deleting.get_by_role("list", name="Assignment")).to_contain_text(username)
    deleting.get_by_role("button", name="Delete assignment", exact=True).click()
    expect(access.get_by_role("row").filter(has_text=username)).to_have_count(0)
    api.call("DELETE", f"/users/{user['id']}")
    # Sharing with another team: on the grant access page, for use; its objects may then refer to the project.
    org = api.call("GET", f"/teams/{resources['team_id']}")["organization_id"]
    other = api.call("POST", "/teams", {"organization_id": org, "name": f"Share {resources['n']}"})
    page.get_by_role("button", name="Grant access").click()
    page.get_by_label("Find a team", exact=True).click()
    page.get_by_role("option", name=re.compile(other["name"])).click()
    page.get_by_role("button", name="Grant access").click()
    shared = access.get_by_role("row").filter(has_text=other["name"])
    expect(shared).to_contain_text("Team")
    shared.get_by_role("button", name=f"More actions for {other['name']}").click()
    page.get_by_role("menuitem", name="Stop sharing").click()
    page.get_by_role("dialog").get_by_role("button", name="Stop sharing").click()
    expect(shared).to_have_count(0)
    api.call("DELETE", f"/teams/{other['id']}")
    # Jobs: a launch shows with its number and playbook; filters live in the URL.
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"Runs {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": resources["inventory_id"],
            "playbook": "hello.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.call("POST", f"/templates/{t['id']}/launch", {})
    page.get_by_role("tab", name="Jobs").click()
    expect(page).to_have_url(re.compile(r"tab=jobs"))
    # The tab starts with its charts; Live updates is in the page's header, Export in the toolbar.
    expect(page.get_by_role("heading", name="Jobs", exact=True)).to_have_count(0)
    expect(page.get_by_role("button", name="Live updates")).to_be_visible()
    expect(
        page.locator(".glodrik-runs .pf-v6-c-toolbar").get_by_role("button", name="Export", exact=True)
    ).to_be_visible()
    expect(page.locator(".glodrik-table-footer")).not_to_contain_text("Times shown in")
    runs = page.get_by_role("grid", name="Jobs")
    run = runs.get_by_role("row").filter(has_text=f"#{job['number']}")
    expect(run).to_contain_text("hello.yml")
    expect(run).to_contain_text(api.username)
    expect(run.locator(".glodrik-run-icon.glodrik-tone-automation")).to_have_count(1)
    expect(run.locator(".glodrik-job-status.glodrik-badge")).to_have_count(1)  # the Overview's badge
    # The charts count what the list shows: the project's syncs and its jobs.
    expect(page.get_by_role("region", name="Job activity")).to_contain_text("Jobs and syncs")
    # Sorted by the API, by the headers; newest first again leaves the URL.
    runs.get_by_role("button", name="Started / duration").click()
    expect(page).to_have_url(re.compile(r"sort=started&dir=asc"))
    runs.get_by_role("button", name="Started / duration").click()
    expect(page).not_to_have_url(re.compile(r"dir="))
    page.locator(".glodrik-runs .pf-v6-c-toolbar").get_by_role("button", name="Status").click()  # the filter
    page.get_by_role("menuitem", name=re.compile(r"^Canceled")).click()
    page.keyboard.press("Escape")
    expect(page).to_have_url(re.compile(r"status=canceled"))
    expect(page.get_by_text("No job run matches")).to_be_visible()
    page.get_by_role("button", name="Clear the filters").click()
    expect(run).to_be_visible()
    page.get_by_role("textbox", name="Find a job").fill(f"#{job['number']}")
    expect(page).to_have_url(re.compile(r"q=%23"))
    expect(runs.get_by_role("row")).to_have_count(2)  # the header and the run
    # Statistics: figures and charts, all Glodrik's own.
    page.get_by_role("tab", name="Statistics").click()
    expect(page.get_by_role("region", name="Job runs")).to_be_visible()  # no heading: the filters, then the figures
    expect(page.get_by_role("region", name="Activity heatmap")).to_be_visible()
    expect(page.get_by_label("Incl. sync jobs")).to_have_count(0)  # a local project has no syncs to add
    page.get_by_role("button", name="7 days").click()
    expect(page.get_by_role("button", name="7 days")).to_have_attribute("aria-pressed", "true")
    # The filters are the lists' ones: several choices, shown as removable labels.
    page.get_by_role("button", name="Template").click()
    page.get_by_role("menuitem", name=f"Runs {resources['n']}").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("region", name="Job runs")).to_contain_text("1")
    page.get_by_role("button", name="Clear all filters").click()
    for title in ("Job activity", "Execution duration", "Playbook usage", "Failure hotspots"):
        expect(page.get_by_role("region", name=title)).to_be_visible()
    activity = page.get_by_role("region", name="Job activity")
    expect(activity.locator("canvas")).to_have_count(1)
    # The chart's link opens the job runs of the chart's period.
    activity.get_by_role("link", name="Open the job runs list").click()
    expect(page).to_have_url(re.compile(r"tab=jobs.*&from=\d+&to=\d+"))
    expect(page.get_by_role("button", name=re.compile(r"\d{4}-\d{2}-\d{2} – "))).to_be_visible()
    expect(run).to_be_visible()
    # Used by lists what uses the project, with the playbook each runs; found by its playbook.
    page.get_by_role("tab", name="Used by").click()
    expect(page).to_have_url(re.compile(r"tab=used"))
    page.get_by_role("textbox", name="Find a template or source").fill("hello")
    used = page.get_by_role("grid", name="Used by").get_by_role("row").filter(has_text=f"Runs {resources['n']}")
    expect(used).to_contain_text("Template")
    expect(used).to_contain_text("hello.yml")
    used.get_by_role("link").click()
    expect(page).to_have_url(re.compile(f"/templates/{t['id']}"))
    page.go_back()
    # A project a template uses can't be deleted: the dialog names the template.
    page.get_by_role("button", name="More actions", exact=True).click()  # the page's, not a row's
    page.get_by_role("menuitem", name="Delete project").click()
    confirm = page.get_by_role("dialog")
    expect(confirm).to_contain_text(f"Runs {resources['n']}")
    expect(confirm.get_by_role("button", name="Delete project")).to_be_disabled()
    confirm.get_by_role("button", name="Cancel").click()
    page.get_by_role("link", name="Projects").first.click()
    expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()


def test_git_project_details(page, ui, api):
    """Git details: the scoped charts and links, collapsible settings and the synced content table."""
    name = f"catalog-{uuid.uuid4().hex[:6]}"
    project = api.call(
        "POST",
        "/projects",
        {
            "name": name,
            "kind": "git",
            "url": "https://github.com/ansible/ansible-examples.git",
            "description": "Example playbooks for the development team.",
            "allow_branch_override": True,
            "install_requirements": True,
        },
    )
    route = f"**/api/projects/{project['id']}"
    revision = "b5058654" + "0" * 32
    samples = {
        "branch": None,
        "revision": revision,
        "content_revision": None,
        "synced_at": "2026-11-24T15:00:00Z",
        "job_id": str(uuid.uuid4()),
        "playbooks": [
            {
                "name": "Provision instances",
                "path": f"{'examples' if i < 20 else 'site'}/playbook-{i:02d}.yml",
                "plays": [
                    {
                        "name": "Provision instances",
                        "hosts": "all",
                        "become": True,
                        "roles": ["common", {"role": "nginx", "tags": ["web"]}],
                    },
                    {"import_playbook": "db.yml"},
                ],
                "plays_more": 0,
                "tags": [
                    {"play": "Provision instances", "tags": ["always", "web"]},
                    {"play": "Set up the database", "tags": ["db"]},
                ],
            }
            for i in range(22)
        ],
        "roles": [
            {
                "name": "common",
                "path": "roles/common",
                "source": "repository",
                "version": None,
                "description": "Shared configuration",
                "meta": {
                    "author": "ops",
                    "issue_tracker_url": "https://example.org/issues",
                    "platforms": [{"name": "EL", "versions": ["9"]}],
                    "dependencies": ["base"],
                },
            },
            {
                "name": "acme.tools.inner",
                "path": ".glodrik/collections/ansible_collections/acme/tools/roles/inner",
                "source": "requirements",
                "version": "0.3.0",
                "description": None,
                "meta": None,
                "collection": "acme.tools",
            },
        ],
        "collections": [
            {
                "name": "acme.tools",
                "path": ".glodrik/collections/ansible_collections/acme/tools",
                "source": "requirements",
                "version": "0.3.0",
                "description": "Tools",
                "meta": None,
            }
        ],
    }

    def projected_state(req):
        response = req.fetch()
        req.fulfill(
            response=response,
            json={
                **response.json(),
                "revision": revision,
                "synced_branch": "master",
                "sync_status": "successful",
                "synced_at": samples["synced_at"],
            },
        )

    def sample_activity(req):
        from datetime import timedelta
        from urllib.parse import parse_qs

        params = parse_qs(urlparse(req.request.url).query)
        if params.get("project") != [project["id"]]:
            return req.fallback()
        sync = params.get("template") == ["sync"]
        start = datetime.fromisoformat(params["start"][0]).date()
        req.fulfill(
            json=[
                {
                    "day": str(start + timedelta(days=i)),
                    "runs": 9,
                    "successful": (i % 5) + 1,
                    "failed": i % 3,
                    "canceled": 0 if sync else i % 2,
                    "median_duration": 24 + i % 8 * 4,
                    "p95_duration": 78,
                }
                for i in range(30)
            ]
        )

    page.route(route, projected_state)
    page.route(route + "/content", lambda req: req.fulfill(json=samples))
    page.route("**/api/job-runs/activity?*", sample_activity)
    page.set_viewport_size({"width": 1586, "height": 992})
    try:
        path = f"{ui}/projects/{project['id']}"
        page.goto(path)
        breadcrumb = page.get_by_role("navigation", name="Current section")
        projects_link = breadcrumb.get_by_role("link", name="Projects")
        expect(projects_link).to_have_attribute("href", "/projects")
        expect(projects_link).to_have_css("text-decoration-line", "none")
        projects_link.hover()
        expect(projects_link).to_have_css("text-decoration-line", "underline")
        expect(projects_link).to_have_css("text-decoration-style", "solid")
        expect(breadcrumb.get_by_text(name)).to_be_visible()
        expect(page.get_by_role("main").get_by_role("link", name="Projects", exact=True)).to_have_count(0)
        sync = page.get_by_role("button", name="Sync project")
        live = page.get_by_role("button", name="Live updates")
        assert live.bounding_box()["x"] < sync.bounding_box()["x"]
        for card in ("Source control", "Sync behavior"):
            edit = page.get_by_role("region", name=card).get_by_role("button", name="Edit", exact=True)
            expect(edit).to_have_css("text-decoration-line", "none")
            edit.hover()
            assert edit.evaluate("el => getComputedStyle(el).textDecorationStyle") != "dotted"
        page.get_by_role("region", name="Source control").get_by_role("button", name="Edit", exact=True).click()
        expect(page).to_have_url(f"{path}/edit")
        page.go_back()
        for title in ("Sync outcomes", "Sync duration", "Jobs using this project"):
            expect(page.get_by_role("region", name=title).locator("canvas")).to_have_count(1)
        # Every option of the edit form, with its label, nothing collapsed.
        source = page.get_by_role("region", name="Source control")
        for term in (
            "Source type",
            "Source credential",
            "Repository URL",
            "Branch / tag / commit",
            "Proxy",
            "Certificate authorities",
            "Allow branch override",
            "Track submodules",
            "Git LFS",
        ):
            expect(source.get_by_text(term, exact=True)).to_be_visible()
        sync_card = page.get_by_role("region", name="Sync behavior")
        for term in ("Update on launch", "Install requirements", "Sync on push", "Cache timeout", "Sync timeout"):
            expect(sync_card.get_by_text(term, exact=True)).to_be_visible()
        live = page.get_by_role("button", name="Live updates")
        live.click()
        expect(page.get_by_role("button", name="Paused")).to_have_attribute("aria-pressed", "false")
        page.get_by_role("button", name="Paused").click()
        expect(live).to_have_attribute("aria-pressed", "true")
        # Details sums the content up; each count opens its category on the Content tab.
        source = page.get_by_role("region", name="Source control")
        expect(source).to_contain_text("22 playbooks · 2 roles · 1 collection")
        expect(page.get_by_role("region", name="Automation content")).to_have_count(0)
        expect(source.locator(".glodrik-content-count .glodrik-tone-automation")).to_have_count(3)
        expect(page.locator("h1 .glodrik-kind-title-icon.glodrik-tone-automation")).to_have_count(1)
        source.get_by_role("link", name="2 roles").click()
        expect(page).to_have_url(re.compile(r"tab=content&content=roles"))
        expect(page.get_by_role("tab", name="Content")).to_have_attribute("aria-selected", "true")
        page.get_by_role("tab", name="Details").click()
        source.get_by_role("link", name="22 playbooks").click()
        expect(page).to_have_url(re.compile(r"tab=content$"))
        content = page.get_by_role("main")
        expect(content.get_by_role("button", name="Playbooks: 22")).to_have_attribute("aria-pressed", "true")
        expect(content.get_by_role("region", name="Playbooks by directory").locator("canvas")).to_have_count(1)
        first = content.get_by_role("button", name="playbook-00.yml")
        # A playbook opens beside the list, as a history entry does: its plays' options, a link to the file.
        first.click()
        expect(page).to_have_url(re.compile(r"playbook=examples%2Fplaybook-00\.yml"))
        details = page.get_by_role("region", name="Playbook details")
        expect(details.get_by_role("heading", level=2)).to_have_text("playbook-00.yml")
        expect(details).to_contain_text("b5058654")
        expect(details.get_by_role("link", name="View source")).to_have_attribute(
            "href", f"https://github.com/ansible/ansible-examples/blob/{revision}/examples/playbook-00.yml"
        )
        expect(details.get_by_role("region", name="Play 1")).to_contain_text("become")
        expect(details.get_by_role("region", name="Play 1")).to_contain_text("role: nginx")
        expect(details.get_by_role("region", name="Play 2")).to_contain_text("Imports db.yml")
        # Below the plays their tags, as ansible-playbook --list-tags gave them (an import's plays by their names).
        tags = details.get_by_role("region", name="Tags")
        expect(tags).to_contain_text("Provision instances")
        expect(tags).to_contain_text("web")
        expect(tags).to_contain_text("Set up the database")
        details.get_by_role("button", name="Close the details").click()
        expect(details).to_have_count(0)
        # The Directory filter (the chart's bars set it too): top-level directories.
        content.locator(".pf-v6-c-toolbar").get_by_role(
            "button", name="Directory"
        ).click()  # the filter, not the header
        page.get_by_role("menuitem", name=re.compile(r"^site")).click()
        page.keyboard.press("Escape")
        expect(content.get_by_role("button", name="playbook-21.yml")).to_be_visible()
        expect(content.get_by_role("button", name="playbook-00.yml")).to_have_count(0)
        content.get_by_role("button", name="Clear all filters").click()
        content.get_by_role("button", name=re.compile("next page", re.I)).click()
        expect(content.get_by_role("button", name="playbook-21.yml")).to_be_visible()
        content.get_by_role("textbox", name="Find a playbook").fill("playbook-03")
        expect(content.get_by_role("button", name="playbook-03.yml")).to_be_visible()
        expect(content.get_by_role("button", name="playbook-04.yml")).to_have_count(0)
        content.get_by_role("button", name="Roles: 2").click()
        expect(page).to_have_url(re.compile(r"content=roles"))
        expect(content.get_by_role("grid", name="Roles")).to_contain_text("common")
        # A role opens beside the list too: what its meta/main.yml says, a link to its directory.
        content.get_by_role("button", name="common").click()
        expect(page).to_have_url(re.compile(r"item=repository%3Aroles%2Fcommon"))
        role = page.get_by_role("region", name="Role details")
        expect(role.get_by_role("heading", level=2)).to_have_text("common")
        expect(role.get_by_role("region", name="Metadata")).to_contain_text("dependencies")
        expect(role.get_by_role("region", name="Metadata")).to_contain_text("base")
        expect(role.get_by_role("link", name="https://example.org/issues")).to_have_attribute(
            "href", "https://example.org/issues"
        )
        expect(role.get_by_role("link", name="View source")).to_have_attribute(
            "href", f"https://github.com/ansible/ansible-examples/blob/{revision}/roles/common"
        )
        # A collection's roles are listed with it, and it names them.
        content.get_by_role("button", name="Collections: 1").click()
        content.get_by_role("button", name="acme.tools").click()
        tools = page.get_by_role("region", name="Collection details")
        expect(tools).to_contain_text("inner")
        expect(tools.get_by_role("link", name="View source")).to_have_count(0)
        content.get_by_role("button", name="Playbooks: 22").click()
        expect(first).to_be_visible()
        for theme in ("dark", "light"):
            if theme == "light":
                page.get_by_role("button", name="Switch to light theme").click()
            for route_path, label, screen in (
                (path, name, "details"),
                (f"{ui}/projects", "Projects", "projects"),
                (f"{ui}/overview", "Overview", "overview"),
            ):
                page.goto(route_path)
                expect(page.get_by_role("heading", name=label, level=1)).to_be_visible()
                expect(page.locator("canvas").first).to_be_visible()
                if artifacts := getattr(page, "design_artifacts", None):
                    page.screenshot(path=artifacts / f"{screen}-{theme}.png", full_page=True)
        page.goto(path)
        page.get_by_role("region", name="Sync duration").get_by_role("link", name="Open the project syncs list").click()
        expect(page).to_have_url(re.compile(r"tab=jobs&template=sync&from=\d+&to=\d+"))
        expect(page.get_by_role("region", name="Job activity")).to_contain_text("Syncs")
        expect(page.locator(".glodrik-runs .pf-v6-c-toolbar")).to_contain_text("Period")  # the chart's span, removable
        page.go_back()
        page.get_by_role("region", name="Jobs using this project").get_by_role(
            "link", name="Open the jobs using this project list"
        ).click()
        expect(page).to_have_url(re.compile(r"tab=jobs&template=playbook&from=\d+&to=\d+"))
        page.goto(f"{path}?tab=content")
        page.set_viewport_size({"width": 390, "height": 850})
        expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
        expect(first).to_be_visible()
        if artifacts := getattr(page, "design_artifacts", None):
            page.screenshot(path=artifacts / "details-narrow.png", full_page=True)
        main = page.locator("main")
        try:
            page.wait_for_function(
                "() => { const main = document.querySelector('main'); return main.scrollWidth <= main.clientWidth + 1; }",  # noqa: E501
                timeout=3000,
            )
        except sync_api.TimeoutError:
            print(
                main.evaluate("""el => {
                const edge = el.getBoundingClientRect().right;
                const s = getComputedStyle(el);
                return { width: el.clientWidth, scroll: el.scrollWidth, edge, overflow: s.overflowX,
                    outside: [...el.querySelectorAll("*")].filter(node => node.getBoundingClientRect().right > edge + 1)
                        .slice(0, 48).map(node => [node.tagName, String(node.className), node.getBoundingClientRect().right]) };
            }""")  # noqa: E501
            )
            raise

        breadcrumb.get_by_role("link", name="Projects").click()
        expect(page).to_have_url(f"{ui}/projects")
    finally:
        page.unroute_all(behavior="wait")
        page.set_viewport_size({"width": 1400, "height": 900})
        dark = page.get_by_role("button", name="Switch to dark theme")
        if dark.is_visible():
            dark.click()
        page.goto(f"{ui}/projects")


def test_library_install_guide(page, ui):
    page.goto(f"{ui}/library/install")
    expect(page.get_by_role("heading", name="Use the Library")).to_be_visible()
    setup = page.get_by_role("region", name="Connect to Glodrik")
    expect(setup.get_by_role("button", name="Copy ansible.cfg")).to_be_visible()
    setup.get_by_role("button", name="Create token", exact=True).click()
    dialog = page.get_by_role("dialog", name="API tokens")
    expect(dialog).to_be_visible()
    page.keyboard.press("Escape")
    expect(dialog).to_have_count(0)

    publish = page.get_by_role("region", name="Publish a collection")
    expect(publish.get_by_role("button", name="Copy build command")).to_be_visible()
    expect(publish.get_by_role("button", name="Copy publish command")).to_be_visible()
    context = page.get_by_role("button", name="Using this library in Glodrik")
    expect(context).to_have_attribute("aria-expanded", "false")
    context.click()
    expect(context).to_have_attribute("aria-expanded", "true")
    expect(page.get_by_text("Glodrik’s own syncs and test runs", exact=False)).to_be_visible()
    page.get_by_role("link", name="Browse collections").click()
    expect(page).to_have_url(re.compile(r"/library/collections$"))
    page.go_back()
    page.get_by_role("link", name="Browse roles").click()
    expect(page).to_have_url(re.compile(r"/library/roles$"))


def test_library_content_link_on_mobile(page, ui, api):
    """A link to a collection's module opens its documentation on the page of the contents list it's on, and on a
    phone scrolls to it; choosing another and closing it updates the link."""
    collection_id = str(uuid.uuid4())
    version_id = str(uuid.uuid4())
    collection_route = f"**/api/collections/{collection_id}"
    version_route = f"**/api/collection-versions/{version_id}"
    version = {
        "id": version_id,
        "version": "1.0.0",
        "state": "ok",
        "source": "upload",
        "created_at": "2026-12-01T10:00:00Z",
    }
    collection = {
        "id": collection_id,
        "kind": "collection",
        "namespace_id": str(uuid.uuid4()),
        "namespace": "example",
        "name": "deployment",
        "organization_id": api.team["organization_id"],
        "access": ["view"],
        "versions": [version],
    }
    contents = [
        {"content_type": "module", "name": f"target_{i:02}", "description": "Inspect a deployment target"}
        for i in range(1, 42)
    ]
    docs_route = version_route + "/docs/module/*"
    page.route(collection_route, lambda req: req.fulfill(json=collection))
    page.route(version_route, lambda req: req.fulfill(json={**version, "contents": contents}))
    page.route(docs_route, lambda req: req.fulfill(json={"doc": {"short_description": "Inspect a target"}}))
    viewport = page.viewport_size
    page.set_viewport_size({"width": 390, "height": 844})
    try:
        page.goto(f"{ui}/library/collections/{collection_id}?tab=contents&content=module%2Ftarget_25")
        docs = page.get_by_role("region", name="Documentation", exact=True)
        expect(docs.get_by_role("heading", name="example.deployment.target_25")).to_be_in_viewport()
        expect(page.get_by_role("button", name="target_25")).to_have_attribute("aria-pressed", "true")
        expect(page.get_by_role("button", name="target_01")).to_have_count(0)
        page.get_by_role("button", name="target_26").click()
        expect(page).to_have_url(re.compile("content=module%2Ftarget_26"))
        expect(docs.get_by_role("heading", name="example.deployment.target_26")).to_be_in_viewport()
        page.get_by_role("button", name="Close the documentation").click()
        expect(docs).to_have_count(0)
        expect(page).to_have_url(re.compile(r"\?tab=contents$"))
    finally:
        page.unroute(collection_route)
        page.unroute(version_route)
        page.unroute(docs_route)
        page.set_viewport_size(viewport)


def test_library_versions_and_roles(page, ui, api):
    """A collection's versions sort by every column and page; one being imported can't be deleted, nor the
    collection then, and Live updates pauses following the import. The Roles list tells standalone roles from those
    in collections; a standalone role is deprecated and deleted from its row, and its page has no Contents. The
    charts' legends above the Roles and Namespaces lists set their filters."""
    org = api.team["organization_id"]
    collection_id = str(uuid.uuid4())
    versions = [
        {
            "id": str(uuid.uuid4()),
            "collection_id": collection_id,
            "version": f"1.{i}.0",
            "state": "importing" if i == 24 else "ok",
            "source": "upload",
            "size": 1000 * (i + 1),
            "requires_ansible": ">=2.15",
            "created_at": f"2026-11-{i + 1:02}T10:00:00Z",
        }
        for i in range(25)
    ]
    owned = {"organization_id": org, "team_id": None, "tags": [], "deprecated": False, "synced": False}
    owned |= {"namespace_avatar": None, "created_at": "2026-11-01T10:00:00Z", "updated_at": "2026-11-01T10:00:00Z"}
    collection = {
        **owned,
        "id": collection_id,
        "kind": "collection",
        "namespace_id": str(uuid.uuid4()),
        "namespace": "example",
        "name": "deployment",
        "access": ["view", "use", "edit"],
        "latest_version": "1.23.0",
        "version_count": 25,
        "description": "",
        "versions": versions,
    }
    standalone = {
        **owned,
        "id": str(uuid.uuid4()),
        "kind": "role",
        "namespace_id": str(uuid.uuid4()),
        "namespace": "example",
        "name": "webserver",
        "access": ["view", "edit"],
        "latest_version": "1.0.0",
        "version_count": 1,
        "description": "A web server",
    }
    bundled = {**standalone, "id": str(uuid.uuid4()), "name": "nginx", "description": "nginx in a collection"}
    deleted: list[str] = []

    def standalone_role(req):
        if req.request.method == "DELETE":
            deleted.append(req.request.url)
            return req.fulfill(status=204)
        return req.fulfill(json=standalone)

    bundled |= {"namespace": "example", "collection": "deployment", "collection_id": collection_id}
    namespaces = [
        {
            **owned,
            "id": str(uuid.uuid4()),
            "name": name,
            "description": "",
            "links": [],
            "synced": synced,
            "avatar_sha256": None,
            "avatar_source": None,
            "access": ["view"],
            "collection_count": count,
            "role_count": 0,
            "latest_at": None,
        }
        for name, synced, count in (("community", True, 3), ("acme", False, 1))
    ]
    routes = {
        f"**/api/collections/{collection_id}": lambda req: req.fulfill(json=collection),
        f"**/api/collection-versions/{versions[23]['id']}": lambda req: req.fulfill(
            json={**versions[23], "contents": []}
        ),
        f"**/api/collection-versions/{versions[24]['id']}": lambda req: req.fulfill(
            json={**versions[24], "contents": []}
        ),
        f"**/api/collections/{collection_id}/used-by": lambda req: req.fulfill(json=[]),
        "**/api/collections?*": lambda req: req.fulfill(json=[standalone]),
        "**/api/collection-roles?*": lambda req: req.fulfill(json=[bundled]),
        "**/api/namespaces?*": lambda req: req.fulfill(json=namespaces),
        f"**/api/collections/{standalone['id']}": standalone_role,
        f"**/api/collections/{standalone['id']}/used-by": lambda req: req.fulfill(json=[]),
    }
    for pattern, handler in routes.items():
        page.route(pattern, handler)
    try:
        page.goto(f"{ui}/library/collections/{collection_id}?tab=versions")
        table = page.get_by_role("grid", name="Versions")
        rows = table.locator("tbody tr")
        expect(rows).to_have_count(20)
        expect(rows.first).to_contain_text("1.24.0")
        page.get_by_role("button", name="More actions for 1.24.0").click()
        expect(page.get_by_role("menuitem", name=re.compile("^Delete"))).to_have_attribute("aria-disabled", "true")
        page.keyboard.press("Escape")
        page.get_by_role("button", name="More actions", exact=True).click()
        expect(page.get_by_role("menuitem", name=re.compile("^Delete collection"))).to_have_attribute(
            "aria-disabled", "true"
        )
        page.keyboard.press("Escape")
        # Live updates: paused, the import stays as it was; resumed, the page catches up. Once nothing is being
        # imported, Used by has nothing to update.
        page.get_by_role("button", name="Live updates").click()
        versions[24]["state"] = "ok"
        page.wait_for_timeout(3000)  # longer than a refresh
        expect(rows.first).to_contain_text("Importing", ignore_case=True)
        page.get_by_role("button", name="Paused").click()
        expect(rows.first).not_to_contain_text("Importing", ignore_case=True)
        live = page.get_by_role("button", name="Live updates")
        expect(live).to_be_visible()
        page.get_by_role("tab", name="Used by").click()
        expect(live).to_have_count(0)
        page.get_by_role("tab", name="Details").click()
        expect(live).to_be_visible()
        page.get_by_role("tab", name="Versions").click()
        table.get_by_role("button", name="Version", exact=True).click()
        expect(rows.first).to_contain_text("1.0.0")
        table.get_by_role("button", name="Size").click()
        expect(rows.first).to_contain_text("1.0.0")
        page.get_by_role("button", name="Go to next page").first.click()
        expect(rows).to_have_count(5)

        page.goto(f"{ui}/library/roles")
        roles = page.get_by_role("grid", name="Roles")
        expect(roles.get_by_role("row").filter(has_text="example.webserver")).to_contain_text("Standalone")
        expect(roles.get_by_role("row").filter(has_text="example.deployment.nginx")).to_contain_text("In a collection")
        # A role in a collection goes with its collection; a standalone one from its row.
        expect(page.get_by_role("button", name="More actions for example.deployment.nginx")).to_have_count(0)
        page.get_by_role("button", name="More actions for example.webserver").click()
        expect(page.get_by_role("menuitem", name="Deprecate role")).to_be_visible()
        page.get_by_role("menuitem", name="Delete").click()
        dialog = page.get_by_role("dialog", name="Delete role?")
        expect(dialog).to_contain_text("example.webserver")
        dialog.get_by_role("button", name="Delete role").click()
        expect(dialog).to_be_hidden()
        assert len(deleted) == 1
        # The charts' legends set the filters: only the roles in collections.
        page.get_by_role("button", name=re.compile(r"^In a collection")).click()
        expect(roles.get_by_role("row").filter(has_text="example.deployment.nginx")).to_have_count(1)
        expect(roles.get_by_role("row").filter(has_text="example.webserver")).to_have_count(0)

        page.goto(f"{ui}/library/namespaces")
        page.get_by_role("button", name=re.compile(r"^Synced")).click()
        namespaces = page.get_by_role("grid", name="Namespaces")
        expect(namespaces.get_by_role("row").filter(has_text="community")).to_have_count(1)
        expect(namespaces.get_by_role("row").filter(has_text="acme")).to_have_count(0)

        # A standalone role's page has no Contents: it would only be the role itself.
        page.goto(f"{ui}/library/roles/{standalone['id']}?tab=contents")
        tabs = page.get_by_role("tablist")
        expect(tabs.get_by_role("tab", name="Details")).to_have_attribute("aria-selected", "true")
        expect(tabs.get_by_role("tab", name="Contents")).to_have_count(0)
    finally:
        for pattern in routes:
            page.unroute(pattern)


def test_remote_source_status(page, ui, api):
    """The remote sources list is laid out as the projects list: its states filter it, and the sources chosen sync
    after the dialog that lists them. A source's state links to its last sync; a canceled sync leaves the state
    before it, with a note."""
    source = api.call(
        "POST",
        "/remote-sources",
        {
            "organization_id": api.team["organization_id"],
            "name": f"ui-remote-{uuid.uuid4().hex[:6]}",
            "url": "https://galaxy.example.com/",
            "collections": [{"name": "example.deployment"}],
        },
    )
    job_id = str(uuid.uuid4())
    canceled = {"sync_status": "canceled", "sync_job_id": job_id, "synced_at": "2026-12-01T10:00:00Z"}
    detail = f"**/api/remote-sources/{source['id']}"

    def patched(route):
        route.fulfill(json={**route.fetch().json(), **canceled})

    try:
        page.goto(f"{ui}/library/remote-sources")
        page.get_by_role("button", name="Never synced", exact=False).first.click()  # the state bar's legend
        row = page.get_by_role("row").filter(has_text=source["name"])
        expect(row).to_contain_text("Never synced")
        row.get_by_role("checkbox").check()
        page.get_by_role("button", name="Sync 1 selected").click()
        dialog = page.get_by_role("dialog", name="Remote sources to sync")
        expect(dialog.get_by_role("list", name="Remote sources to sync")).to_contain_text(source["name"])
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_have_count(0)

        page.goto(f"{ui}/library/remote-sources/{source['id']}")
        expect(page.get_by_text("Never synced").first).to_be_visible()
        expect(page.get_by_text("Not synced yet")).to_be_visible()
        page.route(detail, patched)
        page.reload()
        expect(page.get_by_role("link", name="Synced")).to_have_attribute("href", f"/jobs/{job_id}")
        expect(page.get_by_text("Last sync canceled")).to_be_visible()
        expect(page.get_by_role("button", name="Sync now")).to_have_class(re.compile("pf-m-secondary"))
    finally:
        page.unroute(detail)
        api.call("DELETE", f"/remote-sources/{source['id']}")


def test_git_remote_source(page, ui, api):
    """A git repository's roles as a remote source: on a project, whose connection it uses, so the form asks for
    no URL; a role and a namespace's roles, versions from a branch's commits; its page shows them and the
    project, and its Schedules and Notifications tabs work as a project's. A namespace has a Notifications tab
    too, for its imports. The list shows and filters its type."""
    tag = uuid.uuid4().hex[:6]
    project = api.call(
        "POST", "/projects", {"name": f"ui-roles-{tag}", "url": "https://git.example.com/infra/firewall.git"}
    )
    name = f"ui-git-{tag}"
    source = None
    try:
        page.goto(f"{ui}/library/remote-sources/new")
        page.get_by_label("Name").fill(name)
        page.get_by_label("Owner").click()
        page.get_by_role("option", name="Default", exact=True).click()  # the team, not the organization
        page.get_by_label("Type").click()
        page.get_by_role("option", name="Git repository").click()
        expect(page.get_by_role("region", name="Git repository")).to_be_visible()
        expect(page.get_by_label("Collections")).to_have_count(0)
        page.get_by_label("Project", exact=True).click()
        page.get_by_role("option", name=re.compile(project["name"])).click()
        expect(page.get_by_label("URL", exact=True)).to_have_count(0)  # the project's
        page.locator("#rs-roles").fill("a.b.c")
        expect(page.get_by_text("Not a role or namespace with a directory: a.b.c")).to_be_visible()
        page.locator("#rs-roles").fill(f"ui{tag}.firewall\nui{tag} ansible/roles")
        expect(page.locator("#rs-tag")).to_be_visible()
        page.locator("#rs-git-mode").click()
        page.get_by_role("option", name="A branch's commits").click()
        expect(page.locator("#rs-tag")).to_have_count(0)
        page.locator("#rs-branch").fill("main")
        page.get_by_role("button", name="Create remote source").click()
        expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
        source = page.url.rsplit("/", 1)[1]
        card = page.get_by_role("region", name="Git repository")
        expect(card.get_by_role("link", name=project["name"])).to_be_visible()
        expect(card).to_contain_text("The project's")
        what = page.get_by_role("region", name="What to sync")
        expect(what).to_contain_text("Commits of main")
        expect(what.get_by_role("row").filter(has_text=f"ui{tag}.firewall")).to_contain_text(
            "roles/firewall or the top"
        )
        expect(what.get_by_role("row").last).to_contain_text(f"ui{tag}Each role in ansible/roles/")
        page.get_by_role("tab", name="Schedules").click()
        page.get_by_role("button", name="New schedule").click()
        expect(page.get_by_role("heading", name="New schedule", level=1)).to_be_visible()
        expect(page.locator("#s-kind")).to_contain_text("Sync a remote source")
        expect(page.locator("#s-remote-source")).to_contain_text(name)
        page.get_by_role("button", name="Cancel").click()
        expect(page).to_have_url(re.compile(rf"/library/remote-sources/{source}\?tab=schedules"))
        page.get_by_role("tab", name="Notifications").click()
        expect(page.locator("main").get_by_text("No notifiers attached")).to_be_visible()
        page.goto(f"{ui}/library/remote-sources?q={name}")
        row = page.get_by_role("row").filter(has_text=name)
        expect(row.locator("td[data-label='Type']")).to_have_text("Git repository")
        page.get_by_role("button", name="Type").first.click()  # the filter (the column's header sorts)
        page.get_by_role("menuitem", name="Galaxy server").click()
        page.keyboard.press("Escape")
        expect(page.get_by_role("heading", name="No remote source matches")).to_be_visible()
        page.goto(f"{ui}/projects/{project['id']}?tab=used")
        expect(page.get_by_role("row").filter(has_text=name)).to_contain_text("Remote source")
        ns = api.call("POST", "/namespaces", {"name": f"ui{tag}", "team_id": api.team["id"]})
        page.goto(f"{ui}/library/namespaces/{ns['id']}")
        page.get_by_role("tab", name="Notifications").click()
        expect(page.locator("main").get_by_text("No notifiers attached")).to_be_visible()
        api.call("DELETE", f"/namespaces/{ns['id']}")
    finally:
        if source:
            api.call("DELETE", f"/remote-sources/{source}")
        api.call("DELETE", f"/projects/{project['id']}")


def test_galaxy_source_of_a_credential(page, ui, api):
    """A Galaxy server with a credential is the credential's: the form asks for a URL only without one, and the
    source's page shows the credential's."""
    tag = uuid.uuid4().hex[:6]
    cred = api.call(
        "POST",
        "/credentials",
        {"name": f"ui-hub-{tag}", "kind": "galaxy", "url": "https://hub.example.com/api/galaxy/", "password": "t"},
    )
    name = f"ui-galaxy-{tag}"
    source = None
    try:
        page.goto(f"{ui}/library/remote-sources/new")
        page.get_by_label("Name").fill(name)
        page.get_by_label("Owner").click()
        page.get_by_role("option", name="Default", exact=True).click()  # the team, not the organization
        expect(page.locator("#rs-url")).to_be_visible()
        page.locator("#rs-credential").click()
        page.get_by_role("option", name=re.compile(cred["name"])).click()
        expect(page.locator("#rs-url")).to_have_count(0)  # the credential's
        page.locator("#rs-collections").fill("community.general")
        page.get_by_role("button", name="Create remote source").click()
        expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
        source = page.url.rsplit("/", 1)[1]
        expect(page.get_by_role("region", name="Server")).to_contain_text("https://hub.example.com/api/galaxy/")
        assert api.call("GET", f"/remote-sources/{source}")["url"] == ""
    finally:
        if source:
            api.call("DELETE", f"/remote-sources/{source}")
        api.call("DELETE", f"/credentials/{cred['id']}")


def test_project_form(page, resources):
    """A git project made and edited on its own page; sync after saving is off, so nothing is fetched."""
    name = f"form-{resources['n']}"
    page.get_by_role("link", name="Projects").first.click()
    page.get_by_role("button", name="New project").click()
    expect(page.get_by_role("heading", name="New project", level=1)).to_be_visible()
    expect(page.get_by_role("button", name="Create project")).to_be_disabled()
    page.get_by_label("Name").fill(name)
    page.get_by_label("Owner").click()  # Glodrik's own menu, not the browser's
    page.get_by_role("option").filter(has_text=resources["team"]).first.click()
    expect(page.get_by_label("Owner")).to_contain_text(resources["team"])
    page.get_by_label("Repository URL").fill("https://git.example.com/infra/form.git")
    page.get_by_label("Branch / tag / commit").fill("main")
    expect(page.get_by_label("Cache timeout")).to_have_count(0)  # only with update on launch
    page.get_by_label("Update on launch").check()
    page.get_by_label("Cache timeout").fill("120")
    page.get_by_role("button", name="Advanced Git options").click()  # folded, as rarely needed
    page.get_by_role("checkbox", name="Git LFS").check()
    page.get_by_role("button", name="Connection settings").click()
    page.get_by_role("checkbox", name="Ignore certificate validation").check()
    expect(page.get_by_label("Proxy", exact=True)).to_contain_text("The worker's settings")  # the default
    page.get_by_label("Proxy", exact=True).click()
    page.get_by_role("option", name="None: git connects directly").click()
    page.get_by_label("Sync after creating").uncheck()
    page.get_by_role("button", name="Create project").click()
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
    expect(page.get_by_role("region", name="Sync behavior")).to_contain_text("120 seconds")
    expect(page.get_by_role("region", name="Source control")).to_contain_text(
        "git doesn't check the server's certificate"
    )
    expect(page.get_by_role("region", name="Source control")).to_contain_text("None: git connects directly")
    page.get_by_role("button", name="Edit project").click()
    expect(
        page.get_by_role("checkbox", name="Git LFS")
    ).to_be_checked()  # its section opens when an option in it is set
    page.get_by_label("Description").fill("Made by the UI test")
    expect(page.get_by_label("Sync after saving")).not_to_be_checked()
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Made by the UI test")).to_be_visible()
    page.get_by_role("button", name="Edit project").click()
    page.get_by_role("button", name="Cancel").click()
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()
    # Unused, it can be deleted, after asking.
    page.get_by_role("button", name="More actions").click()
    page.get_by_role("menuitem", name="Delete project").click()
    confirm = page.get_by_role("dialog")
    expect(confirm).to_contain_text("Its syncs and job runs are kept")
    confirm.get_by_role("button", name="Delete project").click()
    expect(page.get_by_role("heading", name="Projects", level=1)).to_be_visible()
    page.get_by_role("textbox", name="Find a project").fill(name)
    expect(page.get_by_text("No project matches")).to_be_visible()


def test_inventory_jobs_and_statistics(page, ui, api, resources):
    """An inventory's Details chart the jobs using it, its Jobs tab lists what ran on it (no Inventory column), its
    Statistics tab the template's figures with its templates and the hosts that failed most."""
    inv = resources["inventory_id"]
    t = api.call(
        "POST",
        "/templates",
        {
            "name": f"On inv {resources['n']}",
            "team_id": resources["team_id"],
            "project_id": resources["project_id"],
            "inventory_id": inv,
            "playbook": "hello.yml",
            "limit": "all",
            "execution_environment_id": api.ee(EE),
        },
    )
    job = api.wait_finished(api.call("POST", f"/templates/{t['id']}/launch", {})["id"])
    # Groups: the largest by hosts and where they come from, above the list.
    group = api.call("POST", f"/inventories/{inv}/groups", {"name": f"web{resources['n']}", "hosts": ["unused"]})
    page.goto(f"{ui}/inventories/{inv}?tab=groups")
    expect(page.get_by_role("region", name="Largest groups")).to_contain_text("of 1 group")
    expect(page.get_by_role("region", name="Origin")).to_contain_text("Direct")
    api.call("DELETE", f"/inventories/{inv}/groups/{group['id']}")
    # Details: the jobs using it of the last 30 days, as on a project's page; no sync charts without sources.
    page.goto(f"{ui}/inventories/{inv}")
    jobs = page.get_by_role("region", name="Jobs using this inventory")
    expect(jobs).to_be_visible()
    expect(page.get_by_role("region", name="Sync outcomes")).to_have_count(0)
    # Beside its contents, the templates using it.
    used = page.get_by_role("region", name="Used by")
    expect(used.get_by_role("link", name=f"On inv {resources['n']}")).to_be_visible()
    expect(used).to_contain_text("hello.yml")
    jobs.get_by_role("link", name="Open the jobs using this inventory list").click()
    expect(page).to_have_url(re.compile(r"tab=jobs.*template=playbook"))
    runs = page.get_by_role("grid", name="Jobs")
    expect(runs.get_by_role("row").filter(has_text=f"#{job['number']}")).to_contain_text("hello.yml")
    expect(runs.get_by_role("columnheader", name="Inventory")).to_have_count(0)
    expect(page.get_by_role("button", name="Live updates")).to_be_visible()
    page.get_by_role("tab", name="Statistics").click()
    expect(page).to_have_url(re.compile(r"tab=stats"))
    for title in (
        "Job runs",
        "Job activity",
        "Execution duration",
        "Template usage",
        "Hosts failing most",
        "Activity heatmap",
    ):
        expect(page.get_by_role("region", name=title)).to_be_visible()
    expect(page.get_by_label("Incl. sync jobs")).to_have_count(0)  # no sources
    expect(page.get_by_role("button", name="Branch")).to_have_count(0)
    usage = page.get_by_role("region", name="Template usage")
    expect(usage.locator("canvas")).to_have_count(1)
    page.get_by_role("button", name="Template").click()
    page.get_by_role("menuitem", name=f"On inv {resources['n']}").click()
    page.keyboard.press("Escape")
    expect(page.get_by_role("region", name="Job runs")).to_contain_text("1")


def test_inventories(page, api, resources):
    """The list with its coverage chart and the shared footer; an inventory made, edited and deleted from its row."""
    name = f"inv-{resources['n']}"
    page.get_by_role("link", name="Inventories").first.click()
    expect(page.get_by_role("heading", name="Inventories", level=1)).to_be_visible()
    live = page.get_by_role("button", name="Live updates")
    expect(live).to_have_attribute("aria-pressed", "true")
    live.click()
    expect(page.get_by_role("button", name="Paused")).to_have_attribute("aria-pressed", "false")
    coverage = page.get_by_role("region", name="Inventory coverage")
    expect(coverage).to_contain_text(re.compile(r"\d+ host entr(y|ies) across \d+ inventor"))
    expect(coverage.locator("canvas")).to_have_count(1)
    page.get_by_role("textbox", name="Find an inventory").fill(resources["inventory"])
    expect(coverage).to_contain_text("1 host entry across 1 inventory")
    inventory_row = row(page, resources["inventory"])
    expect(inventory_row).to_contain_text(resources["team"])
    expect(inventory_row.locator(".glodrik-row-chevron")).to_have_count(0)
    inventory_row.get_by_role("gridcell", name="Direct", exact=True).click()
    expect(inventory_row.get_by_role("link", name=resources["inventory"], exact=True)).to_be_visible()
    expect(inventory_row.get_by_role("link", name=re.compile("^1 hosts of"))).to_be_visible()
    expect(page.locator(".glodrik-table-footer .pf-v6-c-pagination")).to_contain_text(re.compile(r"1\s*-\s*1\s*of\s*1"))
    # A host's page has its recent changes too.
    inventory_row.get_by_role("link", name=re.compile("^1 hosts of")).click()
    expect(page).to_have_url(re.compile(r"tab=hosts"))
    hosts = page.get_by_role("grid", name="Hosts")
    host = hosts.get_by_role("link", name="unused", exact=True)
    expect(host).to_be_visible()
    expect(hosts.locator(".glodrik-row-chevron")).to_have_count(0)
    # Above the hosts: their last results and where they come from, each legend filtering the list.
    expect(hosts.get_by_role("row").filter(has_text="unused")).to_contain_text("not run yet")
    expect(page.get_by_role("region", name="Last result")).to_contain_text("1 host")
    origin = page.get_by_role("region", name="Origin")
    origin.get_by_role("button", name=re.compile("^From sources")).click()
    expect(page.get_by_text("No host matches")).to_be_visible()
    page.get_by_role("button", name="Clear the filters").click()
    expect(host).to_be_visible()
    host.click()
    expect(page).to_have_url(re.compile(r"/hosts/[0-9a-f-]+$"))
    # Neither it nor its groups set a credential or gateway.
    expect(
        page.get_by_role("region", name="Connection").locator(".glodrik-badge-neutral", has_text="None")
    ).to_have_count(2)
    # Its groups on a tab of their own: Join group in a small dialog, Leave group in the row's menu.
    group = api.call("POST", f"/inventories/{resources['inventory_id']}/groups", {"name": f"db{resources['n']}"})
    page.reload()
    page.get_by_role("tab", name="Groups").click()
    expect(page.get_by_text("In no group")).to_be_visible()
    page.get_by_role("button", name="Join group").click()
    dialog = page.get_by_role("dialog", name="Join group")
    dialog.locator("#add-member-choice").click()
    page.get_by_role("option", name=group["name"]).click()
    dialog.get_by_role("button", name="Join group").click()
    expect(dialog).to_be_hidden()
    expect(row(page, group["name"])).to_contain_text("directly")
    row_action(page, group["name"], "Leave group")
    page.get_by_role("dialog", name="Leave group?").get_by_role("button", name="Leave group").click()
    expect(page.get_by_text("In no group")).to_be_visible()
    # A group's page: Add host and Add child group in small dialogs, Remove from group in the row's menu.
    child = api.call("POST", f"/inventories/{resources['inventory_id']}/groups", {"name": f"dbchild{resources['n']}"})
    page.goto(page.url.split("/hosts/")[0] + f"/groups/{group['id']}?tab=hosts")
    expect(page.get_by_text("No hosts")).to_be_visible()
    page.get_by_role("button", name="Add host").click()
    dialog = page.get_by_role("dialog", name="Add host")
    dialog.locator("#add-member-choice").click()
    page.get_by_role("option", name="unused", exact=True).click()
    dialog.get_by_role("button", name="Add host").click()
    expect(row(page, "unused")).to_contain_text("directly")
    row_action(page, "unused", "Remove from group")
    page.get_by_role("dialog", name="Remove from group?").get_by_role("button", name="Remove from group").click()
    expect(page.get_by_text("No hosts")).to_be_visible()
    page.get_by_role("tab", name="Groups").click()
    page.get_by_role("button", name="Add child group").click()
    dialog = page.get_by_role("dialog", name="Add child group")
    dialog.locator("#add-member-choice").click()
    page.get_by_role("option", name=child["name"]).click()
    dialog.get_by_role("button", name="Add child group").click()
    expect(page.get_by_role("region", name="Child groups").get_by_role("link", name=child["name"])).to_be_visible()
    page.go_back()
    api.call("DELETE", f"/inventories/{resources['inventory_id']}/groups/{child['id']}")
    api.call("DELETE", f"/inventories/{resources['inventory_id']}/groups/{group['id']}")
    page.get_by_role("tab", name="Details").click()
    expect(page.get_by_role("region", name="Recent changes").get_by_role("columnheader", name="Change")).to_be_visible()
    page.get_by_role("link", name="Inventories").first.click()

    page.get_by_role("button", name="New inventory").first.click()
    expect(page.get_by_role("heading", name="New inventory", level=1)).to_be_visible()
    expect(page.get_by_role("button", name="Create inventory")).to_be_disabled()
    page.get_by_label("Name").fill(name)
    page.locator("#i-owner").click()  # our menu (MenuSelect), not the browser's select
    page.get_by_role("option", name=re.compile(re.escape(resources["team"]))).first.click()
    page.get_by_role("button", name="Create inventory").click()
    expect(page.get_by_role("heading", name=name, level=1)).to_be_visible()

    # A gateway, chosen below, for hosts that get none from themselves or their groups.
    gw = api.call(
        "POST",
        "/gateways",
        {"name": f"inv-gw-{resources['n']}", "address": "192.0.2.79", "organization_id": api.team["organization_id"]},
    )
    page.get_by_role("link", name="Inventories").first.click()
    page.get_by_role("textbox", name="Find an inventory").fill(name)
    row_action(page, name, "Edit")  # the pencil opens the edit page at once
    expect(page).to_have_url(re.compile(r"/inventories/[0-9a-f-]+/edit$"))
    page.get_by_label("Description").fill("Made by the UI test")
    page.locator("#i-gateway").click()
    page.get_by_role("option", name=re.compile(rf"^inv-gw-{resources['n']}: 192\.0\.2\.79 ")).click()
    # Its direct variables for group_vars/all are part of the form; encrypted values as Ansible writes them.
    vault = "!vault |\n  $ANSIBLE_VAULT;1.1;AES256\n  6162636465\n"
    # Glodrik's connection variables are flagged while typed; ansible_connection only takes what Glodrik connects with.
    page.get_by_role("textbox", name="Variables").fill("ansible_connection: docker")
    expect(page.get_by_text(re.compile("ansible_connection can only be .*local.* here"))).to_be_visible()
    expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
    page.get_by_role("textbox", name="Variables").fill(f"ansible_connection: local\nregion: lab\ndb_password: {vault}")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Made by the UI test")).to_be_visible()
    # Details first: what it holds, each count opening its tab, and its recent changes as on every details page.
    expect(page.get_by_role("tab", name="Details")).to_have_attribute("aria-selected", "true")
    changes = page.get_by_role("region", name="Recent changes")
    expect(changes.get_by_role("columnheader", name="IP address")).to_be_visible()
    expect(changes).to_contain_text(re.compile("Changed .*description"))
    expect(page.get_by_role("region", name="Contents").get_by_role("link", name=gw["name"])).to_be_visible()
    page.get_by_role("region", name="Contents").get_by_role("link", name="0 hosts").click()
    expect(page).to_have_url(re.compile(r"tab=hosts"))
    page.get_by_role("tab", name="Variables").click()
    # group_vars/all as jobs get it, beside its layers: the direct variables, then the sources'.
    expect(page.get_by_role("region", name="Direct")).to_contain_text("region: lab")
    expect(page.get_by_role("region", name="group_vars/all")).to_contain_text("db_password: !vault |")

    page.get_by_role("link", name="Inventories").first.click()
    page.get_by_role("textbox", name="Find an inventory").fill(name)
    expect(row(page, name)).to_contain_text("Made by the UI test")
    row_action(page, name, "Delete")
    expect(page.get_by_role("dialog", name="Delete inventory?").get_by_role("list", name="Inventory")).to_contain_text(
        name
    )
    page.get_by_role("dialog").get_by_role("button", name="Delete inventory").click()
    expect(page.get_by_text("No inventory matches")).to_be_visible()
    api.call("DELETE", f"/gateways/{gw['id']}")


def test_settings(page, api):
    """The sidebar's Settings: installation-wide settings, the environment's locked with their variable; a change
    applies at once (dates read the new way) and empties back to the default."""
    page.get_by_role("button", name="Settings").click()
    expect(page.get_by_role("heading", name="Settings", level=1)).to_be_visible()
    general = page.get_by_role("region", name="General")
    expect(page.locator("#s-public_url")).to_be_disabled()
    expect(general).to_contain_text("Set by GLODRIK_URL in the environment")
    expect(page.get_by_role("button", name="Save changes")).to_be_disabled()
    choose(page, "s-date_format", "28.11.2026 15:00")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Settings saved; they apply now.")).to_be_visible()
    assert api.call("GET", "/me")["date_format"] == "eu"
    assert any(
        e["action"] == "settings.updated" for e in api.call("GET", "/audit?action=settings.updated&limit=1")["items"]
    )
    choose(page, "s-date_format", "2026-11-28 15:00")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Settings saved; they apply now.")).to_be_visible()
    assert api.call("GET", "/me")["date_format"] == "iso"
    page.get_by_role("link", name="Overview").click()


def test_about(page, api):
    """The help menu's About: Glodrik's version and links; for admins every component's version."""
    page.get_by_role("button", name="Help").click()
    page.get_by_role("menuitem", name="About Glodrik").click()
    expect(page).to_have_url(re.compile(r"/about$"))
    expect(page.get_by_role("heading", name="Glodrik", level=1)).to_be_visible()
    expect(page.get_by_label("Current section")).to_contain_text("About")
    version = api.call("GET", "/about")["version"]
    expect(page.get_by_role("region", name="Version")).to_contain_text(version)
    expect(page.get_by_role("region", name="Links").get_by_role("link", name="Open an issue")).to_have_attribute(
        "href", re.compile(r"/issues$")
    )
    license_card = page.get_by_role("region", name="License")
    expect(license_card.get_by_role("link", name="AGPL-3.0-or-later")).to_have_attribute(
        "href", re.compile(r"/LICENSE$")
    )
    expect(license_card).to_contain_text("GPL-3.0-or-later")
    # The build's open source packages with their licenses, the texts beside them.
    oss = page.get_by_role("region", name="Open source components")
    expect(oss.get_by_role("row").filter(has_text="echarts")).to_contain_text("Apache-2.0")
    expect(oss.get_by_role("link", name="License texts")).to_have_attribute("href", "/third-party-licenses.txt")
    components = page.get_by_role("grid", name="Components", exact=True)
    expect(components).to_contain_text("PostgreSQL")
    expect(components).to_contain_text("Worker")
    page.get_by_role("link", name="Overview").click()


def test_audit_log(page, resources, api):
    """Changes show in the audit log; an event opens beside the list with what changed; filters live in the
    URL; the chain checks out; the filtered entries export. A project's history opens events the same way."""
    name = resources["project"]
    api.call("PATCH", f"/projects/{resources['project_id']}", {"description": "for the audit log"})
    page.get_by_role("link", name="Audit log").click()
    expect(page.get_by_role("heading", name="Audit log", level=1)).to_be_visible()
    expect(page.get_by_role("region", name="Audit activity")).to_contain_text(re.compile(r"[\d,]+ events, by day"))
    expect(page.get_by_role("region", name="Audit activity").locator("canvas")).to_have_count(1)
    page.get_by_role("textbox", name="Find in the audit log").fill(name)
    expect(page).to_have_url(re.compile(r"q=ui-"))
    log = page.get_by_role("grid", name="Audit log")
    footer = page.locator(".glodrik-table-footer")  # the same footer as every list
    expect(footer).not_to_contain_text("Times shown in")
    expect(footer.locator(".glodrik-pager-page")).to_have_count(0)  # no numbered pages any more
    updated = log.get_by_role("row").filter(has_text="Project updated").filter(has_text=name).first
    expect(updated).to_contain_text("Success")
    updated.click()
    expect(page).to_have_url(re.compile(r"event=\d+"))
    details = page.get_by_role("region", name="Event details")
    expect(details.get_by_role("table", name="Change")).to_contain_text("for the audit log")
    expect(details).to_contain_text(f"{name} (Project)")
    details.get_by_role("button", name="Close the details").click()
    expect(details).to_have_count(0)
    expect(log.get_by_role("row").filter(has_text="Project created").filter(has_text=name).first).to_be_visible()
    # Sorted by the API, by its headers: oldest first puts the creation above the change.
    log.get_by_role("button", name="Time").click()
    expect(page).to_have_url(re.compile(r"dir=asc"))
    ours = log.get_by_role("row").filter(has_text=name).filter(has_text=re.compile(r"Project (created|updated)"))
    expect(ours.first).to_contain_text("Project created")
    # Only sign-ins: none match the project.
    page.get_by_role("button", name="Action", exact=True).click()
    page.get_by_role("menuitem", name="Sign-ins").click()
    page.keyboard.press("Escape")
    expect(page).to_have_url(re.compile(r"kind=sessions"))
    expect(page.get_by_text("No event matches")).to_be_visible()
    page.get_by_role("button", name="Clear the filters").click()
    page.get_by_role("button", name="More actions").click()  # a rare action: in the page's menu
    page.get_by_role("menuitem", name=re.compile("^Check integrity")).click()
    expect(page.get_by_text(re.compile(r"Intact: [\d,]+ entries checked"))).to_be_visible()
    page.get_by_role("textbox", name="Find in the audit log").fill(name)
    expect(page).to_have_url(re.compile(r"q=ui-"))
    expect(updated).to_be_visible()
    page.get_by_role("button", name="More export formats").click()
    with page.expect_download() as dl:
        page.get_by_role("menuitem", name=re.compile("JSON lines")).click()
    lines = Path(dl.value.path()).read_text().splitlines()
    assert lines and all(name in line for line in lines)
    # The project's history: an event opens beside the page; from there to the log.
    page.get_by_role("link", name="Projects").first.click()
    page.get_by_role("textbox", name="Find a project").fill(name)
    page.get_by_role("link", name=name, exact=True).click()
    history = page.get_by_role("region", name="Recent changes")
    expect(history.locator(".glodrik-history-configuration").first).to_be_visible()  # the audit category's colour
    changed = history.get_by_role("row").filter(has_text="Changed description")
    changed.locator(".glodrik-row-chevron").click()
    beside = page.get_by_role("region", name="Event details")  # beside the list, as on the audit log page
    expect(beside.get_by_role("table", name="Change")).to_contain_text("for the audit log")
    beside.get_by_role("button", name="Close the details").click()
    expect(beside).to_have_count(0)
    history.get_by_role("link", name="Open the audit log list").click()
    expect(page).to_have_url(re.compile(r"/audit\?.*object="))
    expect(page.get_by_role("grid", name="Audit log").get_by_role("row").nth(1)).to_contain_text(name)
    # Everyone's own sign-ins.
    page.get_by_role("button", name="Account").click()
    page.get_by_role("menuitem", name="Recent sign-ins").click()
    expect(page.get_by_role("dialog").get_by_role("grid", name="Recent sign-ins")).to_contain_text("Signed in")
    page.keyboard.press("Escape")


def test_users(page, ui, api):
    """An admin creates a user, who can sign in and change their password but has no access yet.
    Disabling signs the user out; then the admin deletes them."""
    name = f"ui-{uuid.uuid4().hex[:6]}"
    page.get_by_role("link", name="Users").click()
    expect(page.get_by_role("heading", name="Users", level=1)).to_be_visible()  # not the page before
    expect(row(page, api.username)).to_contain_text("You")
    page.get_by_role("button", name="New user").click()
    page.get_by_label("Username").fill(name)
    page.get_by_label("Name", exact=True).fill("Ursula Tester")
    page.locator("#u-password").fill("too short")  # a form page: its Password card has the same name
    expect(page.get_by_text("At least 12 characters.")).to_be_visible()
    expect(page.get_by_role("button", name="Create user")).to_be_disabled()
    page.locator("#u-password").fill("first password!")
    page.locator("#u-password-confirm").fill("first passwort!")
    expect(page.get_by_text("Doesn't match.")).to_be_visible()  # typed twice, against typos
    expect(page.get_by_role("button", name="Create user")).to_be_disabled()
    page.locator("#u-password-confirm").fill("first password!")
    page.get_by_role("button", name="Create user").click()
    expect(page.get_by_label("Find a user")).to_have_value(name)  # back on the list, found
    expect(row(page, name)).to_contain_text("Ursula Tester")
    expect(row(page, name)).to_contain_text("Never")
    # The Last sign-in chart filters the list: never signed in, the new user is there and the admin isn't.
    expect(page.get_by_role("region", name="Sign-ins")).to_contain_text("Last 30 days:")
    never = page.get_by_role("region", name="Last sign-in").get_by_role("button", name=re.compile(r"^Never"))
    page.get_by_label("Find a user").fill("")
    never.click()
    expect(row(page, name)).to_be_visible()
    expect(row(page, api.username)).to_have_count(0)
    never.click()
    expect(row(page, api.username)).to_be_visible()

    ctx = page.context.browser.new_context()
    try:
        other = ctx.new_page()
        other.goto(ui)
        sign_in(other, name, "first password!")
        expect(other.get_by_role("heading", name="No access yet")).to_be_visible()  # no grants yet
        expect(other.get_by_role("link", name="Users")).to_have_count(0)
        expect(other.get_by_role("link", name=re.compile("Statistics"))).to_have_count(0)

        other.get_by_role("button", name="Account").click()
        other.get_by_role("menuitem", name="Change password").click()
        other.get_by_label("Current password").fill("wrong password")
        other.get_by_label("New password").fill("second password!")
        other.get_by_label("Confirm password").fill("second password!")
        other.get_by_role("button", name="Change password").click()
        expect(other.get_by_text("Current password: wrong password")).to_be_visible()
        other.get_by_label("Current password").fill("first password!")
        other.get_by_role("button", name="Change password").click()
        expect(other.get_by_text("Your password was changed.")).to_be_visible()
        other.get_by_role("button", name="Close", exact=True).last.click()

        row_action(page, name, "Disable")
        expect(row(page, name)).to_contain_text("Disabled")
        other.reload()
        expect(other.get_by_label("Username")).to_be_visible()  # signed out
        sign_in(other, name, "second password!")
        expect(other.get_by_text("Wrong username or password.")).to_be_visible()

        row_action(page, name, "Enable")
        expect(row(page, name)).not_to_contain_text("Disabled")
        sign_in(other, name, "second password!")
        expect(other.get_by_role("heading", name="No access yet")).to_be_visible()
        other.get_by_role("button", name="Account").click()
        other.get_by_role("menuitem", name="Sign out").click()
        expect(other.get_by_label("Username")).to_be_visible()

        # The admin sets a new password in the user's form.
        row_action(page, name, "Edit")
        page.locator("#u-password").fill("third password!")
        page.locator("#u-password-confirm").fill("third password!")
        page.get_by_role("button", name="Save changes").click()
        expect(row(page, name)).to_be_visible()
        sign_in(other, name, "third password!")
        expect(other.get_by_role("heading", name="No access yet")).to_be_visible()
    finally:
        ctx.close()

    row_action(page, name, "Delete")
    page.get_by_role("dialog", name="Delete user?").get_by_role("button", name="Delete user").click()
    expect(row(page, name)).to_have_count(0)


def test_operator_sees_and_launches(page, ui, api, resources):
    """A group with Operator on the team: its members see the team's templates and launch them, but
    aren't offered to create, change or move anything."""
    org = api.team["organization_id"]
    team = next(t for t in api.call("GET", f"/teams?organization={org}") if t["name"] == resources["team"])
    name = f"op-{uuid.uuid4().hex[:6]}"
    user = api.call("POST", "/users", {"username": name, "password": "operator password"})
    group = api.call("POST", "/groups", {"organization_id": org, "name": f"{resources['team']} operators"})
    api.call("POST", f"/groups/{group['id']}/members", {"username": name})
    api.call(
        "POST", "/grants", {"group_id": group["id"], "role": "operator", "scope_type": "team", "scope_id": team["id"]}
    )
    ctx = page.context.browser.new_context()
    try:
        op = ctx.new_page()
        op.goto(ui)
        sign_in(op, name, "operator password")
        op.get_by_role("link", name="Templates").click()  # the start page is the overview
        expect(op.get_by_role("treeitem")).to_have_count(2)  # All templates and the one team (collapsed)
        expect(op.get_by_role("treeitem", name=re.compile(re.escape(resources["team"])))).to_be_visible()
        expect(op.get_by_role("treeitem", name=re.compile("^Default"))).to_have_count(0)  # other teams don't show
        op.get_by_role("treeitem", name=resources["team"]).click()
        op.get_by_role("treeitem", name=re.compile("Deploys")).click()
        expect(row(op, f"Hello {resources['n']}")).to_be_visible()
        expect(op.get_by_role("button", name="New template")).to_have_count(0)
        expect(op.get_by_role("button", name="New folder")).to_have_count(0)
        # Launching only: no Edit, and no "…" (Delete); who may do what is on the template's Permissions tab.
        expect(
            row(op, f"Hello {resources['n']}").get_by_role("button", name=re.compile(r"^(Edit|More actions for) "))
        ).to_have_count(0)
        row(op, f"Hello {resources['n']}").get_by_role("button", name="Launch").click()
        op.get_by_role("dialog").get_by_role("button", name="Next").click()  # the template's limit
        op.get_by_role("dialog").get_by_role("button", name="Launch").click()
        op.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
        expect(op.get_by_text("successful", exact=True)).to_be_visible(timeout=120000)
        expect(op.get_by_role("region", name="Run")).to_contain_text(f"Launched by{name}")  # the Run card
        expect(op.get_by_role("button", name="Launch again")).to_be_visible()
    finally:
        ctx.close()
        api.call("DELETE", f"/users/{user['id']}")
        api.call("DELETE", f"/groups/{group['id']}")


def test_managing_groups_and_access(page, ui, api, resources):
    """In the UI: an organization admin creates a group on its form page, adds a member on its page, and gives
    the group Editor on a team through the team's Permissions tab; the member sees the team and may create there,
    and the group's Roles tab shows it. Then all permissions on the team are removed."""
    n = uuid.uuid4().hex[:6]
    member = api.call("POST", "/users", {"username": f"member-{n}", "password": "member password!"})
    group = f"editors {n}"
    page.get_by_role("link", name="Organization").click()
    expect(page.get_by_role("region", name="What it holds")).to_be_visible()  # Details first
    page.get_by_role("tab", name="Groups").click()
    page.get_by_role("button", name="New group").click()
    expect(page.get_by_role("heading", name="New group", level=1)).to_be_visible()
    page.locator("#o-name").fill(group)
    page.get_by_role("button", name="Create group").click()
    page.wait_for_url(re.compile(r"/groups/[0-9a-f-]+$"))
    group_url = page.url
    page.get_by_role("tab", name="Members").click()
    page.get_by_role("button", name="Add member").click()
    adding = page.get_by_role("dialog", name="Add member")
    adding.get_by_label("Username").fill(member["username"])
    adding.get_by_role("button", name="Add member").click()
    expect(row(page, member["username"])).to_contain_text("Added here")
    # The organization's Members tab lists them with the group.
    page.goto(f"{ui}/organization?tab=members")
    expect(row(page, member["username"])).to_contain_text(group)

    page.goto(f"{ui}/organization?tab=teams")
    page.get_by_role("link", name=resources["team"], exact=True).click()
    page.get_by_role("tab", name="Permissions").click()
    dialog = page  # the team's Permissions tab
    page.get_by_role("button", name="Grant access").click()
    grant = page.get_by_role("dialog", name="Grant access")
    grant.get_by_label("Find a group", exact=True).fill(group)
    page.get_by_role("option", name=re.compile(re.escape(group))).click()
    grant.get_by_role("button", name=f"Role of {group}").click()
    page.get_by_role("option", name=re.compile(r"^Editor")).click()
    grant.get_by_role("button", name="Grant access").click()
    expect(row(dialog, group)).to_contain_text("Direct")
    team_url = page.url
    page.goto(f"{group_url}?tab=roles")
    expect(row(page, resources["team"])).to_contain_text("Editor")
    page.goto(team_url)
    # A group with a role here is shown with it, and its role is changed in the list instead.
    page.get_by_role("button", name="Grant access").click()
    grant.get_by_label("Find a group", exact=True).fill(group)
    taken = page.get_by_role("option", name=re.compile(re.escape(group)))
    expect(taken).to_contain_text("Has Editor here")
    expect(taken.get_by_role("button")).to_be_disabled()
    grant.get_by_role("button", name="Cancel").click()
    expect(grant).to_have_count(0)

    folder = f"Group access {n}"
    api.call("POST", "/folders", {"name": folder, "team_id": resources["team_id"]})
    ctx = page.context.browser.new_context()
    try:
        other = ctx.new_page()
        other.goto(ui)
        sign_in(other, member["username"], "member password!")
        other.get_by_role("link", name="Templates").click()  # the start page is the overview
        other.get_by_role("treeitem", name=resources["team"]).click()
        expect(other.get_by_role("button", name="New folder")).to_be_visible()  # Editor: may create
        expect(other.get_by_role("link", name="Organization")).to_be_visible()
        # The folder inherits the team's roles, shown as such.
        other.get_by_role("treeitem", name=re.compile(re.escape(folder))).click()
        other.get_by_role("button", name=f"More actions for {folder}", exact=True).click()
        other.get_by_role("menuitem", name="Access").click()
        expect(row(other.get_by_role("dialog"), group)).to_contain_text(f"Team · {resources['team']}")
        expect(other.get_by_role("dialog").get_by_role("button", name="Grant access")).to_have_count(0)
        other.get_by_role("dialog").get_by_role("button", name="Close").click()

        row(dialog, group).get_by_role("button", name=f"More actions for {group}").click()
        page.get_by_role("menuitem", name="Remove", exact=True).click()
        page.get_by_role("dialog", name="Remove permissions?").get_by_role("button", name="Remove", exact=True).click()
        expect(row(dialog, group).get_by_text("No permissions", exact=True)).to_be_visible()
        other.reload()
        expect(other.get_by_role("heading", name="No access yet")).to_be_visible()

        # Taken out of the organization: out of its groups.
        page.goto(f"{ui}/organization?tab=members")
        row(page, member["username"]).get_by_role("button", name=f"More actions for {member['username']}").click()
        page.get_by_role("menuitem", name="Remove from organization").click()
        removing = page.get_by_role("dialog", name="Remove member?")
        expect(removing).to_contain_text(f"They leave the group {group}.")
        removing.get_by_role("button", name="Remove member").click()
        expect(row(page, member["username"])).to_have_count(0)
    finally:
        ctx.close()
        api.call("DELETE", f"/users/{member['id']}")


def test_no_browser_errors(page):
    assert page.problems == []
