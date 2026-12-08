# AGENTS.md: Glodrik's UI guidelines

Adds to the [repository's rules](../AGENTS.md).

Rules for anyone, human or agent, changing this UI. They come from the user's mockups and corrections. The most
important one: **one way for one thing**. Before adding UI, find the page that already does the same thing and reuse
its component or class. If two pages do the same thing differently, that's a bug: fix both. Compare a new screen with
an existing one side by side, in dark and light, before calling it done.

The background (why PatternFly, the mockups, what's built) is in the docs repo: `design/ui-cli-and-tui.md`, charts in
`design/jobs-and-insights.md` ("Charts: Glodrik's own").

## Foundations

- **PatternFly 6 with Glodrik's theme.** Colours, fonts, radius and spacing are PatternFly tokens overridden in
  `src/theme.css`, for dark (the default) and light. Use the tokens (`--glodrik-accent`, `--glodrik-muted`,
  `--glodrik-border`, `--glodrik-row-hover`, `--glodrik-badge-*`, `--glodrik-chart-*`, …). Never hard-code a colour in a
  component; add a token to both themes instead.
- **No purple, violet or lilac anywhere** in the project: not as a token, a chart colour, a PatternFly label colour
  or an icon. The user doesn't want it. For one more distinct colour use teal (`--glodrik-chart-teal`), through a
  token named for its use.
- **The accent marks the one main action** of a page or dialog (a primary button). Everything else is secondary,
  plain or a link. Links are in the accent too. The accent is silver in dark mode and graphite in light mode (`--glodrik-accent*`).
- **Fonts:** Inter for text, JetBrains Mono (`.glodrik-mono`) for paths, commits, branches, URLs, modules and other
  machine text. Numbers in tables right-aligned with `.glodrik-number`.
- **Contrast** is WCAG AA (4.5:1) in both themes.
- **Text helpers:** `.glodrik-muted`, `.glodrik-small`, `.glodrik-strong`, `.glodrik-ellipsis`.
- **Links:** a link to a whole list (a card's heading, a kind in search) is `OpenListLink`: "Open list →", never
  underlined, with the list's name for screen readers. An object's name that opens it is the link itself
  (`.glodrik-name-link`: bold), not a separate "View …" link beside it. No "View …" labels. **Every text link is
  underlined** (since 2026-12-01; on hover only before, and links were hard to find): a soft line in the link's
  colour (`--glodrik-link-underline`), full on hover, in both themes; names, `KindLink`, detail card values, inline
  link buttons alike. Colour alone doesn't mark a link. Not underlined: "Open list →", navigation (sidebar, tabs,
  breadcrumbs, footer), and links that are badges, tiles or cards.
- **Icons:** one icon per kind of object (template, project, inventory, host, credential, environment, job), from
  `KIND_ICONS` in `src/kindIcons.ts`, wherever the kind shows: the navigation, search, a details page's heading (`KindTitle`), a run (`runIcon`: a sync has the sync icon, every other run the job's; in jobs lists' rows, a job's heading
  through `KindTitle`'s `icon` and the cancel dialog), a credential's type (`CREDENTIAL_ICONS`, `credentialIcon`: Machine
  a key, Source control code, Proxy arrows, Certificate authorities a certificate, Galaxy boxes, NetBox a sitemap,
  Environment a code file, Mail server an envelope, Entra an ID badge, Ansible Vault a shield, Container registry a
  warehouse; the navigation keeps the kind's key), a notifier's type (`NOTIFIER_ICONS`, `notifierIcon`: E-mail an
  envelope, Teams people, Slack a hashtag; the kind and the navigation a bell), the organization a building, a team
  people, a group a pair of people (Users in the navigation a single person) wherever a credential or notifier shows: `CredentialLink` for links,
  `credentialOption` in menus (`MenuSelect` and `PickList` take an `icon`), `CredentialIcon` in rows, dialogs and search,
  and anything new. Don't pick
  an icon for a kind in a component. Import icons one per file (`@patternfly/react-icons/dist/esm/icons/…-icon`),
  not from the `@patternfly/react-icons` package as a whole.
- **Kind colours** (`KIND_TONES` and `toneClass` in `src/kindIcons.ts`, tokens `--glodrik-kind-*`): **blue** for
  automation (the overview, projects, templates, jobs, schedules, automation content: the Workspace group; the overview since 2026-12-01, silver before), **teal** for infrastructure (inventories,
  hosts, credentials, execution environments, notifiers: since 2026-11-30, silver before), **silver** for
  administration and utilities (organization, teams, groups, users, topology, audit log; a Permissions tab
  takes its object's tone, silver on the organization and teams). They colour a kind's icons (navigation, search, project
  rows, the Content tiles, an empty list's icon through `tonedIcon(kind)`, as PatternFly's `EmptyState` would grey it) and its charts (`t.blue`), never states: badges keep the status colours, and "in
  progress" (running, syncing) is orange (`--glodrik-progress`). Playbooks, roles and collections are all blue,
  told apart by their icons. The whole palette with samples:
  `design/colors.md` in the docs repo, written by `scripts/palette.py` from theme.css: run it after changing a colour.

## Type scale

Three text sizes, the same in both themes, plus the page heading. The rules are in `src/app.css`.

| Size  | PatternFly token                            | Use                                                                                                                                                                                                                                                                                                                                                                                                                                                                        |
| ----- | ------------------------------------------- | -------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------------- |
| 12 px | `--pf-t--global--font--size--body--sm`      | Sidebar section labels (also the organization switcher's), secondary details, mono text (`.glodrik-mono`) outside a detail card's values, table headers, chart axes.                                                                                                                                                                                                                                                                                                       |
| 14 px | `--pf-t--global--font--size--body--default` | Body text, controls and links; everything in a detail card's values (DetailCard) and in a details panel's body (EventDetails, PlaybookDetails: its headings too, only the panel's title is 16 px), mono text and notes too, so a card has one size; status badges and tags (also compact ones in tables: the table's text size); breadcrumbs, search and its shortcut hint, the organization selector, sidebar utility actions, footer text and links, account menu items. |
| 16 px | `--pf-t--global--font--size--body--lg`      | Card headings, metric values on the Overview, sidebar navigation links, the account name in the header.                                                                                                                                                                                                                                                                                                                                                                    |
| 36 px | `2.25rem` (app.css, `h1.pf-v6-c-title`)     | The page heading (`h1`), on every page including the Overview and object pages; the counts of the Content tab's tiles.                                                                                                                                                                                                                                                                                                                                                     |

PatternFly's size tokens above 16 px (`lg` to `4xl`, which its titles, modals and empty states use) are set to 16 px in
`app.css`, so no component brings 18, 20 or 24 px. Write sizes as these tokens, never as `rem` or `px` values.
Use weight for emphasis within a size, not another size. Logo artwork, icons and the avatar's initials sit outside
this scale; so does the sign-in page, a branded page whose type grows with the window (`login.css`).

## The shell

- **Header:** where you are (section and page), search (Ctrl/Cmd+K), the theme switch, the notification inbox,
  help (a menu: Documentation, About Glodrik; the help center later), the account menu. The inbox opens a
  placeholder until it exists. Settings (sidebar, system admins) is the settings page.
- **License:** Glodrik is AGPL-3.0-or-later (the collection GPL-3.0-or-later): a new source file starts with the
  two SPDX lines the others have. The build lists the third-party packages it bundles with their licenses
  (`vite.config.ts`, shown on the About page); a new dependency must be under a license compatible with the AGPL
  (MIT, BSD, ISC, Apache-2.0, OFL, LGPL, GPL-3.0, AGPL-3.0; not GPL-2.0-only, SSPL, BUSL or "non-commercial").
- **Search** (`SearchDialog`, `src/search.ts`, docs `design/search.md`): one dialog over `GET /api/search` and the
  navigation's pages. A new searchable kind goes into the API's search, `KIND_LABELS`, `hitLink` and, if its list
  can search, `allLink`. Lists keep their search text in `?q=` with `useUrlSearch`: "Open list" lands there, and
  going back finds it again.
  The dialog shows three hits per kind and filter chips by kind (PatternFly's `ToggleGroup` with
  `.glodrik-toggle-group-spaced`, which wraps). A kind's heading always has "Open list" (not underlined) to its
  list searched for the query, where the list can search. The footer's "Show 10 more" (fewer at the end) shows the
  next hits in the dialog's order, a kind's rest before the next kind's (`morePlan`), asking the API kind by kind
  (`kind`, `offset`) until all are shown. With one kind chosen it loads only that kind's; more of one kind never
  loads more of another. The dialog's logic (links, option order, adding hits) is in
  `src/search.ts` with its tests. Arrow keys, Enter and Escape work without visible hints.
- **Theme:** the header's sun/moon switch changes the theme **for this browser session only** (`toggle` in
  `theme.ts`, sessionStorage). The lasting choice (dark, light, like the system) is a user setting
  (`choose`, localStorage) and belongs on the planned settings page, not in the account menu.
- **Sidebar:** the logo, the organization, then the navigation groups (Workspace, Infrastructure, Administration),
  **every group foldable** the same way (`NavExpandable` with `.glodrik-nav-group`). Settings and Collapse at the bottom.
- **Footer:** the product, documentation, source code, "Keyboard shortcuts". That opens the app's one keyboard
  help (`keys.tsx`), as `?` does on every page: the current page's keys (from `useListKeys`) and those of every page.
- **Names:** the jobs list is **Jobs** in the navigation, the header and its page heading. An object's tab of its runs is
  **Jobs** too (`JobRunsTab`, since 2026-11-27; "Job runs" stays only a count, as on Statistics). The logo is the raster artwork (`glodrik-wordmark.webp`, `glodrik-mark.webp`) in
  both themes.

## Theme and styling

The look is a **theme**, not page CSS. Changing it (other colours, say silver and black) means changing
`src/theme.css`, and nothing in the pages or components. **`theme.css` holds colours only**: the tokens, font
families, radius, and colour rules, meaning only the properties `color`, `background` and `border-color` and
PatternFly's colour variables (`--pf-v6-c-…--Color`, `--BackgroundColor`, `--BorderColor`). Sizes, spacing, font sizes and weights go to
`src/app.css` (shared: shell, forms, cards, the type scale) or to a page's CSS (layout). If a restyle seems to need a page file changed, the
page is doing something it shouldn't: fix that by moving it into the theme, not by styling the page again.

- **Borders, outlines and shadows** have a size, so they're not theme rules: write each whole
  (`border-block-start: 1px solid var(--glodrik-border)`, a focus ring `outline: 2px solid var(--glodrik-accent)` with
  its offset, an `inset 3px 0 var(--glodrik-accent)` edge) next to its element's layout in `app.css` or the
  component's CSS, with a token as its colour. So is a component's width variable (`--pf-v6-c-…--BorderWidth`).
  The shell's separators in `app.css` are the example.
- **`app.css` is for what many components share.** A rule only one component or page uses goes into that
  component's or page's CSS file, also its font sizes (as tokens) and its separators.
- **Removing a class from the TSX removes its CSS too**, in every file (`grep -rn "the-class" src`).

Where a style goes, in this order. Take the first layer that can do it:

1. **PatternFly's components and their props.** Buttons are `<Button variant="primary|secondary|tertiary|link|plain"
   size="sm" isDanger>`, nothing else. The same goes for labels, inputs, menus, cards, modals and tabs. Don't build
   your own button, input or card, and don't use a plain `<button>` or `<a>` styled to look like one.
2. **PatternFly's global semantic tokens** (`--pf-t--global--…`), set in `theme.css`: light in `:root` and dark in
   `:root.pf-v6-theme-dark`. Every PatternFly component follows them, so a new accent is a handful of lines. Prefer
   these over everything below.
3. **Glodrik's tokens** (`--glodrik-*`) in `theme.css`, for what PatternFly has no token for: surfaces, the row
   hover, badges (one pair per tone), charts. Every token exists in **both** themes, AA contrast in both (3:1 for
   meaningful graphics). Name a new token for its role (`--glodrik-row-hover`), not its colour
   (`--glodrik-light-grey`), and give each use its own token even when it shares a value
   (`--glodrik-result-skipped: var(--glodrik-kind-automation)`): Ansible's results `--glodrik-result-*`, the audit
   log's categories `--glodrik-audit-*`, durations `--glodrik-chart-median`/`-p95`, local `--glodrik-chart-local`.
   In charts: `t.result`, `t.audit`, `t.p95`, `t.local`.
4. **Component rules for all instances**: their colours in `theme.css`'s block "Components that don't take the
   tokens above" (secondary buttons, segmented controls, form fields), their spacing and sizes in `app.css` (form
   spacing, the shell's type scale, dashboard figures). Such a rule applies to the component everywhere, never to
   one page.
5. **Page and component CSS** (`src/pages/*.css`, `src/components/*.css`): **layout only**, meaning grid, flex,
   gaps, widths, alignment and ellipsis. Colours, backgrounds, borders, radius, shadows and font sizes appear there
   only as `var(--…)` of a token from 2 or 3, never as values.

Not allowed:

- A class per look: `.glodrik-save-button`, `.glodrik-primary-dark`, `.glodrik-card-blue`. A new look is a new
  variant used everywhere (layer 1, 3 or 4) or not at all.
- Restyling a PatternFly component in a page file (`.glodrik-foo .pf-v6-c-button { background: … }`). Tight spots
  may adjust padding there (`project-detail.css`, `job-runs.css` do), nothing else.
- Colour values (`#hex`, `rgb()`, `hsl()`, colour names) outside `theme.css`, and inline `style={{ color: … }}`
  in TSX. `!important`.
- Local copies of tokens. The marketing logos and the sign-in illustration are brand assets with their own colours.
  The chart kit's fallbacks in `src/charts` are also exceptions. Values inside bars take `labelOn(fill, t)`: the
  theme's light or dark label, whichever contrasts more with that bar.
- PatternFly label or badge colours for states: see "Status and badges".

If you need something that doesn't exist yet, add it once in the right layer, use it everywhere it applies, and add
it to this file. Rename a token and all of its references together if its role changes.

To check: `grep -rnE "#[0-9a-fA-F]{3,8}\b|rgba?\(|hsla?\(" src --include=*.css --include=*.tsx | grep -v theme.css`
shows only the known exceptions above, and `grep -rn "pf-v6-c-" src --include=*.css | grep -v theme.css` shows
only layout and padding.

## Page frame

- Every page: `PageSection`s on the page backdrop (no PatternFly sheet), a large `h1` with a one-line description
  below it, the page's actions top right. A list's "New …" button is primary with the plus icon (`PlusIcon`).
- Object pages: the name with its status badge, a description and owner line, the main action plus secondary
  actions, then tabs. **Tabs are in the URL** (`?tab=`), like every other state worth linking.
- **The way back is the shell's breadcrumb, never a back link** (since 2026-11-27): object and form pages call
  `useBreadcrumb` (`breadcrumb.ts`) with their steps after the section ("Projects › ansible-examples › Edit"), every
  step but the last a link (the navigation group is left out for the room); a view inside a page (Grant access)
  adds one with `useBreadcrumbTail`. No back links
  and no breadcrumbs inside the page; on narrow screens only the step back shows. Lists that browse a tree (the
  folders on Templates and Jobs) keep their own path, which is navigation within the list.
- The object's "⋮" menu (vertical ellipsis, `EllipsisVIcon`, on objects and rows alike) holds only rarely used or dangerous actions. On a
  project it holds only Delete.
- Forms for objects are pages of their own (`/projects/new`, `/projects/{id}/edit`), with cards per topic and the
  actions after the last one. Small things (a name, a password) can be dialogs.
- **The blueprint is the project form** (`ProjectForm.tsx`, since 2026-11-27); every object form follows it (since
  2026-11-30 also inventory, host, group, source, credential, execution environment, notifier, and the organization,
  its teams and its groups, which share one form, OrganizationForms.tsx; groups and sources take the inventory's icon):
  one centred column (`.glodrik-form-narrow`, 60rem) with no side cards, the kind's icon in the heading
  (`KindTitle`) and "* Required" beside it, no description line. Field help sits beside the label as an info icon with
  a popover (`FieldHelp` as FormGroup's `labelHelp`, `HelpCheckbox` for checkboxes); only what's needed to fill a field
  in stays below it (units, "0: no time limit", warnings). Less common options fold (`MoreOptions`), with their names
  beside the title, their values once set, and open from the start when one is set. A field that only matters with
  another option shows with it (Cache timeout with Update on launch). The actions follow the last card, no bar and
  no divider: an option about saving ("Sync after creating") on the left, Cancel (secondary) and the action at the
  right. Fields and menus are taller (about 40px) and empty: no example values as placeholders, help is in the popovers.
  A new object's owner comes from `useOwner(owners)` (OwnerSelect.tsx): the team chosen in the sidebar below the
  organization, else the only place the user may create in; never set an owner's default by hand.
  A list of owned objects loads through `useInTeam(useLoad(...), owners)` (owners.ts): with a team chosen in the
  sidebar it shows what that team owns or may use (the whole organization's and what's shared with it too); trees take `owners.listTeams`, and queries that would cover the organization
  add `team`.
  Choices are `MenuSelect` (PatternFly's Select, `OwnerSelect menu`), not the browser's `<select>`, whose list takes
  the system's colours whatever the theme; long lists (time zones) take `filter`, narrowing to what's typed. The
  other forms' `FormSelect`s move over as they're redone (done: project, schedule, template, inventory, host, group,
  source; and the shared
  `PickList`, `MachineCredentialSelect` and `LocationSelect`, wherever they're used). A form's own preview (a schedule's
  next runs) sits beside its fields in the card, as the right column with a divider (`.glodrik-form-sync`). Details
  pages keep the form's labels (Sync timeout).
- No "unsaved changes" or "pending changes" texts, and no notes explaining the obvious under a list or card
  ("All changes are recorded in the audit log", "the file has them"): they talk down to users.
- Form pieces (`src/components`): `Section` and `Helper` (FormCard), `Seconds` for durations, `VarsField` for
  variables (YAML, everywhere, empty: no example placeholder, checked as it's typed: errors by line in plain words, warnings for YAML 1.1
  surprises, Glodrik's reserved names; `VarsView` to show them), `SurveyField` for a template's survey (YAML checked by the
  API as it's typed, problems by line, a preview), `PickList` for choosing several things (credentials, groups, members, and typed
  entries with `custom`): its label (with the help as a popover) above the chosen rows, a trash icon to remove one,
  the "Add …" menu below,
  with rows a source put there locked, `MachineCredentialSelect` for a machine credential (hosts, groups, templates,
  defaults), `VaultCredentialsPick` for vault credentials (templates, sources, defaults) and `VaultCredentialList` to
  show them with the defaults a job also gets. Object pages show details in `Card` and `Row` (DetailCard); a table across the card goes in its
  `after`. Use `SettingStatus` for on/off options (Enabled/Disabled) and `.glodrik-card-grid-even` for
  equal-width cards that stack on narrower screens.
- **A template's Variables tab** (`TemplateVariables.tsx`, logic in `variablePreview.ts`): a host, Show variables, then
  per play the variables as a sorted table (value as YAML, the layer and file it comes from, the values it replaced
  struck through below it), the connection as references, never values: `CredentialLink` and `GatewayLink` (a gateway
  wherever it's referred to: the kind's route icon, a link to the topology's Gateways tab for system admins).
- **A host's and an inventory group's pages** follow the template's (`Host.tsx`, `InventoryGroup.tsx`): Details, their
  memberships (a host's Groups; a group's Hosts and Groups), Variables (as the inventory's), and Jobs and Statistics from
  `EntryTabs.tsx` (`entryRuns.ts`). A membership is added in a small dialog (`AddMemberDialog`: Join group, Add host,
  Add child group) and removed from the row's "⋮", asking first; their forms don't edit memberships.
- **A job's page** follows the template's: the run's icon and status in the heading, where it came from below it
  ("Template:", "Project:", "Inventory:" as a plain link, like the template's "Folder:"), Launch again or Sync again
  as the main action, "Compare with #N" (the template's run before) beside it. Then cards: Job (what it ran, in the template's Job card's order: project, playbook, commit,
  inventory, limit, scope, planned hosts, environment, timeout) or Sync, beside Run (created, duration, who, worker,
  return code), Results (the donut) and Extra variables. Why it failed or couldn't run is a red alert. **Comparing runs** (`Compare.tsx`, `/jobs/compare?a=&b=`, logic in `compare.ts`): the two runs' cards, "Launched
  differently", then a host search and "Only differences" (on by default), the Hosts card and the Tasks grid (tasks by
  hosts, a changed result as both badges with an arrow, a large duration change below it); a cell opens both runs'
  output beside the grid, the lines only one has marked (`.glodrik-compare-marked`). Two runs chosen in a Jobs list
  compare with "Compare". The Output tab's toolbar: the host as a `MenuSelect`, the results' toggles, the task search
  (filtering as typed), Follow at its end. In the Hosts and Tasks tabs a host's or task's name opens its output.
- **Every option the edit form sets shows on the details page**, none hidden behind a disclosure: cards named like
  the form's sections, rows with the form's labels in its order, and an unset option says what it means where
  that isn't obvious ("None: git connects directly" beside "The worker's settings", "None: the team default,
  deploy", "0: every launch syncs"), as the form's choice or helper does; otherwise it's just "None". Never
  what every admin knows (since 2026-12-07): "hosts without one can't be reached", "the output says why",
  "change your password if you don't recognise it", "keep it like a password". Name, description and
  owner are in the header. What a sync or run found (commit, submodules) follows the options. A new form field
  comes with its row.
- **Launching a template** is always `useLaunch` (`SurveyWizard.tsx`): at once without a survey, through the survey's
  wizard with one. The same wizard is the survey's preview.
- **Every details page has Recent changes** (`History`, at the end of Details; `useAuditLink` for its link): projects,
  templates, inventories (with their hosts, groups and sources), hosts, inventory groups, credentials and execution environments. Their Permissions,
  Schedules and Notifications tabs end with Recent changes, too, limited to the tab (`?topic=access`, `schedules`,
  `notifications`; `history` of `SchedulesList` and `NotificationsTab`); the organization's Notifications tab reads
  `/organizations/{id}/history?topic=notifications`. A new details page comes with its `/history` endpoint (`_history`).
- Shared object tabs: `PermissionsView` (Permissions), `History` (recent configuration and access changes from the object's
  `/history` endpoint, below Details and Permissions: a table of Change, User, IP address and Date; each change's dot has its audit category's colour (`auditCategory`, as in the audit log's chart), never red: removing something isn't a failure; with an entry open beside it, displays narrower than 1600px show only Change, `.glodrik-split-hide`), `JobRunsTab` (Jobs) and `StatsTab` (Statistics), both with a
  scope: a project's runs, a template's or an inventory's (with its sources' syncs; no Inventory filter or column);
  `JobRunsTab` also a credential's (the jobs and syncs given it, recorded
  with their spec), an execution environment's (those that ran in it) and a notifier's (those that ran with it
  attached), without Statistics. An object's `JobRunsTab` starts with its charts, like Details and Statistics: Live updates is in the page's header (`live`), the period is 30 days or a chart's span (a removable Period filter), Export sits beside the sort. `JobRunsTab` also lists a place's runs on the Jobs page (scope "place": the page's
  header has Live updates and the period, `RunsPeriodSelect`; the list goes into the page's explorer panel through
  `frame`, with narrow columns beside the tree). Rows have `RowActions`: Relaunch or Sync again when finished, Stop
  or Cancel while not, both asking first (`CancelJobsModal`); Export is an icon beside the sort. `SchedulesList` is the Schedules page and the
  Schedules tab of templates, git projects and inventories with sources (scope); it starts with `PlannedRunsCard` (the next
  seven days of its enabled schedules, `GET /schedules/planned`), whose days narrow the list as a chart's bars do.
  `NotificationsTab` is the Notifications tab of every details page that has one (templates, git projects, inventories
  with sources, the organization), beside Schedules; never a card. It starts with the events as count tiles (notifiers
  per event, choosing the Event filter), then the list: search, Event filter, Add notifier, a checkbox column per event,
  Remove in the row's menu. Count tiles are one style (`.glodrik-tiles`, `.glodrik-tile`), as on the Content tab; what an organization or team
  holds is `CountTiles` (organization.ts `countTiles`).
  Adding a member to a group is `AddMemberModal` (OrganizationMembers.tsx) everywhere: the organization's Members tab
  chooses the group, a group's page passes its own. Dialogs' fields and menus are as tall as a form page's.
  `NotificationsModal` is for places without a page (teams and folders in the Templates tree): the same list, no tiles.
  `AccessModal` (Permissions.tsx) is the same for access: `PermissionsView` with `compact` (no tiles, no chart) in a
  large dialog, for teams and folders in the tree; objects with a details page (templates, projects, inventories,
  credentials, execution environments) have a Permissions tab instead, and no Access in their rows. Both
  have only the dialog's close icon, no Close button.
  `PermissionsView` starts the same way: tiles of direct, inherited, user and group assignments (each choosing its
  Source or Type filter) beside Assignments by role (a bar chooses the Role filter), then the list: search, Type, Role
  and Source filters, "About … roles" (a popover with the type's roles, inheritance and the admins who have access
  anyway; no roles card, no banner), Grant access, Edit and Remove access in the row's actions. The role menus of Grant
  access and Edit show what each role allows below it. A tab's tiles and chart share `.glodrik-tab-overview`.
  The topology's tabs start with `PerformanceCharts` (performance.ts): the component as a
  `MenuSelect` (Services: frontends, Browsers, API instances, PostgreSQL, Valkey; Workers: each worker; Brokers: each worker's brokers;
  Gateways: each gateway, from every worker's connections through it), the period as the stats tabs' segmented control (hour,
  day, week, 90 days; both in the URL), then the component's graphs from the metrics store as `ChartCard`s with
  `Lines` in a `.glodrik-stats-row`, refreshed with the page's Live updates. A new figure is a line in `GRAPHS`.
  `StatsTab` starts with its toolbar (Template, Inventory, Branch and Environment as `FilterSelect`, a git project's
  "Incl. sync jobs" switch, on by default as its Jobs tab lists them, the period's segmented control at its end; no
  heading, no date-range line), then the figures and charts. With syncs, they count everywhere but Playbook usage, and
  their failures are the "Project syncs" hotspot; without, the charts' links open the playbook jobs only. An
  inventory's has Template and Environment, the switch when it has sources, and Template usage and Hosts failing most
  (a bar opens the host) instead of Playbook usage and Failure hotspots, with Source sync health.

## Tables

A list is a **panel** (`.glodrik-panel`): one bordered surface with the toolbar on top and the table below.

- **Toolbar:** search first (`SearchInput`, "Find a …"), then filters as `FilterSelect` (multiple choice, the choices
  as removable labels), sort at the end. Filters, search, sort and page live in the URL when the API pages the
  list. Lists sorted in the browser sort by their column headers instead (`useSort`, `src/components/useSort.ts`:
  natural order, empty values last): **every data column of every such list sorts** (since 2026-12-01), in pages,
  tabs, cards and dialogs alike, the actions column not. Lists whose order means something (newest first, a job's
  tasks as they ran, hosts with failures first, direct grants first) keep it until a header is clicked (`useSort`
  without `initial`); the others start by name. Not sorted: ordered lists whose order is the setting (Galaxy
  servers, inventory sources, survey choices), editors of what's typed or chosen (PickList, a credential's entries),
  and lists the API pages sort by their headers too, by the API (`sortHeader`, with `sort` and `dir` in the URL: Jobs, the audit log). With filters that match nothing: an `EmptyState` with "Clear the filters"; with a period: "Show all time". With nothing in it yet: `CreateFirst` (one sentence, for who may create; no explanation and no button, that's at the top right).
- **Header:** PatternFly's `Th`; the frame makes them small uppercase muted. `variant="compact"`.
- **Rows:** hover is `--glodrik-row-hover` (a subtle graphite tint, from the panel CSS, don't override it). A failed row is
  `.glodrik-row-failed` (tint and red edge). The row with the keyboard focus gets the same hover look, an accent edge
  and the focus ring on its focused element; a failed row keeps its red edge, tint and badge when focused or
  chosen.
- **Rows that open something when clicked** end with a chevron (`AngleRightIcon` with `.glodrik-row-chevron`, muted,
  accent on hover and when chosen). The first column holds an accessible link or button for the same action.
  Rows with individual name links or action buttons alone have no trailing chevron.
- **Row actions: always `RowActions`** (`src/components/RowActions.tsx`), all icons: the row's main action if it has
  one (Sync, Retry sync, Launch, Send a test) and Edit as a pencil, plain icon buttons with a tooltip, then the "⋮"
  (`RowMenu`, plain like them) with the rarer actions (Access, Move, Members) and Delete last, in red after a
  divider: never one click away. Edit and Delete only where the user may; a Delete that can't be done now is
  disabled with its reason. The pencil opens the edit page itself (a link) or the edit dialog, so nobody goes
  through the object's page to fix a field; Delete asks with `ConfirmModal`. No text buttons in rows.
- **Selection:** checkboxes in the first column, bulk actions appear in the toolbar once something is selected.
- **Footer: always `TableFooter`** (`src/components/TableFooter.tsx`), below the panel. Left: notes about the list,
  if any (time zone, what a row opens); no count, as the pagination has it, and no keyboard hint. Right:
  PatternFly's compact pagination, "1 - 20 of 27" with rows per page (10, 20, 50, 100; default 20) in its menu, and the arrows. It shows
  as soon as there's a row, also when everything fits on one page. No numbered page buttons, no second pagination
  on top. Lists the API pages keep `page` and `rows` in the URL (JobRuns, AuditLog); lists the API returns whole
  page in the browser with `usePaging`.
  - Exempt are short lists of a fixed kind inside a form, card or dialog (Galaxy servers, webhook secrets, the
    grant access pickers, recent sign-ins, the topology's components).
- **Keyboard:** every list takes `useListKeys`: `j`/`k` or arrows to move, `Enter` to open, `/` to search, plus its
  own keys (`s` sync, `x` select, `n` new) with their help. They show in the app's keyboard help (`?` or the
  footer's "Keyboard shortcuts"); a page has no help dialog or hint of its own.
- **Counts** in a tab or beside a card's title: `.glodrik-count-chip`. Not beside a page's or a list's heading:
  the pagination says how many there are.
- **Lists of things filed in folders** (templates, jobs) sit beside `FolderTree`
  (`src/components/FolderTree.tsx`): everything at the top, then teams and their folders with counts that include
  subfolders, "Find folder…", and "Hide folders" (remembered per browser; `ShowFoldersButton` brings it back). A
  place shows what's in it including subfolders, with an "Include subfolders" switch; folders appear only in the
  tree, and a place's own actions are in a `RowMenu` beside its name. The place helpers are in `src/tree.ts`.
  "Show teams" (`src/teamsShown.ts`, per browser) can hide the team layer: every team's folders hang from the root,
  which then is also the top level. Label places with `placeLabel` and link with the page's place URL so they follow
  it; pickers (`LocationSelect`) keep the team when there's more than one, as it decides who sees what's there.
- **Narrow places** (a list beside a tree): shorten values to one line (`.glodrik-ellipsis`) and combine columns before
  the actions leave the panel; `.glodrik-scroll-x` on the panel is the last resort, never the page scrolling sideways.
  Such tables take `.glodrik-fixed-table`: fixed columns, `.glodrik-col-select` and `.glodrik-col-actions` (sized by
  PatternFly's cell variables, see app.css), the main column taking the rest.

## Details beside the list

Choosing a row that has details (an audit event, a history entry) opens them **beside the list**, not in a dialog,
a drawer or below: `.glodrik-details-split` (app.css) with the details panel (`EventDetails`; `PlaybookDetails` and `ContentItemDetails` on its look). Columns the list can do without while details are open take `.glodrik-split-hide` (hidden beside them on displays from 1151 to 1599px wide). No overlays. The row is `isClickable`, its first cell a `.glodrik-row-button`, and it ends with the chevron; the chosen row is `.glodrik-row-chosen`: tinted and outlined in the accent, which also colours its chevron. Every row with a chevron opens something: no chevron that does nothing. The URL names the chosen entry (`?event=`, `?playbook=`, `?item=`), so it can be linked. On narrow screens the details go
below. The same on the audit log page and on object pages (History cards).

The template's Survey tab (`SurveyOverview`, model in `surveyOverview.ts`) offers a visibility map and a
searchable question list. Derived visibility uses the same parsed conditions as the wizard. Keep the selected
question and the view in the URL. `SurveyMap` uses solid automation-blue arrows for section dependencies and
continuations. Sections sit side by side only when no two can be shown together (`variable == value` or
`variable in [values]` on the same answer, with no shared values); their arrows merge into one into the next
always-visible section. Unless the branches provably always show one of them (`surveyExhaustive`: an always-shown
required choice whose every value they cover), a dashed muted "otherwise" arrow runs along the right edge past them.
Every section heading has the survey icon (`SurveyIcon`, kindIcons.ts), no tags. Each question with its own condition
appears in an inset within its section. Consecutive questions that share a condition and its sources share the inset.
A condition is shown as itself; one that reads a single answer links to its question. Choice conditions stay in the
inspector. One text size in the map's cards and the list (no small meta text).
Use `DetailsPanel` for the inspector and `SurveyWizard` for launch previews. `TemplateSurvey` is the dedicated
editor. It uses the full page width. Visual mode places a section and question tree (conditional entries show
their condition) beside the selected item's form, with full-width growing text areas for conditions; a choice
question edits its choices in a table. An emptied field leaves the YAML (only `variable` and `value` stay, for
validation to report). Visual and YAML edit one
draft, with the same API validation and launch preview. From the Survey tab it saves only the survey. From the
new or edit template form it applies to the in-progress form, which keeps the other field values and saves everything together.

## Folders beside a list

Templates is the blueprint (mockup of 2026-11-28): the folder tree and the list share one panel (`.glodrik-explorer`),
a divider between them sets the tree's width (`TreeDivider`, 220–480px, remembered like the hidden state and the
folders opened). The pane's head has its title and Hide, Show teams is a switch at its bottom left; hidden, a **Folders** button
sits before the list's search. Rows of about 38px with the count at the right; folders in the automation blue, teams
neutral; the chosen place neutral with the silver edge, chevrons expanding without choosing. Above the list: the
breadcrumb, the place's name with its count and menu, and Include subfolders. Jobs uses the same panel (since
2026-11-30), its charts above it.

## Status and badges

- A status is a **filled badge** (`.glodrik-badge` + `-success`, `-progress`, `-danger`, `-error`, `-neutral`, `-compact` in
  tables) with its icon: `StatusLabel` for jobs, `ProjectStatus`/`SyncStatus` for projects, inventories and their
  sources, `Result` for audit events. One look for every status anywhere: "Synced" has the look and icon of
  "Successful", "Sync failed" of "Failed". No coloured icon-and-word states; don't use PatternFly `Label` colours
  for states.
- **Progress is only what runs** (orange: running, syncing). Waiting (queued, pending, waiting to be sent) is grey
  with a clock icon (`OutlinedClockIcon`, the neutral badge); local projects and static inventories need no sync
  and are grey with a minus-circle icon. Grey states differ by icon: canceled ban, never synced circle.
- A job's status is `StatusLabel`'s compact badge wherever it shows: the Overview, the Jobs lists, a job's and a
  template's header (pending reads "queued", a running job being canceled "canceling").
- **Failed and Error are apart everywhere:** failed, the playbook ran and failed (red, exclamation circle); error, the
  job couldn't run, Glodrik's or its setup's problem (dark red, `-error`, exclamation triangle; not amber, which
  is changed's). Status filters,
  activity charts (`statusColors`: error in `--glodrik-chart-error`) and the Overview count them apart; the API's day
  figures and `RUN_STATUSES` too. Success rates count both as not successful.
- Ansible's results (ok 5, changed 2, …) are compact badges in their result colours (`ResultLabels`,
  `.glodrik-result-*`, `--glodrik-result-*-bg/-fg`), the same mapping as their charts.
- Roles are outlined tags (Permissions), not badges.
- Kinds and names that aren't states (an inventory's type, its sources) are plain outlined tags: `.glodrik-tag`,
  several in a `.glodrik-tags` row.
- Words, not codes: "Successful", "Failed", "Synced", "Never synced". A failed sync shows its short reason.
- Never make up progress: a running sync shows its playbook step ("step 4 of 9") or a bar without a number.

## Time and numbers

- Dates read one way everywhere, in the installation's format (`GLODRIK_DATE_FORMAT`, from `/me`; default
  2026-11-28 15:00): `formatTime`/`formatDateTime`, `formatDate` (with `weekday`, without `year` for chart days, "Nov-28"),
  `formatClock`, `formatDateRange` (`src/components/format.ts`); never `toLocale…String` or `Intl` for dates. Date
  and time fields are `DateField`/`TimeField`, not the browser's `type="date"`, which follows the system's locale.
- `formatAgo` for "4 h ago", `formatDuration` and `formatSeconds` for durations. Lists that group by day name the
  viewer's time zone in their footer notes.
- Periods: presets (24 hours, 7 days, 30 days, …) and custom dates; a preset ends at the next full minute.

## Charts

- Only the chart kit in `src/charts` (Apache ECharts, loaded on demand): `TimeBars` (`showValues` for few bars
  with small counts), `Lines`, `HBars`, `ShareBar` (parts of a whole as one bar), `Donut`, `Heatmap`, `Sparkline`,
  in a `ChartCard` (title with an optional subtitle, legend in a row, a link or an aside such as the period).
  Runs of the last 7 days by result are `ActivityCard` (`src/components/ActivityCard.tsx`), for syncs or jobs,
  narrowed by `params`; the state of a list's objects as one bar is a `ShareBar` with a filtering `Legend`.
- Charts take their area's colour, as the sidebar does: automation (blue) by default; the infrastructure pages
  (inventories, hosts, credentials, environments, notifiers) wrap their content in `<ChartTone tone="infra">`, which
  gives medians, trends, sparklines and the heatmap the infrastructure teal (`--glodrik-chart-infra*`). Results keep
  their own colours everywhere.
- Use `MetricCard` for dashboard figures (Overview and the Statistics tabs): title, value, a visualization beside it
  (`Sparkline` of the trend, or a `ShareBar`), a `note` and the comparison with the period before (`compare`, toned
  good or bad where better is clear). Pages whose figures change on their own (Overview, Projects) refresh with
  `LiveUpdates` at the top right of the page: every 15 s (2 s while syncs run), not while the tab is hidden, and
  it can be paused. No "As of …" times with a refresh button.
  Use `useLiveRefresh` to share the polling behaviour across Overview, Projects and project details.
  Use `OutcomeCard` and `DurationCard` for individual daily charts, `ActivityCharts` for the paired job
  charts, and `ShareSummary` for a proportion bar
  with a total and legend. Use `glodrik-summary-table` with a compact PatternFly table for dashboard summaries.
- A chart above a list counts what the list's search and filters leave, its status filter too, so a search from
  the search dialog doesn't show figures for everything. A filter's own choices keep their counts without it, and a
  legend keeps its items at 0, so another can be chosen. Activity charts take the list's object ids (`ActivityCard`
  `only`, the API's `by_project`) and add them up in the browser: one request, whatever the filters.
  The Jobs lists' charts (`JobRunsTab`, every scope) come from `GET /job-runs/activity` with the list's query, syncs
  and jobs alike, never from the Statistics endpoint (playbook jobs only); their subtitle says what they count.
- A legend whose items filter the list below (`Legend` with `onSelect`) is the filter's shortcut, not a second
  filter: it sets the same state as the toolbar's filter, which shows it as a removable label. No other chart library, no embedded
  dashboards (Grafana was removed for exactly this).
- Colours come from the theme (`useChartTokens`): statuses with `statusColors`, other categories with `categorical`.
- Data comes from Glodrik's API, with its permission checks. Clicking a bar navigates to the matching list
  (job runs filtered by day and status); a click elsewhere in a day's column opens that day.
- Every chart has a label (`label`) for screen readers, and the legend shows totals where they help.

### Chart colours and labels

Every chart takes its colours from `useChartTokens()` and `statusColors()`; there is no page-specific palette.
The status colours are deliberately softer than the badges' (the user found the old ones too bright). A series and
its legend swatch have the same colour. Status badges use their own tokens.

| Series or segment                                            | Token (`t.…`)                                                           | Light         | Dark      |
| ------------------------------------------------------------ | ----------------------------------------------------------------------- | ------------- | --------- |
| Successful runs, synced projects and sources                 | `--glodrik-chart-success` (`success`)                                   | `#41a354`     | `#65b76b` |
| Failed runs and syncs                                        | `--glodrik-chart-failure` (`danger`)                                    | `#dc5b62`     | `#db777c` |
| Jobs that couldn't run (Error)                               | `--glodrik-chart-error` (`error`)                                       | `#7d1d24`     | `#c23a44` |
| Canceled runs, never synced                                  | `--glodrik-chart-neutral` (`neutral`)                                   | `#848e95`     | `#b4b9b9` |
| Local projects, static inventories                           | `--glodrik-chart-local` (`local`)                                       | `#4f5a61`     | `#7d858c` |
| Running, syncing (in progress)                               | `--glodrik-progress` (`progress`)                                       | `#c2410c`     | `#fb923c` |
| Automation content (playbooks by directory)                  | `--glodrik-kind-automation` (`blue`)                                    | `#1768ba`     | `#5aa7ff` |
| Typical run and Typical sync (the median duration)           | `--glodrik-chart-median` (`median`)                                     | `#1768ba`     | `#5aa7ff` |
| A metric's trend (sparklines), the activity heatmap          | `--glodrik-chart-trend`, `--glodrik-chart-heatmap` (`trend`, `heatmap`) | `#1768ba`     | `#5aa7ff` |
| 95% finish within (the 95th percentile)                      | `--glodrik-chart-p95` (`p95`)                                           | `#127a7a`     | `#4fc1c1` |
| Ansible's ok, changed, failed, unreachable, skipped, ignored | `--glodrik-result-*` (`result.…`, in `statusColors`)                    | see colors.md |           |
| Audit log categories                                         | `--glodrik-audit-*` (`audit.…`)                                         | see colors.md |           |

Labels in legends and filters are capitalised (Successful, Failed, Canceled, Synced, Never synced, Local); a project
or source that never synced is "Never synced" everywhere. Durations are "Typical run" (median) and "95% finish
within" (95th percentile), never the statistical terms. Host results from Ansible (ok, changed, …) keep Ansible's
lowercase words.

## Dialogs and confirmations

- **The blueprint is "Sync all"** (`SyncAllModal`, since 2026-11-27): the title says what it's about once (with a
  count chip where it lists things), the buttons sit at the right, Cancel (secondary) then the action (primary, with
  its icon). Other dialogs follow it as they're redone. The body starts below the close button (app.css).
- Cancelling runs is `CancelJobsModal` everywhere (a job's page, a row, the selected): the runs as the bordered
  list with their status, "Keep running" beside "Cancel job(s)".
- Redone after it: the Templates tree's dialogs (`FolderModals.tsx`: New folder, Rename folder, Move folder or
  template, Delete folder or template, the folder or templates as the bordered list, buttons naming the object:
  "Create folder", "Move template", "Delete templates").
- `SurveyWizard` uses the standard modal header and its single close button. The steps sit in a panel inside
  the modal body, with the actions aligned to the right. The preview's review ends with Done.

- Things that can't be undone ask first with `ConfirmModal` (laid out like the blueprint, the action in red): the
  button names the action ("Delete project", "Remove access"), the dialog stays open with the API's error if it
  fails. Redone ones ("Delete project", since 2026-11-28) ask "Delete project?" and show the object, and what's in
  its way, as the bordered `.glodrik-dialog-list`; older ones still name the object in the title. The one object
  a dialog is about is always `DialogObject` (ConfirmModal.tsx: icon, name, a muted detail, a chip); only lists of
  several things (runs to cancel, Used by, users to add) write the list themselves.
- Errors from the API show as an inline `Alert` where the action happened.

## Secrets and permissions

- **Installation-wide settings** are on the settings page (`pages/Settings.tsx`, the sidebar's Settings, system admins
  only; docs: design/settings.md): a new one gets a `FIELDS` entry in the API's `settings.py` (its variable, kind,
  default, bounds) and a field here; one the environment sets is shown locked with "Set by GLODRIK_X in the
  environment". Per-machine and bootstrap settings stay environment only, never on a page.

- Secrets are never shown or sent back. Fields say "set" / "not set", the audit log "set" or "changed". The one
  exception is a webhook secret, shown once when it's made.
- **A stored secret in a form is locked** (`SecretInput`, since 2026-12-01, as AAP does): a disabled field reading
  ENCRYPTED with a key button ("Replace") beside it; unlocked, it's an empty field with an arrow back ("Keep the
  stored one") that locks it again and drops what was typed. An optional secret unlocked and left empty is removed on
  saving ("Removed when saved."). Credentials' secrets, an environment credential's entries, a notifier's webhook URL.
- The UI offers only what the user may do (`can(obj, "edit")` and friends, from `access` on every object).
- **References:** a picker for a credential, gateway, inventory, project, execution environment or notifier offers only
  what the user may use (`can(x, "use")`) and the edited object's owner may refer to (`usableBy(x, ownerTeam)`: the
  organization's, its team's, and what's shared with its team; the organization's own objects only the
  organization's). What's set now stays choosable. The API enforces the same (references.py).
- An object's history is readable by everyone who can view the object.
- No direct links to infrastructure tools (Grafana is gone; nothing replaces those links).

## Checking a change

```
npx --no-install biome ci .   # lint and format, as CI runs it
npm test                      # vitest
npm run build                 # tsc --noEmit and the production build
```

Not `npx tsc -b`: it writes `.js` files next to the sources, and Vite then serves those instead.

A change in behaviour comes with its tests and its docs, in the same change:

- Logic (what a link leads to, ordering, merging, parsing) lives in a plain module in `src/*.ts`, not in a
  component, and gets a vitest next to it (`search.ts` and `search.test.ts`).
- Anything a user can click or type gets a step in a UI test file (`../tests/system/test_ui*.py`).
- The feature's design doc in the docs repo (`design/…`, named at the top of the component) says what the UI does
  now. An `AGENTS.md` bullet isn't a replacement for it. The system tests in
  `../tests/system/test_ui*.py` drive the built container with Playwright; run them for anything a user
  clicks. Look at the result in a browser, in both themes, next to an existing page with the same pattern.
