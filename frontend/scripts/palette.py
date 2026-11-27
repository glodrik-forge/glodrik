"""Writes the docs repo's design/colors.md from Glodrik's theme.css: every --glodrik-* colour token in both themes,
its usage, and samples (inline HTML) on the theme's own surface.

    python3 scripts/palette.py src/theme.css ../../../sindri/docs/design/colors.md

A token added to theme.css needs its usage in GROUPS below, or this stops and names it."""
import re
import sys

theme_css, out = sys.argv[1], sys.argv[2]
css = open(theme_css).read()


def block(selector_start: str) -> dict[str, str]:
    i = css.index(selector_start)
    body = css[css.index("{", i) + 1: css.index("\n}", i)]
    return dict(re.findall(r"(--glodrik-[a-z0-9-]+):\s*([^;]+);", body))


light = block(":root {")
dark = {**light, **block(":root.pf-v6-theme-dark {")}
# Tokens set in a later ":root {" block (the sign-in page's, the same in both themes).
for m in re.finditer(r":root \{([^}]*)\}", css):
    for k, v in re.findall(r"(--glodrik-[a-z0-9-]+):\s*([^;]+);", m.group(1)):
        light.setdefault(k, v)
        dark.setdefault(k, v)


def resolve(tokens: dict, name: str) -> str:
    v = tokens[name].split("/*")[0].strip()
    while (m := re.fullmatch(r"var\((--glodrik-[a-z0-9-]+)\)", v)):
        v = tokens[m.group(1)].split("/*")[0].strip()
    return v


# (token, kind of sample, usage). Kinds: text (coloured text), bg (a surface with text on it), button (the accent
# with its text), badge (bg token; its -fg pair is shown with it), bar (a chart colour), border, avatar.
GROUPS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    ("Accent and links", "The one primary action per page or dialog, selection and focus; links. Silver in dark, "
     "graphite in light, so the colours below carry the meaning.", [
        ("--glodrik-accent", "button", "Primary buttons (Edit project, Create, Save), selected segmented controls, focus rings, the chosen row's outline and tint, links' base."),
        ("--glodrik-accent-hover", "button", "Primary button hover."),
        ("--glodrik-accent-clicked", "button", "Primary button pressed."),
        ("--glodrik-on-accent", "text-on-accent", "Text and icons on the accent (primary buttons, selected segments)."),
        ("--glodrik-accent-50", "bg", "PatternFly's subtle brand background (selected list items, light highlights)."),
        ("--glodrik-accent-100", "bg", "Subtle brand hover; the current navigation entry's background (light)."),
        ("--glodrik-link", "text", "Links, the current tab, name links and \"Open list\"."),
        ("--glodrik-link-hover", "text", "Links on hover."),
    ]),
    ("Surfaces and lines", "The page backdrop, panels on it (tables with their toolbar, cards, dialogs), the shell.", [
        ("--glodrik-page", "bg", "The page backdrop behind panels."),
        ("--glodrik-surface", "bg", "Panels, cards, dialogs, form fields, the Content tiles."),
        ("--glodrik-chip", "bg", "Chips: count chips, branch chips, disabled fields."),
        ("--glodrik-hover", "bg", "Subtle hover on surfaces; table header cells in diffs."),
        ("--glodrik-row-hover", "bg", "Table row hover and keyboard focus; the search dialog's active option; tile hover."),
        ("--glodrik-failed-bg", "bg", "Tint of failed rows (with a red edge)."),
        ("--glodrik-border", "border", "Panel borders, separators, table lines, tile borders."),
        ("--glodrik-control-border", "border", "Borders of controls (inputs, secondary buttons); the empty part of progress bars."),
        ("--glodrik-chrome-bg", "bg", "The header bar and the footer."),
        ("--glodrik-sidebar-bg", "bg", "The sidebar."),
        ("--glodrik-sidebar-border", "border", "The sidebar's edge."),
        ("--glodrik-nav-current-bg", "bg", "The current navigation entry."),
        ("--glodrik-nav-current-text", "text", "The current navigation entry's text."),
        ("--glodrik-chrome-avatar", "avatar", "The user avatar's circle (with --glodrik-chrome-avatar-text)."),
    ]),
    ("Text", "", [
        ("--glodrik-text", "text", "Body text, headings, values."),
        ("--glodrik-muted", "text", "Secondary text: terms in cards, sidebar labels, table headers, notes, the footer."),
    ]),
    ("States", "Results and conditions, as text and icons. Badges and charts have their own tokens below.", [
        ("--glodrik-success", "text", "Successful, synced; good figures on the Overview."),
        ("--glodrik-progress", "text", "In progress: running jobs, syncing projects and sources, notifications waiting to be sent; progress bars, spinners."),
        ("--glodrik-danger", "text", "Failed, errors, Delete in menus, form errors (also PatternFly's danger text); bad figures."),
        ("--glodrik-warning", "text", "Warnings (e.g. \"no webhook secret yet: pushes are refused\"), queued and waiting jobs."),
        ("--glodrik-neutral", "text", "Canceled, never synced, paused; the live dot when paused."),
    ]),
    ("Kinds", "One colour family per kind of object (kindIcons.ts KIND_TONES), for its icons and charts, never for states.", [
        ("--glodrik-kind-automation", "text", "Automation: projects, templates, jobs, schedules, automation content (icons in the navigation, search, project rows, Content tiles; the playbooks-by-directory chart; the chosen tile's border and tint)."),
        ("--glodrik-kind-infra", "text", "Infrastructure: inventories, hosts, credentials, execution environments (icons)."),
        ("--glodrik-kind-admin", "text", "Administration and utilities: overview, notifications, organization, users, topology, audit log (icons)."),
    ]),
    ("Status badges", "Filled badges with an icon (.glodrik-badge-*): background (-bg) with its text (-fg).", [
        ("--glodrik-badge-success-bg", "badge", "Successful, Synced, Enabled."),
        ("--glodrik-badge-progress-bg", "badge", "Running, Syncing, Pending."),
        ("--glodrik-badge-danger-bg", "badge", "Failed, Sync failed, Error."),
        ("--glodrik-badge-neutral-bg", "badge", "Canceled, Never synced, Disabled."),
        ("--glodrik-badge-teal-bg", "badge", "Local (projects that aren't synced from git), static inventories."),
    ]),
    ("Charts", "Series colours (useChartTokens), softer than the badges.", [
        ("--glodrik-chart-success", "bar", "Successful runs, synced projects and sources."),
        ("--glodrik-chart-failure", "bar", "Failed runs and syncs."),
        ("--glodrik-chart-neutral", "bar", "Canceled runs, never synced."),
        ("--glodrik-progress", "bar", "Running, syncing (shares the state token)."),
        ("--glodrik-kind-automation", "bar", "Automation content (playbooks by directory); audit log access; Ansible's skipped (shares the kind token)."),
        ("--glodrik-chart-teal", "bar", "Local projects, static inventories; \"95% finish within\"; Ansible's ignored."),
        ("--glodrik-chart-median", "bar", "\"Typical run\" (the median duration)."),
        ("--glodrik-chart-dark-danger", "bar", "Ansible's unreachable."),
        ("--glodrik-chart-grid", "border", "Chart grid lines and axis shadows."),
    ]),
    ("Sign-in page", "The branded hero beside the sign-in form, the same in both themes.", [
        ("--glodrik-forge-bg", "forge", "The hero's background."),
        ("--glodrik-forge-steel", "forge", "The hero's diagonal steel stripe."),
        ("--glodrik-forge-text", "forge-text", "The hero's text and artwork."),
        ("--glodrik-forge-muted", "forge-text", "The hero's tagline and claim."),
        ("--glodrik-forge-edge", "forge", "Edges in the hero's artwork."),
    ]),
]

listed = {t for _g, _i, rows in GROUPS for t, _k, _u in rows} | {
    t.replace("-bg", "-fg") for _g, _i, rows in GROUPS for t, k, _u in rows if k == "badge"} | {"--glodrik-chrome-avatar-text"}
missing = sorted(set(light) - listed)
if missing:
    sys.exit(f"tokens without a usage: {missing}")

S = "padding:3px 10px;border-radius:4px;display:inline-block;font:14px Inter,sans-serif"


def sample(tokens: dict, name: str, kind: str) -> str:
    c = resolve(tokens, name)
    surface, text = resolve(tokens, "--glodrik-surface"), resolve(tokens, "--glodrik-text")
    if kind == "button":
        return f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-on-accent")};font-weight:600">Edit project</span>'
    if kind == "text-on-accent":
        return f'<span style="{S};background:{resolve(tokens, "--glodrik-accent")};color:{c};font-weight:600">Save</span>'
    if kind == "text":
        return f'<span style="{S};background:{surface};color:{c}">● Sample text</span>'
    if kind == "bg":
        return f'<span style="{S};background:{c};color:{text}">Sample text</span>'
    if kind == "border":
        return f'<span style="{S};background:{surface};color:{text};border:2px solid {c}">Panel</span>'
    if kind == "badge":
        fg = resolve(tokens, name.replace("-bg", "-fg"))
        return f'<span style="{S};background:{c};color:{fg};font-weight:600">✓ Badge</span>'
    if kind == "bar":
        return (f'<span style="{S};background:{surface};color:{text}">'
                f'<span style="display:inline-block;width:70px;height:10px;background:{c};border-radius:2px"></span> 12</span>')
    if kind == "avatar":
        return (f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-chrome-avatar-text")};'
                'border-radius:50%;font-weight:600">A</span>')
    if kind == "forge":
        return f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-forge-text")}">Glodrik</span>'
    if kind == "forge-text":
        return f'<span style="{S};background:{resolve(tokens, "--glodrik-forge-bg")};color:{c}">Glodrik</span>'
    raise ValueError(kind)


def code(tokens: dict, name: str, kind: str) -> str:
    v = f"`{resolve(tokens, name)}`"
    if kind == "badge":
        v += f" on … text `{resolve(tokens, name.replace('-bg', '-fg'))}`"
    if kind == "avatar":
        v += f", text `{resolve(tokens, '--glodrik-chrome-avatar-text')}`"
    return v


lines = [
    "# Glodrik colour palette",
    "",
    "Every colour of Glodrik's UI, in both themes, with what it's used for and a sample on the theme's own surface.",
    "Generated from `frontend/src/theme.css` (the only place colours are set; AGENTS.md, \"Theme and styling\") by",
    "`frontend/scripts/palette.py`, so it is complete; change colours there, then run the script again. The samples",
    "are inline HTML: open this file in a Markdown preview that renders it (VS Code, GitLab, a browser).",
    "",
    "## Rules for the palette",
    "",
    "- **Two themes:** dark (the default) and light. Every token exists in both.",
    "- **Contrast:** text tokens at least WCAG AA (4.5:1) on `--glodrik-surface` and `--glodrik-page` of their theme;",
    "  badge text on its badge background too.",
    "- **No purple, violet or lilac**, not as a hue close to them either (indigo, magenta).",
    "- **The accent stays neutral** (silver in dark, graphite in light): it marks the one primary action, selection",
    "  and focus. Colour carries meaning instead:",
    "  - **States** (success, progress, danger, warning, neutral) for results and conditions, as text, badges and",
    "    charts.",
    "  - **Kinds**: blue for automation, teal for infrastructure, silver for administration, for icons and charts",
    "    of a kind, never for states. A kind colour must be clearly different from every state colour (blue isn't",
    "    \"in progress\"; teal is also \"Local\" for now).",
    "- **Charts** use softer tones than badges; a series and its legend swatch are the same colour.",
    "",
]
for title, intro, rows in GROUPS:
    lines += [f"## {title}", ""]
    if intro:
        lines += [intro, ""]
    lines += ["| Token | Light | Dark | Usage | Light sample | Dark sample |", "| --- | --- | --- | --- | --- | --- |"]
    for name, kind, usage in rows:
        ls = f'<span style="{S};background:{resolve(light, "--glodrik-page")}">{sample(light, name, kind)}</span>'
        ds = f'<span style="{S};background:{resolve(dark, "--glodrik-page")}">{sample(dark, name, kind)}</span>'
        lines.append(f"| `{name}` | {code(light, name, kind)} | {code(dark, name, kind)} | {usage} | {ls} | {ds} |")
    lines.append("")

lines += [
    "## Beyond these tokens",
    "",
    "- PatternFly's own tokens follow these (the accent, links, text, surfaces, danger text): theme.css maps them.",
    "- The dark theme's floating surfaces (menus, popovers) are `#2b3035`.",
    "- Fixed exceptions: the marketing logos and the sign-in illustration (brand artwork), the chart kit's",
    "  fallbacks and its white value labels.",
    "",
]
open(out, "w").write("\n".join(lines))
print(f"{out}: {sum(len(r) for _g, _i, r in GROUPS)} tokens")
