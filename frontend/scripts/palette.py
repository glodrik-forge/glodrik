# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
"""Writes the docs repo's design/colors.md from Glodrik's theme.css: every --glodrik-* colour token in both themes,
its usage, and samples (inline HTML) on the theme's own surface.

    python3 scripts/palette.py src/theme.css ~/code/sindri/docs/design/colors.md

A token added to theme.css needs its usage in GROUPS below, or this stops and names it."""

import re
import sys

theme_css, out = sys.argv[1], sys.argv[2]
css = open(theme_css).read()


def block(selector_start: str) -> dict[str, str]:
    i = css.index(selector_start)
    body = css[css.index("{", i) + 1 : css.index("\n}", i)]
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
    while m := re.fullmatch(r"var\((--glodrik-[a-z0-9-]+)\)", v):
        v = tokens[m.group(1)].split("/*")[0].strip()
    return v


# (token, kind of sample, usage). Kinds: text (coloured text), bg (a surface with text on it), button (the accent
# with its text), badge (bg token; its -fg pair is shown with it), bar (a chart colour), border, avatar.
GROUPS: list[tuple[str, str, list[tuple[str, str, str]]]] = [
    (
        "Accent and links",
        "The one primary action per page or dialog, selection and focus; links. Silver in dark, "
        "graphite in light, so the colours below carry the meaning.",
        [
            (
                "--glodrik-accent",
                "button",
                "Primary buttons (Edit project, Create, Save), selected segmented controls, focus rings, the chosen row's outline and tint, links' base.",
            ),
            ("--glodrik-accent-hover", "button", "Primary button hover."),
            ("--glodrik-accent-clicked", "button", "Primary button pressed."),
            (
                "--glodrik-on-accent",
                "text-on-accent",
                "Text and icons on the accent (primary buttons, selected segments).",
            ),
            (
                "--glodrik-accent-50",
                "bg",
                "PatternFly's subtle brand background (selected list items, light highlights).",
            ),
            ("--glodrik-accent-100", "bg", "Subtle brand hover; the current navigation entry's background (light)."),
            ("--glodrik-link", "text", 'Links, the current tab, name links and "Open list".'),
            ("--glodrik-link-hover", "text", "Links on hover."),
            (
                "--glodrik-link-underline",
                "text",
                "Every text link's underline: its own colour, softened; full on hover.",
            ),
        ],
    ),
    (
        "Surfaces and lines",
        "The page backdrop, panels on it (tables with their toolbar, cards, dialogs), the shell.",
        [
            ("--glodrik-page", "bg", "The page backdrop behind panels."),
            ("--glodrik-surface", "bg", "Panels, cards, dialogs, form fields, the Content tiles."),
            ("--glodrik-chip", "bg", "Chips: count chips, branch chips, disabled fields."),
            ("--glodrik-hover", "bg", "Subtle hover on surfaces; table header cells in diffs."),
            ("--glodrik-compare-marked-bg", "bg", "Comparing runs: output lines only one run has."),
            (
                "--glodrik-mail-preview-bg",
                "bg",
                "A notifier's mail preview: behind the mail, light in both themes, as mail clients show it.",
            ),
            (
                "--glodrik-row-hover",
                "bg",
                "Table row hover; the row holding the keyboard focus too (with the accent edge); the search dialog's active option; tile hover.",
            ),
            ("--glodrik-failed-bg", "bg", "Tint of failed rows (with a red edge)."),
            ("--glodrik-border", "border", "Panel borders, separators, table lines, tile borders."),
            (
                "--glodrik-control-border",
                "border",
                "Borders of controls (inputs, secondary buttons); the empty part of progress bars.",
            ),
            ("--glodrik-chrome-bg", "bg", "The header bar and the footer."),
            ("--glodrik-sidebar-bg", "bg", "The sidebar."),
            ("--glodrik-sidebar-border", "border", "The sidebar's edge."),
            ("--glodrik-nav-current-bg", "bg", "The current navigation entry."),
            ("--glodrik-nav-current-text", "text", "The current navigation entry's text."),
            ("--glodrik-chrome-avatar", "avatar", "The user avatar's circle (with --glodrik-chrome-avatar-text)."),
        ],
    ),
    (
        "Text",
        "",
        [
            ("--glodrik-text", "text", "Body text, headings, values."),
            (
                "--glodrik-muted",
                "text",
                "Secondary text: terms in cards, sidebar labels, table headers, notes, the footer.",
            ),
        ],
    ),
    (
        "States",
        "Results and conditions, as text and icons. Badges and charts have their own tokens below.",
        [
            ("--glodrik-success", "text", "Successful, synced; good figures on the Overview."),
            (
                "--glodrik-progress",
                "text",
                "In progress, only what is actively running: running jobs, syncing projects and sources; progress bars, spinners.",
            ),
            (
                "--glodrik-danger",
                "text",
                "Failed, errors, Delete in menus, form errors (also PatternFly's danger text); bad figures.",
            ),
            (
                "--glodrik-danger-fill",
                "fill",
                "Danger buttons (Delete …): Glodrik's red with white text in both themes.",
            ),
            ("--glodrik-danger-fill-hover", "fill", "Danger buttons on hover."),
            ("--glodrik-danger-fill-clicked", "fill", "Danger buttons while pressed."),
            (
                "--glodrik-warning",
                "text",
                'Warnings (e.g. "no webhook secret yet: pushes are refused"); the base of Ansible\'s changed.',
            ),
            ("--glodrik-neutral", "text", "Canceled, never synced, local, paused; the live dot when paused."),
        ],
    ),
    (
        "Kinds",
        "One colour family per kind of object (kindIcons.ts KIND_TONES), for its icons and charts, never for states.",
        [
            (
                "--glodrik-kind-automation",
                "text",
                "Automation: the overview, projects, templates, jobs, schedules, automation content (icons in the navigation, search, project rows, Content tiles; the playbooks-by-directory chart; the chosen tile's border and tint).",
            ),
            (
                "--glodrik-kind-infra",
                "text",
                "Infrastructure: inventories, hosts, credentials, execution environments, notifiers (icons).",
            ),
            (
                "--glodrik-kind-admin",
                "text",
                "Administration and utilities: organization, users, topology, audit log (icons).",
            ),
        ],
    ),
    (
        "Status badges",
        "Filled badges with an icon (.glodrik-badge-*): background (-bg) with its text (-fg).",
        [
            ("--glodrik-badge-success-bg", "badge", "Successful, Synced, Enabled."),
            ("--glodrik-badge-progress-bg", "badge", "Running, Syncing."),
            ("--glodrik-badge-danger-bg", "badge", "Failed, Sync failed."),
            (
                "--glodrik-badge-error-bg",
                "badge",
                "Error, a job that couldn't run: dark red (the unreachable pair), apart from Failed and from changed's amber.",
            ),
            (
                "--glodrik-badge-neutral-bg",
                "badge",
                "Canceled (ban icon), Never synced (circle), Local and static inventories (minus circle: nothing to sync), Pending, Queued and Waiting (clock), Disabled.",
            ),
        ],
    ),
    (
        "Charts",
        "Series colours (useChartTokens), softer than the badges.",
        [
            ("--glodrik-chart-success", "bar", "Successful runs, synced projects and sources."),
            ("--glodrik-chart-failure", "bar", "Failed runs and syncs."),
            (
                "--glodrik-chart-error",
                "bar",
                "Jobs that couldn't run (Error): dark red, the dark-danger base in light, its own darker red in dark (apart from Failed).",
            ),
            ("--glodrik-chart-neutral", "bar", "Canceled runs, never synced."),
            ("--glodrik-progress", "bar", "Running, syncing (shares the state token)."),
            (
                "--glodrik-kind-automation",
                "bar",
                "Automation content (playbooks by directory) (shares the kind token).",
            ),
            (
                "--glodrik-chart-local",
                "bar",
                "Local projects, static inventories: nothing to sync; a grey apart from never synced.",
            ),
            ("--glodrik-chart-median", "bar", '"Typical run" and "Typical sync" (the median duration).'),
            ("--glodrik-chart-p95", "bar", '"95% finish within" (the 95th percentile).'),
            (
                "--glodrik-chart-infra",
                "bar",
                'Medians, trends and sparklines on infrastructure pages (ChartTone "infra").',
            ),
            ("--glodrik-chart-infra-p95", "bar", '"95% finish within" on infrastructure pages.'),
            (
                "--glodrik-chart-trend",
                "bar",
                "A metric's trend: the sparklines of the Overview and Statistics figures.",
            ),
            ("--glodrik-chart-heatmap", "bar", "The activity heatmap's cells, lighter for fewer runs."),
            (
                "--glodrik-chart-teal",
                "bar",
                "A base colour, not used directly: Ansible's ignored, the audit log's runs and \"95% finish within\" point to it.",
            ),
            ("--glodrik-chart-dark-danger", "bar", "A base colour: Ansible's unreachable and Error point to it."),
            ("--glodrik-chart-grid", "border", "Chart grid lines and axis shadows."),
            (
                "--glodrik-chart-label-light",
                "label",
                "Values inside bars on dark fills: of the two labels, the one with more contrast on the bar.",
            ),
            (
                "--glodrik-chart-label-dark",
                "label",
                "Values inside bars on light fills (the dark theme's bright bars).",
            ),
        ],
    ),
    (
        "Ansible results",
        "One token per result, in host summaries, task counters and their charts. Host summaries count hosts "
        "by their worst result; task counters count task results, ok without changed, so they add up.",
        [
            ("--glodrik-result-ok", "bar", "ok (green)."),
            ("--glodrik-result-changed", "bar", "changed (amber)."),
            ("--glodrik-result-failed", "bar", "failed (red)."),
            ("--glodrik-result-unreachable", "bar", "unreachable (dark red)."),
            ("--glodrik-result-skipped", "bar", "skipped (blue for now, sharing the automation value)."),
            (
                "--glodrik-result-ignored",
                "bar",
                "ignored: failed but ignored (teal for now, sharing --glodrik-chart-teal).",
            ),
            (
                "--glodrik-result-ok-bg",
                "badge",
                "ok as a badge: counts of a host or task in job and host lists (the Successful pair).",
            ),
            ("--glodrik-result-changed-bg", "badge", "changed as a badge."),
            ("--glodrik-result-failed-bg", "badge", "failed as a badge (the Failed pair)."),
            ("--glodrik-result-unreachable-bg", "badge", "unreachable as a badge: filled dark red, apart from failed."),
            ("--glodrik-result-skipped-bg", "badge", "skipped as a badge."),
            ("--glodrik-result-ignored-bg", "badge", "ignored as a badge."),
        ],
    ),
    (
        "Audit log categories",
        "The audit log's activity chart and legend, and the dot of each change in Recent changes.",
        [
            ("--glodrik-audit-configuration", "bar", "Configuration changes (green)."),
            ("--glodrik-audit-access", "bar", "Access: grants, tokens, memberships (the automation value for now)."),
            ("--glodrik-audit-authentication", "bar", "Sign-ins and sign-outs (the chart neutral)."),
            ("--glodrik-audit-runs", "bar", "Launches, cancels, relaunches (the chart teal for now)."),
        ],
    ),
    (
        "Sign-in page",
        "The branded hero beside the sign-in form, the same in both themes.",
        [
            ("--glodrik-forge-bg", "forge", "The hero's background."),
            ("--glodrik-forge-steel", "forge", "The hero's diagonal steel stripe."),
            ("--glodrik-forge-text", "forge-text", "The hero's text and artwork."),
            ("--glodrik-forge-muted", "forge-text", "The hero's tagline and claim."),
            ("--glodrik-forge-edge", "forge", "Edges in the hero's artwork."),
        ],
    ),
]

listed = (
    {t for _g, _i, rows in GROUPS for t, _k, _u in rows}
    | {t.replace("-bg", "-fg") for _g, _i, rows in GROUPS for t, k, _u in rows if k == "badge"}
    | {"--glodrik-chrome-avatar-text"}
)
missing = sorted(set(light) - listed)
if missing:
    sys.exit(f"tokens without a usage: {missing}")

# Each badge with its real icons and words (StatusLabel, SyncStatus, the notifications).
BADGE_SAMPLES = {
    "--glodrik-badge-success-bg": ["✓ Successful"],
    "--glodrik-badge-progress-bg": ["⟳ Running"],
    "--glodrik-badge-danger-bg": ["⚠ Failed"],
    "--glodrik-badge-error-bg": ["⚠ Error"],
    "--glodrik-badge-neutral-bg": ["⊘ Canceled", "◯ Never synced", "⊖ Local", "◷ Queued"],
    "--glodrik-result-ok-bg": ["ok 5"],
    "--glodrik-result-changed-bg": ["changed 2"],
    "--glodrik-result-failed-bg": ["failed 1"],
    "--glodrik-result-unreachable-bg": ["unreachable 1"],
    "--glodrik-result-skipped-bg": ["skipped 3"],
    "--glodrik-result-ignored-bg": ["ignored 1"],
}
BARS = [
    "--glodrik-chart-success",
    "--glodrik-chart-failure",
    "--glodrik-chart-neutral",
    "--glodrik-progress",
    "--glodrik-kind-automation",
    "--glodrik-chart-local",
    "--glodrik-chart-teal",
    "--glodrik-chart-dark-danger",
]


def contrast(a: str, b: str) -> float:
    def lum(h: str) -> float:
        r, g, b_ = (int(h.lstrip("#")[i : i + 2], 16) / 255 for i in (0, 2, 4))

        def f(c: float) -> float:
            return c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4

        return 0.2126 * f(r) + 0.7152 * f(g) + 0.0722 * f(b_)

    x, y = sorted((lum(a), lum(b)), reverse=True)
    return (x + 0.05) / (y + 0.05)


S = "padding:3px 10px;border-radius:4px;display:inline-block;font:14px Inter,sans-serif"


def sample(tokens: dict, name: str, kind: str) -> str:
    c = resolve(tokens, name)
    surface, text = resolve(tokens, "--glodrik-surface"), resolve(tokens, "--glodrik-text")
    if kind == "button":
        return f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-on-accent")};font-weight:600">Edit project</span>'
    if kind == "text-on-accent":
        return (
            f'<span style="{S};background:{resolve(tokens, "--glodrik-accent")};color:{c};font-weight:600">Save</span>'
        )
    if kind == "text":
        return f'<span style="{S};background:{surface};color:{c}">● Sample text</span>'
    if kind == "bg":
        return f'<span style="{S};background:{c};color:{text}">Sample text</span>'
    if kind == "fill":  # a filled button: white text, as theme.css's danger buttons
        return f'<span style="{S};background:{c};color:#ffffff;font-weight:600">Delete</span>'
    if kind == "border":
        return f'<span style="{S};background:{surface};color:{text};border:2px solid {c}">Panel</span>'
    if kind == "badge":
        fg = resolve(tokens, name.replace("-bg", "-fg"))
        return " ".join(
            f'<span style="{S};background:{c};color:{fg};font-weight:600">{label}</span>'
            for label in BADGE_SAMPLES[name]
        )
    if kind == "label":
        # The bars this label is chosen for, as charts/index.tsx labelOn chooses; with its contrast.
        other = resolve(
            tokens, "--glodrik-chart-label-dark" if name.endswith("-light") else "--glodrik-chart-label-light"
        )
        out = []
        for bar in BARS:
            fill = resolve(tokens, bar)
            if contrast(fill, c) >= contrast(fill, other):
                out.append(
                    f'<span style="{S};background:{fill};color:{c};font-weight:600">12 · {contrast(fill, c):.1f}:1</span>'
                )
        return " ".join(out) or "(no bar in this theme)"
    if kind == "bar":
        return (
            f'<span style="{S};background:{surface};color:{text}">'
            f'<span style="display:inline-block;width:70px;height:10px;background:{c};border-radius:2px"></span> 12</span>'
        )
    if kind == "avatar":
        return (
            f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-chrome-avatar-text")};'
            'border-radius:50%;font-weight:600">A</span>'
        )
    if kind == "forge":
        return f'<span style="{S};background:{c};color:{resolve(tokens, "--glodrik-forge-text")}">Glodrik</span>'
    if kind == "forge-text":
        return f'<span style="{S};background:{resolve(tokens, "--glodrik-forge-bg")};color:{c}">Glodrik</span>'
    raise ValueError(kind)


def code(tokens: dict, name: str, kind: str) -> str:
    v = f"`{resolve(tokens, name)}`"
    if kind == "badge":
        fg = resolve(tokens, name.replace("-bg", "-fg"))
        v += f" with text `{fg}` ({contrast(resolve(tokens, name), fg):.1f}:1)"
    if kind == "avatar":
        v += f", text `{resolve(tokens, '--glodrik-chrome-avatar-text')}`"
    return v


lines = [
    "# Glodrik colour palette",
    "",
    "Every colour of Glodrik's UI, in both themes, with what it's used for and a sample on the theme's own surface.",
    'Generated from `frontend/src/theme.css` (the only place colours are set; AGENTS.md, "Theme and styling") by',
    "`frontend/scripts/palette.py`, so it is complete; change colours there, then run the script again. The samples",
    "are inline HTML: open this file in a Markdown preview that renders it (VS Code, GitLab, a browser).",
    "",
    "## Rules for the palette",
    "",
    "- **Two themes:** dark (the default) and light. Every token exists in both.",
    "- **Contrast:** text tokens at least WCAG AA (4.5:1) on `--glodrik-surface` and `--glodrik-page` of their theme;",
    "  badge text on its badge background too. Meaningful graphics (chart series, state icons, control borders) at",
    "  least 3:1 against what is next to them; decorative lines (grid, separators) may be subtler. Text inside a chart",
    "  bar takes `--glodrik-chart-label-light` or `-dark`, whichever contrasts more with that bar.",
    "- **No purple, violet or lilac**, not as a hue close to them either (indigo, magenta).",
    "- **The accent stays neutral** (silver in dark, graphite in light): it marks the one primary action, selection",
    "  and focus. Colour carries meaning instead:",
    "  - **States** for results and conditions, as text, badges and charts: green success, orange in progress (only",
    "    what is actively running), red danger, amber warning, grey neutral. Waiting (queued, pending, waiting to be",
    "    sent) is grey with a clock icon, not orange; local and static (nothing to sync) are grey with their own",
    "    icon. Every badge has an icon and a word, so colour is never the only signal.",
    "  - **Kinds**: blue for automation (projects, templates, jobs, schedules and all automation content: playbooks,",
    "    roles and collections alike, told apart by their icons), teal for infrastructure, silver for administration;",
    "    for icons and charts of a kind, never for states. Kinds and states may share a hue (blue automation and",
    "    skipped, grey administration and neutral states) but must be clearly apart within one component or chart,",
    "    and are always told apart by their labels and icons as well. A Permissions tab takes its object's kind: teal",
    "    on inventories, credentials and environments, blue on projects, templates and the workspace.",
    "- **Links** are never underlined, only on hover, wherever they are (one rule in `theme.css`); PatternFly's own",
    "  links (navigation, tabs, breadcrumbs, link buttons) follow the same look.",
    "- **One token per use:** a token is named for what it means (`--glodrik-result-skipped`), not its colour, even",
    "  when it shares a value with another; then one use can change without recolouring the rest.",
    "- **Hover, focus and selection:** hover is `--glodrik-row-hover`. The row holding the keyboard focus gets the same",
    "  background, an accent edge on its left and the focus ring (2 px accent outline) on the focused element.",
    "  A chosen row (its details open beside the list) keeps a 1 px accent outline and an accent tint until closed.",
    "  A failed row keeps its red edge, tint and red badge when focused or chosen: its focus then shows by the",
    "  hover background and the neutral focus ring on its focused element, its selection by the neutral outline and",
    "  tint, so neither replaces the failure. Lists select in the neutral accent; only the Content tab's count tiles",
    "  take their kind's tint when pressed.",
    "- **Ansible results:** ok green, changed amber, failed red, unreachable dark red (filled), skipped blue, ignored",
    "  teal, each with its own tokens: a chart colour and a badge pair, the same in charts, summaries and result",
    "  badges; the words stay Ansible's lowercase.",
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
    "  fallbacks.",
    "- PatternFly label colours on a few outlined tags that aren't states (External, SSO, Directory, where a",
    "  credential comes from): PatternFly's own palette, not these tokens.",
    "",
]
open(out, "w").write("\n".join(lines))
print(f"{out}: {sum(len(r) for _g, _i, r in GROUPS)} tokens")
