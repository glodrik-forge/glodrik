# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""The UI in a browser: folders, templates, launching and live output.

Runs the frontend's container image (nginx with the built UI), as deployed,
against the system tests' API. Needs Playwright with Chromium
(pip install playwright; playwright install chromium); skipped without it.
No lab needed: the template runs a localhost playbook.
"""

from __future__ import annotations

import re
import subprocess
import time
import urllib.error
import urllib.request
import uuid
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import urlparse

import pytest

from conftest import EE, HERE, REPOS, dev_env

sync_api = pytest.importorskip("playwright.sync_api")
FRONTEND = REPOS / "frontend"
IMAGE = "localhost/glodrik-frontend:latest"


@pytest.fixture(scope="module")
def ui_port(stack):
    return stack["ui_port"]  # the API's GLODRIK_URL


@pytest.fixture(scope="module")
def ui(api, ui_port, tmp_path_factory):
    """The frontend container on the host network, forwarding /api to the test API; its reporter every 2 s, through
    nginx's internal server on a free port."""
    subprocess.run(["podman", "build", "-q", "-t", IMAGE, str(FRONTEND)], check=True, capture_output=True)
    port = ui_port
    internal = free_port()
    conf = tmp_path_factory.mktemp("nginx")
    (conf / "nginx.conf").write_text(
        (FRONTEND / "nginx" / "nginx.conf")
        .read_text()
        .replace("listen 8080;", f"listen 127.0.0.1:{port};")
        .replace("listen 127.0.0.1:8081;", f"listen 127.0.0.1:{internal};")
    )
    (conf / "api-upstream.conf").write_text(f"upstream glodrik_api {{ server 127.0.0.1:{urlparse(api.url).port}; }}\n")
    name = f"glodrik-ui-test-{uuid.uuid4().hex[:6]}"
    subprocess.run(
        [
            "podman",
            "run",
            "-d",
            "--rm",
            "--name",
            name,
            "--hostname",
            name,
            "--network",
            "host",
            "-e",
            f"GLODRIK_FRONTEND_STATUS_URL=http://127.0.0.1:{internal}",
            "-e",
            "GLODRIK_METRICS_INTERVAL=2",
            "-v",
            f"{conf / 'nginx.conf'}:/etc/nginx/nginx.conf:ro,Z",
            "-v",
            f"{conf / 'api-upstream.conf'}:/etc/nginx/glodrik/api-upstream.conf:ro,Z",
            IMAGE,
        ],
        check=True,
        capture_output=True,
    )
    url = f"http://127.0.0.1:{port}"
    try:
        for _ in range(50):
            try:
                urllib.request.urlopen(f"{url}/api/health", timeout=2)
                break
            except OSError:
                time.sleep(0.2)
        yield url
    finally:
        subprocess.run(["podman", "rm", "-f", "-t", "2", name], capture_output=True)


def free_port() -> int:
    import socket

    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


@pytest.fixture(scope="module")
def resources(api):
    """A team of its own, with an inventory and a project."""
    n = uuid.uuid4().hex[:6]
    team = api.call("POST", "/teams", {"organization_id": api.team["organization_id"], "name": f"UI {n}"})
    owner = {"team_id": team["id"]}
    inv = api.call("POST", "/inventories", {"name": f"ui-{n}", **owner})
    api.call("POST", f"/inventories/{inv['id']}/hosts", {"name": "unused", "address": "192.0.2.1"})
    proj = api.call("POST", "/projects", {"name": f"ui-{n}", "path": str(HERE / "project"), **owner})
    return {
        "n": n,
        "team": team["name"],
        "inventory": inv["name"],
        "project": proj["name"],
        "team_id": team["id"],
        "inventory_id": inv["id"],
        "project_id": proj["id"],
    }


@pytest.fixture(scope="module")
def page(ui, api):
    with sync_api.sync_playwright() as p:
        browser = p.chromium.launch()
        pg = browser.new_context(viewport={"width": 1400, "height": 900}).new_page()  # tabs: context.new_page()
        pg.set_default_timeout(15000)
        # Console errors (CSP violations among them) and uncaught exceptions. Failed
        # requests are left out: the tests cause a 401 and a 409 on purpose.
        pg.problems = []
        pg.on(
            "console",
            lambda m: (
                pg.problems.append(m.text)
                if m.type == "error" and not m.text.startswith("Failed to load resource")
                else None
            ),
        )
        pg.on("pageerror", lambda e: pg.problems.append(str(e)))
        pg.goto(ui)
        yield pg
        browser.close()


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
    """An execution environment's option in a menu: its name, then its version and owner."""
    return re.compile(rf"^{re.escape(api.call('GET', f'/execution-environments/{ee_id}')['name'])} ")


def sign_in(pg, username, password):
    pg.get_by_label("Username").fill(username)
    pg.get_by_label("Password").fill(password)
    pg.get_by_role("button", name="Sign in", exact=True).click()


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


def show_teams(page):
    """Switches "Show teams" at the folder pane's bottom."""
    page.get_by_text("Show teams").click()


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
    expect(page.get_by_text("No templates here")).to_be_visible()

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

    # A template is made on a page of its own, preset to the open folder, and opens on its page.
    ee = api.ee()  # the organization's execution environment with the EE's image, there before the form loads
    page.get_by_role("button", name="New template").click()
    page.wait_for_url(re.compile(r"/templates/new\?"))
    page.get_by_label("Name").fill(f"Hello {n}")
    expect(page.locator("#t-folder")).to_contain_text(f"{top} / {sub}")
    choose(page, "t-project", f"{resources['project']} ({team})")
    page.locator("#t-playbook").fill("hello.yml")
    choose(page, "t-inventory", f"{resources['inventory']} ({team})")
    choose(page, "t-ee", ee_option(api, ee))
    page.get_by_role("textbox", name="Extra variables").fill("greeting: [servus")
    expect(page.get_by_role("button", name="Create template")).to_be_disabled()
    page.get_by_role("textbox", name="Extra variables").fill("greeting: servus")
    page.get_by_role("button", name="Create template").click()
    page.wait_for_url(re.compile(r"/templates/[0-9a-f-]+$"))
    expect(page.get_by_role("heading", name=f"Hello {n}")).to_be_visible()
    expect(page.get_by_text("Not launched yet")).to_be_visible()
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
    page.wait_for_url(re.compile(r"/jobs/[0-9a-f-]+$"))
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
    page.get_by_role("link", name="Projects", exact=True).click()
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
    # Grant a user Use on the grant access page, change it to Editor, then remove it.
    page.get_by_role("button", name="Grant access").click()
    expect(page.get_by_role("region", name="Users", exact=True)).to_be_visible()  # a card per kind, as a form
    expect(page.get_by_role("button", name="Grant access")).to_be_disabled()
    page.get_by_label("Find a user", exact=True).fill(api.username)
    page.get_by_role("option", name=re.compile(api.username)).click()
    page.get_by_role("button", name=f"Role of {api.username}").click()
    page.get_by_role("option", name=re.compile(r"^Use")).click()  # each role with what it allows
    expect(page.get_by_text("1 new assignment")).to_be_visible()
    page.get_by_role("button", name="Grant access").click()
    group = api.username
    access = page.get_by_role("grid", name=f"Access to {name}")
    direct = access.get_by_role("row").filter(has_text=group).filter(has_text="Direct")
    expect(direct).to_contain_text("Use")
    expect(page.get_by_role("button", name="Direct: 1")).to_be_visible()
    direct.get_by_role("button", name=f"Edit {group}").click()
    page.get_by_role("dialog").get_by_label("Editor", exact=True).check()
    page.get_by_role("dialog").get_by_role("button", name="Save").click()
    expect(direct).to_contain_text("Editor")
    direct.get_by_role("button", name=f"More actions for {group}").click()
    page.get_by_role("menuitem", name="Remove access").click()
    confirm = page.get_by_role("dialog")
    expect(confirm.get_by_role("list", name="Assignment")).to_contain_text(group)  # the one it's about, with its role
    expect(confirm).to_contain_text("Editor")
    confirm.get_by_role("button", name="Remove access").click()
    expect(direct).to_have_count(0)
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
    collection then. The Roles list tells standalone roles from those in collections; a standalone role is
    deprecated and deleted from its row, and its page has no Contents. The charts' legends above the Roles and
    Namespaces lists set their filters."""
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
        page.get_by_role("option").filter(has_text="Default").first.click()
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

    page.get_by_role("link", name="Inventories").first.click()
    page.get_by_role("textbox", name="Find an inventory").fill(name)
    row_action(page, name, "Edit")  # the pencil opens the edit page at once
    expect(page).to_have_url(re.compile(r"/inventories/[0-9a-f-]+/edit$"))
    page.get_by_label("Description").fill("Made by the UI test")
    # Its direct variables for group_vars/all are part of the form; encrypted values as Ansible writes them.
    vault = "!vault |\n  $ANSIBLE_VAULT;1.1;AES256\n  6162636465\n"
    page.get_by_role("textbox", name="Variables").fill(f"region: lab\ndb_password: {vault}")
    page.get_by_role("button", name="Save changes").click()
    expect(page.get_by_text("Made by the UI test")).to_be_visible()
    # Details first: what it holds, each count opening its tab, and its recent changes as on every details page.
    expect(page.get_by_role("tab", name="Details")).to_have_attribute("aria-selected", "true")
    changes = page.get_by_role("region", name="Recent changes")
    expect(changes.get_by_role("columnheader", name="IP address")).to_be_visible()
    expect(changes).to_contain_text("Changed vars, description")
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
    and the group's Roles tab shows it. Then the role is removed."""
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
        other.get_by_role("treeitem", name=re.compile("Deploys")).click()
        other.get_by_role("button", name=re.compile("^More actions for Deploys")).click()
        other.get_by_role("menuitem", name="Access").click()
        expect(row(other.get_by_role("dialog"), group)).to_contain_text(f"Team · {resources['team']}")
        expect(other.get_by_role("dialog").get_by_role("button", name="Grant access")).to_have_count(0)
        other.get_by_role("dialog").get_by_role("button", name="Close").click()

        row(dialog, group).get_by_role("button", name=f"More actions for {group}").click()
        page.get_by_role("menuitem", name="Remove access").click()
        page.get_by_role("dialog", name="Remove access?").get_by_role("button", name="Remove access").click()
        expect(row(dialog, group)).to_have_count(0)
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


def test_foreman_source_and_cloned_credential(page, ui, api):
    """A Foreman / Red Hat Satellite source's form: its credential and plugin options, no project. A clone keeps the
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
    page.get_by_role("menuitem", name="Clone credential").click()
    expect(page.locator("#c-name")).to_have_value(f"sat {n} copy")
    page.locator("#c-url").fill("https://other.example.com")
    page.get_by_role("button", name="Create credential").click()
    expect(page.get_by_text("the server changed: enter the credential's secrets again")).to_be_visible()
    page.locator("#c-url").fill("https://sat.example.com/other")
    page.get_by_role("button", name="Create credential").click()
    expect(page.get_by_role("heading", name=f"sat {n} copy", level=1)).to_be_visible()
    clone = next(c for c in api.call("GET", "/credentials") if c["name"] == f"sat {n} copy")
    assert clone["has_password"] and clone["url"] == "https://sat.example.com/other"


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
    page.goto(f"{ui}/projects")
    page.get_by_role("button", name="Team", exact=True).click()
    page.get_by_role("menuitem", name=team, exact=True).click()
    rows = page.get_by_role("grid").get_by_role("row")
    expect(rows.filter(has_text=resources["project"])).to_have_count(1)
    expect(rows).to_have_count(2)  # the header and the team's one project
    page.goto(f"{ui}/inventories/new")
    expect(page.locator("#i-owner")).to_have_text(team)
    page.get_by_role("button", name="Team", exact=True).click()
    page.get_by_role("menuitem", name="All teams").click()
    page.goto(f"{ui}/projects")
    expect(rows.nth(2)).to_be_visible()  # the other teams' projects again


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
    choose(page, "t-credential", f"tpl-cred-{n} ({team})")
    choose(page, "t-vault", f"tpl-vault-{n}: prod ({team})")  # vault credentials: a list, each vault ID once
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


def test_survey_editor_keeps_the_template_draft(page, ui, api, resources):
    """Apply a survey while creating a template, then discard a survey removal with a template edit."""
    team = resources["team"]
    create = f"{ui}/templates/new?team={resources['team_id']}"
    name = f"Draft survey {resources['n']}"
    ee = api.ee(EE)
    page.goto(create)
    page.locator("#t-name").fill(name)
    choose(page, "t-project", f"{resources['project']} ({team})")
    page.locator("#t-playbook").fill("hello.yml")
    choose(page, "t-inventory", f"{resources['inventory']} ({team})")
    choose(page, "t-ee", ee_option(api, ee))
    page.get_by_role("link", name="Edit survey").click()
    expect(page).to_have_url(f"{ui}/templates/new/survey?team={resources['team_id']}")
    page.get_by_role("button", name="YAML", exact=True).click()
    field = page.get_by_role("textbox", name="Survey YAML")
    expect(field).to_be_empty()
    source = f"# Keep this comment\n{SURVEY_YAML}"
    field.fill(source)
    page.get_by_role("button", name="Apply survey").click()
    expect(page).to_have_url(create)
    expect(page.locator("#t-name")).to_have_value(name)
    expect(page.locator("#t-playbook")).to_have_value("hello.yml")
    expect(page.get_by_role("region", name="Survey")).to_contain_text("2 questions at launch")
    page.get_by_role("link", name="Edit survey").click()
    page.get_by_role("button", name="YAML", exact=True).click()
    expect(field).to_have_value(source)
    field.fill("")
    page.get_by_role("button", name="Cancel", exact=True).click()
    expect(page).to_have_url(create)
    page.get_by_role("button", name="Create template").click()
    page.wait_for_url(re.compile(r"/templates/[0-9a-f-]+$"))
    path = page.url
    template_endpoint = f"/templates/{path.rsplit('/', 1)[-1]}"
    assert api.call("GET", template_endpoint)["survey_source"] == source

    page.goto(f"{path}/edit")
    page.get_by_label("Description", exact=True).fill("General edit draft")
    page.get_by_role("link", name="Edit survey").click()
    expect(page).to_have_url(f"{path}/edit/survey")
    page.get_by_role("button", name="YAML", exact=True).click()
    expect(field).to_have_value(source)
    field.fill("")
    page.get_by_role("button", name="Apply survey").click()
    expect(page.get_by_label("Description", exact=True)).to_have_value("General edit draft")
    expect(page.get_by_role("region", name="Survey")).to_contain_text("No questions at launch")
    page.get_by_role("button", name="Cancel", exact=True).click()
    expect(page).to_have_url(path)
    assert api.call("GET", template_endpoint)["survey_source"] == source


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
    """The organization's Default credentials tab: the organization first, then its teams (a team's credential greyed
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
            "inventory_id": resources["inventory_id"],
            "execution_environment_id": api.ee(),
        },
    )
    try:
        page.goto(f"{ui}/organization?tab=credentials")
        table = page.locator('table[aria-label="Default credentials"] tbody tr')
        expect(table.first).to_contain_text("Organization")
        expect(table.first).to_contain_text(f"org-vault-{n}")
        # A team's credential is greyed out for the organization, with why.
        table.first.get_by_label(re.compile(r"^Edit ")).first.click()
        dialog = page.get_by_role("dialog", name="Default credentials")
        dialog.locator("#default-credential").click()
        option = page.get_by_role("option", name=re.compile(f"default-{n}"))
        expect(option).to_be_disabled()
        expect(option).to_contain_text("Not shared with whole organization")
        dialog.locator("#default-credential").click()
        dialog.get_by_role("button", name="Cancel").click()
        expect(dialog).to_have_count(0)
        page.get_by_label("Find a team").fill(team)
        expect(table).to_have_count(1)
        expect(row(page, team)).to_contain_text("None: the organization's")
        expect(row(page, team)).to_contain_text(f"org-vault-{n} (the organization's)")
        row_action(page, team, "Edit")
        dialog = page.get_by_role("dialog", name="Default credentials")
        dialog.locator("#default-credential").click()
        page.get_by_role("option", name=re.compile(f"default-{n}")).click()
        choose(page, "default-vault", f"team-vault-{n}: prod ({team})")
        dialog.get_by_role("button", name="Save").click()
        expect(dialog).to_have_count(0)
        expect(row(page, team)).to_contain_text(f"default-{n}")
        expect(row(page, team)).to_contain_text(f"team-vault-{n}")
        assert api.call("GET", f"/teams/{resources['team_id']}")["default_vault_credential_ids"] == [vault["id"]]

        page.goto(f"{ui}/templates/{t['id']}")
        card = page.get_by_role("region", name="Credentials", exact=True)
        expect(card).to_contain_text(f"team-vault-{n} (the team's)")
        expect(card).to_contain_text(f"org-vault-{n} (the organization's)")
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
        choose(page, "s-vault", f"src-vault-{n}: prod ({team})")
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
    calls' 1 MB gets through (the backend answers, not nginx)."""

    def status(url: str, method: str = "GET", data: bytes | None = None) -> int:
        req = urllib.request.Request(url, method=method, data=data, headers={"Authorization": f"Bearer {api.token}"})
        try:
            with urllib.request.urlopen(req, timeout=60) as r:
                return r.status
        except urllib.error.HTTPError as e:
            return e.code

    job = f"/api/internal/jobs/{uuid.uuid4()}/spec"
    assert status(f"{api.url}{job}") in (401, 403)  # the backend itself: a worker token is needed
    for path in (job, "/api/internal/workers/heartbeat", "/api//internal/jobs/x/spec", "/api/%69nternal/jobs/x/spec"):
        assert status(f"{ui}{path}") == 404, path
    assert status(f"{ui}/api/health") == 200
    big = b"x" * (3 * 1024 * 1024)
    assert status(f"{ui}/api/test-runs/{uuid.uuid4()}/upload", "PUT", big) == 404  # no such run: the backend's answer
    assert status(f"{ui}/api/folders", "POST", big) == 413  # nginx: other calls stay at 1 MB


def test_topology(page, ui, api, resources):
    """Every component in the diagram, a box opening its tab; workers, brokers and gateways as lists; a gateway
    created, edited and deleted there."""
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
        frontend = services.filter(has_text="glodrik-ui-test-")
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
        page.get_by_role("option", name=re.compile("^Frontend glodrik-ui-test-")).click()
        expect(perf.get_by_role("region", name="Memory").locator("canvas")).to_have_count(1, timeout=30000)
        perf.get_by_label("Component").click()
        page.get_by_role("option", name="Clients").click()
        expect(perf.get_by_role("region", name="API response time")).to_be_visible()
        diagram.get_by_role("button", name=re.compile(r"brokers?: running on ")).first.click()
        expect(page.get_by_role("tab", name="Brokers", selected=True)).to_be_visible()
        page.get_by_role("tab", name="Workers").click()
        expect(page.locator('table[aria-label="Workers"] tbody tr').first).to_contain_text("online")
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
        for g in api.call("GET", "/gateways"):
            if g["name"] == f"inner-{resources['n']}":
                api.call("DELETE", f"/gateways/{g['id']}")
        api.call("DELETE", f"/gateways/{gw['id']}")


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
    if not env.get("GLODRIK_OIDC_ISSUER"):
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
    """Signing in through the dev Keycloak (docs: guides/keycloak.md): users are created, admins and directory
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
