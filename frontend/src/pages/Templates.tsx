// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The templates page (mockups of 2026-11-24): the health of the templates in the chosen place and their runs of the
// last 7 days, the tree of teams and folders (src/components/FolderTree.tsx), and the list of every template in
// the place, subfolders included unless switched off. The place, search, status filter and that switch are in
// the URL: ?team= or ?folder=, ?q=, ?status=, ?sub=0. With teams hidden (src/teamsShown.ts) the root is also
// every team's top level: without subfolders it shows only what's in no folder.

import {
  Alert,
  Breadcrumb,
  BreadcrumbItem,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  SearchInput,
  Switch,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SearchIcon from "@patternfly/react-icons/dist/esm/icons/search-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import { api, can, FINISHED, type Folder, type Template } from "../api";
import { ChartCard, Legend, ShareBar, useChartTokens } from "../charts";
import { ActivityCard } from "../components/ActivityCard";
import { CreateFirst } from "../components/CreateFirst";
import { FilterSelect } from "../components/FilterSelect";
import {
  FolderTree,
  ShowFoldersButton,
  TreeDivider,
  useTreeHidden,
  useTreeWidth,
} from "../components/FolderTree";
import { formatAgo, formatTime } from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { NotificationsModal } from "../components/NotificationsCard";
import { AccessModal } from "../components/Permissions";
import { RowActions } from "../components/RowActions";
import { RowMenu, type RowMenuItem } from "../components/RowMenu";
import { StatusLabel } from "../components/StatusLabel";
import { useLaunch } from "../components/SurveyWizard";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { KIND_ICONS, toneClass, tonedIcon } from "../kindIcons";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";
import { useTeamsShown } from "../teamsShown";
import { inPlace, placeCounts, placeLabel, TEAM, TOP } from "../tree";
import { CopyTemplateModal, DeleteModal, FolderModal, MoveModal } from "./FolderModals";
import { JOBS_LIVE_MS } from "./JobRuns";

const TemplateIcon = KIND_ICONS.template;

/** A template's last job, as the outcome bar and the status filter group it. */
type Health = "successful" | "failed" | "error" | "running" | "canceled" | "never";
const HEALTH: { key: Health; label: string }[] = [
  { key: "successful", label: "Successful" },
  { key: "failed", label: "Failed" },
  { key: "error", label: "Error" },
  { key: "running", label: "Running" },
  { key: "canceled", label: "Canceled" },
  { key: "never", label: "Never run" },
];
function health(t: Template): Health {
  const s = t.last_job?.status;
  if (!s) return "never";
  if (s === "successful" || s === "failed" || s === "error" || s === "canceled") return s;
  return "running";
}

type Dialog =
  | { kind: "newFolder" }
  | { kind: "renameFolder" | "moveFolder" | "deleteFolder" | "folderAccess"; folder: Folder }
  | { kind: "teamAccess"; teamId: string }
  | {
      kind: "notifications";
      type: "team" | "folder";
      id: string;
      name: string;
      team: string;
      canEdit: boolean;
    }
  | { kind: "moveTemplates" | "deleteTemplates"; templates: Template[] }
  | { kind: "copyTemplate"; template: Template };

/** The latest job of each template in the place, as one bar ("Latest job outcomes": a failed run doesn't make the
 * template unhealthy); its legend filters the list. */
function HealthCard({
  rows,
  chosen,
  onChoose,
}: {
  rows: Template[];
  chosen: string[];
  onChoose: (h: Health) => void;
}) {
  const t = useChartTokens();
  const colors: Record<Health, string> = {
    successful: t.success,
    failed: t.danger,
    error: t.error,
    running: t.progress,
    canceled: t.neutral,
    never: t.neutral,
  };
  const count = (h: Health) => rows.filter((r) => health(r) === h).length;
  const parts = HEALTH.filter(
    (h) => ["successful", "failed", "never"].includes(h.key) || count(h.key) > 0,
  ).map((h) => ({ key: h.key, label: h.label, color: colors[h.key], value: count(h.key) }));
  return (
    <ChartCard title="Latest job outcomes">
      <div className="glodrik-share">
        <ShareBar
          parts={parts}
          label="Templates by their latest job"
          onPartClick={(k) => onChoose(k as Health)}
        />
        <Legend
          direction="row"
          label="Templates by their latest job: filter the list"
          selected={chosen}
          items={parts}
          onSelect={(k) => onChoose(k as Health)}
        />
      </div>
    </ChartCard>
  );
}

export function TemplatesPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const me = useContext(MeContext);
  const { current: org } = useOrg();
  const inOrg = org ? `organization=${org.id}` : "";
  const folders = useInTeam(
    useLoad(
      (s) => (org ? api.get<Folder[]>(`/folders?${inOrg}`, s) : Promise.resolve([])),
      [inOrg],
    ),
    owners,
  );
  const templates = useInTeam(
    useLoad(
      (s) => (org ? api.get<Template[]>(`/templates?${inOrg}`, s) : Promise.resolve([])),
      [inOrg],
    ),
    owners,
  );
  const allFolders = useMemo(() => folders.data ?? [], [folders.data]);
  const all = useMemo(() => templates.data ?? [], [templates.data]);
  const byId = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);
  const [hidden, setHidden] = useTreeHidden();
  const [treeWidth, setTreeWidth] = useTreeWidth();
  const showTeams = useTeamsShown();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  // The place: a folder, a team, or everything.
  const folder = params.get("folder") ? (byId.get(params.get("folder")!) ?? null) : null;
  const teamId = folder?.team_id ?? params.get("team");
  const place = folder ? folder.id : teamId ? TEAM + teamId : TOP;
  const sub = params.get("sub") !== "0";
  /** The root with everything in it. Without subfolders it's only what's at the top: with teams shown nothing (every
   * template belongs to a team), without them the teams' top levels. */
  const everything = place === TOP && sub;
  const nothing = place === TOP && !sub && showTeams;
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  const status = params.getAll("status");
  /** Changes the URL's state; a new place clears the search and the selection. */
  function update(changes: Record<string, string | string[] | null>) {
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        for (const [k, v] of Object.entries(changes)) {
          next.delete(k);
          for (const x of v === null ? [] : Array.isArray(v) ? v : [v]) next.append(k, x);
        }
        return next;
      },
      { replace: true },
    );
  }
  /** Opens a place, keeping the status filter and the subfolder switch. */
  const go = (p: string) => {
    setSearch("");
    setSelected(new Set());
    const next = new URLSearchParams();
    if (p.startsWith(TEAM)) next.set("team", p.slice(TEAM.length));
    else if (p !== TOP) next.set("folder", p);
    for (const st of status) next.append("status", st);
    if (!sub) next.set("sub", "0");
    setParams(next);
  };

  const counts = useMemo(() => placeCounts(all, byId), [all, byId]);
  const here = useMemo(
    () => (nothing ? [] : all.filter((t) => inPlace(t, place, byId, sub))),
    [all, place, byId, sub, nothing],
  );
  const needle = q.trim().toLowerCase();
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const shown = useMemo(
    () =>
      here.filter(
        (t) =>
          (!needle ||
            [t.name, t.playbook, t.description].some((x) => x.toLowerCase().includes(needle))) &&
          (!status.length || status.includes(health(t))),
      ),
    [here, needle, status.join()],
  );
  const where = (t: Template) =>
    placeLabel(
      owners.teamLabel(t.team_id),
      t.folder_id && byId.has(t.folder_id) ? t.folder_path : [],
      showTeams,
    );
  /** A team's top level, or the root when teams are hidden. */
  const teamPlace = (id: string) => (showTeams ? TEAM + id : TOP);
  const { sorted, th } = useSort(
    shown,
    {
      name: (t) => t.name,
      folder: where,
      playbook: (t) => t.playbook,
      last: (t) => (t.last_job ? -new Date(t.last_job.created_at).getTime() : null),
      status: (t) => HEALTH.findIndex((h) => h.key === health(t)),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, `${place}|${q}|${status.join()}|${sub}`);
  const rows = paging.shown;
  const chosen = sorted.filter((t) => selected.has(t.id));
  const toggle = (id: string, on: boolean) =>
    setSelected((s) => {
      const n = new Set(s);
      if (on) n.add(id);
      else n.delete(id);
      return n;
    });
  const allSelected = rows.length > 0 && rows.every((t) => selected.has(t.id));

  const scopeName = folder ? folder.name : teamId ? owners.teamLabel(teamId) : "All templates";
  const canCreate = folder
    ? can(folder, "edit")
    : teamId
      ? can(owners.team(teamId), "edit")
      : owners.teams.some((t) => can(t, "edit"));
  const newTemplate = canCreate
    ? () =>
        navigate(
          `/templates/new?${new URLSearchParams(
            teamId ? { team: teamId, ...(folder ? { folder: folder.id } : {}) } : {},
          )}`,
        )
    : undefined;
  const ancestors: Folder[] = [];
  for (let f = folder; f; f = f.parent_id ? (byId.get(f.parent_id) ?? null) : null)
    ancestors.unshift(f);
  const reload = () => {
    folders.reload();
    templates.reload();
    setSelected(new Set());
  };

  const launcher = useLaunch((t, message) => setLaunchError(`${t.name}: ${message}`));
  const launch = (t: Template) => {
    setLaunchError(null);
    launcher.launch(t);
  };
  const placeActions: RowMenuItem[] = folder
    ? [
        { label: "Access", onClick: () => setDialog({ kind: "folderAccess", folder }) },
        {
          label: "Notifications",
          onClick: () =>
            setDialog({
              kind: "notifications",
              type: "folder",
              id: folder.id,
              name: folder.name,
              team: folder.team_id,
              canEdit: can(folder, "edit"),
            }),
        },
        ...(can(folder, "edit")
          ? [
              { label: "Rename", onClick: () => setDialog({ kind: "renameFolder", folder }) },
              { label: "Move", onClick: () => setDialog({ kind: "moveFolder", folder }) },
              {
                label: "Delete",
                danger: true,
                onClick: () => setDialog({ kind: "deleteFolder", folder }),
              },
            ]
          : []),
      ]
    : teamId
      ? [
          { label: "Access", onClick: () => setDialog({ kind: "teamAccess", teamId }) },
          {
            label: "Notifications",
            onClick: () =>
              setDialog({
                kind: "notifications",
                type: "team",
                id: teamId,
                team: teamId,
                name: owners.teamLabel(teamId),
                canEdit: can(owners.team(teamId), "edit"),
              }),
          },
        ]
      : [];
  const editable = chosen.filter((t) => can(t, "edit"));

  useListKeys({
    table: "table.glodrik-templates",
    search: "input[aria-label='Find a template']",
    onNew: newTemplate,
    actions: {
      l: (i) => {
        const t = rows[i];
        if (t && can(t, "run")) launch(t);
      },
      e: (i) => {
        const t = rows[i];
        if (t && can(t, "edit")) navigate(`/templates/${t.id}/edit`);
      },
      x: (i) => {
        const t = rows[i];
        if (t) toggle(t.id, !selected.has(t.id));
      },
    },
    help: [
      { keys: ["l"], label: "Launch the template" },
      { keys: ["e"], label: "Edit the template" },
      { keys: ["x"], label: "Select the template" },
      ...(newTemplate ? [{ keys: ["n"], label: "New template" }] : []),
    ],
  });

  const filtered = !!(q || status.length);
  const clear = () => {
    setSearch("");
    update({ q: null, status: null });
  };
  const noTeams = owners.teams.length === 0 && !owners.error;
  const busy = all.some((t) => t.last_job && !FINISHED.includes(t.last_job.status));
  // Live updates: the list (last runs, quicker while one runs) and the activity chart with it.
  const [live, setLive] = useState(true);
  const [tick, setTick] = useState(0);
  const interval = busy ? JOBS_LIVE_MS : LIVE_REFRESH_MS;
  useLiveRefresh(live, interval, () => {
    templates.reload();
    setTick((n) => n + 1);
  });
  const activityParams: Record<string, string> = folder
    ? { folder: folder.id, recursive: String(sub) }
    : teamId
      ? { team: teamId, folder: "top", recursive: "true" }
      : {
          ...(everything ? {} : { folder: "top", recursive: "false" }),
          ...(owners.chosenTeam ? { team: owners.chosenTeam } : {}),
        };
  // A new folder at the root asks for its team (FolderModal).
  const canNewFolder = folder
    ? can(folder, "edit")
    : teamId
      ? can(owners.team(teamId), "edit")
      : owners.teams.some((t) => can(t, "edit"));

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Templates</Title>
            <p className="glodrik-muted">Organize and launch your automation.</p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates active={live} onToggle={() => setLive((on) => !on)} interval={interval} />
            {canNewFolder && (
              <Button
                variant="secondary"
                icon={<FolderIcon />}
                onClick={() => setDialog({ kind: "newFolder" })}
              >
                New folder
              </Button>
            )}
            {newTemplate && (
              <Button icon={<PlusIcon />} onClick={newTemplate}>
                New template
              </Button>
            )}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
            <HealthCard
              rows={here}
              chosen={status}
              onChoose={(h) =>
                update({
                  status: status.includes(h) ? status.filter((x) => x !== h) : [...status, h],
                })
              }
            />
            <ActivityCard
              title="Job activity"
              path="/templates/activity"
              orgId={org?.id}
              params={activityParams}
              noun="Jobs"
              refresh={tick}
              none={nothing}
            />
          </div>
        )}
      </PageSection>

      <PageSection isFilled>
        {owners.error && <Alert variant="danger" isInline title={`Teams: ${owners.error}`} />}
        {(folders.error || templates.error) && (
          <Alert variant="danger" isInline title={folders.error ?? templates.error} />
        )}
        {launchError && (
          <Alert
            variant="danger"
            isInline
            title={`Launch failed: ${launchError}`}
            className="pf-v6-u-mb-sm"
          />
        )}
        {noTeams ? (
          me?.is_admin ? (
            <EmptyState titleText="No teams yet" headingLevel="h2" icon={tonedIcon("team")}>
              <EmptyStateBody>
                Templates belong to teams. Create one on the Organization page.
              </EmptyStateBody>
            </EmptyState>
          ) : (
            <EmptyState titleText="No access yet" headingLevel="h2" icon={tonedIcon("team")}>
              <EmptyStateBody>
                You don't have access to any team yet. Ask an admin of your organization or team.
              </EmptyStateBody>
            </EmptyState>
          )
        ) : (
          <>
            {/* One explorer panel (mockup of 2026-11-28): the folders, a divider that sets their width, the list. */}
            <div
              className={`glodrik-panel glodrik-explorer${hidden ? " glodrik-explorer-wide" : ""}`}
              style={{ "--glodrik-tree-width": `${treeWidth}px` } as React.CSSProperties}
            >
              {!hidden && (
                <>
                  <FolderTree
                    rootLabel="All templates"
                    folders={allFolders}
                    counts={counts}
                    selected={place}
                    onSelect={go}
                    framed={false}
                    teams={owners.listTeams.map((t) => ({
                      id: t.id,
                      label: owners.teamLabel(t.id),
                    }))}
                    onHide={() => setHidden(true)}
                  />
                  <TreeDivider width={treeWidth} onWidth={setTreeWidth} />
                </>
              )}
              <div className="glodrik-explorer-main">
                {place !== TOP && (
                  <div className="glodrik-explorer-head">
                    <Breadcrumb>
                      <BreadcrumbItem
                        to="#"
                        onClick={(e) => {
                          e.preventDefault();
                          go(TOP);
                        }}
                      >
                        All templates
                      </BreadcrumbItem>
                      {teamId && (showTeams || !folder) && (
                        <BreadcrumbItem
                          to="#"
                          isActive={!folder}
                          onClick={(e) => {
                            e.preventDefault();
                            go(TEAM + teamId);
                          }}
                        >
                          {owners.teamLabel(teamId)}
                        </BreadcrumbItem>
                      )}
                      {ancestors.map((f) => (
                        <BreadcrumbItem
                          key={f.id}
                          to="#"
                          isActive={f.id === folder?.id}
                          onClick={(e) => {
                            e.preventDefault();
                            go(f.id);
                          }}
                        >
                          {f.name}
                        </BreadcrumbItem>
                      ))}
                    </Breadcrumb>
                    <RowMenu name={scopeName} items={placeActions} />
                  </div>
                )}
                <Toolbar clearAllFilters={clear}>
                  <ToolbarContent>
                    {hidden && (
                      <ToolbarItem>
                        <ShowFoldersButton onShow={() => setHidden(false)} />
                      </ToolbarItem>
                    )}
                    <ToolbarItem>
                      <SearchInput
                        aria-label="Find a template"
                        placeholder="Find a template…"
                        value={search}
                        onChange={(_e, v) => {
                          setSearch(v);
                          update({ q: v || null });
                        }}
                        onClear={() => {
                          setSearch("");
                          update({ q: null });
                        }}
                      />
                    </ToolbarItem>
                    <ToolbarGroup variant="filter-group">
                      <FilterSelect
                        category="Status"
                        chosen={status}
                        onChange={(v) => update({ status: v })}
                        options={HEALTH.map((h) => ({ value: h.key, label: h.label }))}
                      />
                    </ToolbarGroup>
                    {chosen.length > 0 && (
                      <ToolbarGroup>
                        <ToolbarItem>
                          <Button
                            variant="secondary"
                            isDisabled={editable.length !== chosen.length}
                            onClick={() => setDialog({ kind: "moveTemplates", templates: chosen })}
                          >
                            Move {chosen.length}
                          </Button>
                        </ToolbarItem>
                        <ToolbarItem>
                          <Button
                            variant="secondary"
                            isDanger
                            isDisabled={
                              editable.length !== chosen.length || chosen.some((t) => t.built_in)
                            }
                            onClick={() =>
                              setDialog({ kind: "deleteTemplates", templates: chosen })
                            }
                          >
                            Delete {chosen.length}
                          </Button>
                        </ToolbarItem>
                      </ToolbarGroup>
                    )}
                    <ToolbarItem align={{ default: "alignEnd" }}>
                      <Switch
                        id="templates-sub"
                        label="Include subfolders"
                        isChecked={sub}
                        onChange={(_e, on) => {
                          setSelected(new Set());
                          update({ sub: on ? null : "0" });
                        }}
                      />
                    </ToolbarItem>
                  </ToolbarContent>
                </Toolbar>
                {templates.data && !shown.length ? (
                  <EmptyState
                    titleText={
                      filtered
                        ? "No template matches"
                        : everything
                          ? "No templates yet"
                          : "No templates here"
                    }
                    headingLevel="h3"
                    variant="sm"
                    icon={filtered ? SearchIcon : FolderIcon}
                  >
                    {!filtered && everything && newTemplate ? (
                      <CreateFirst what="template" />
                    ) : (
                      <EmptyStateBody>
                        {filtered ? (
                          <Button variant="link" isInline onClick={clear}>
                            Clear the filters
                          </Button>
                        ) : nothing ? (
                          "Templates belong to teams: include subfolders to see them."
                        ) : newTemplate ? (
                          "Create a template here, or move templates here."
                        ) : (
                          "Nothing here you can see."
                        )}
                      </EmptyStateBody>
                    )}
                  </EmptyState>
                ) : (
                  <div className="glodrik-scroll-x">
                    <Table aria-label="Templates" className="glodrik-templates glodrik-fixed-table">
                      <Thead>
                        <Tr>
                          <Th
                            select={{
                              isSelected: allSelected,
                              onSelect: (_e, on) =>
                                setSelected(on ? new Set(rows.map((t) => t.id)) : new Set()),
                            }}
                            aria-label="Select all on this page"
                            className="glodrik-col-select"
                          />
                          <Th sort={th("name")} modifier="truncate">
                            Template
                          </Th>
                          <Th sort={th("folder")} className="glodrik-col-folder">
                            Folder
                          </Th>
                          <Th sort={th("playbook")} className="glodrik-col-playbook">
                            Playbook
                          </Th>
                          <Th sort={th("last")} className="glodrik-col-last-run">
                            Last run
                          </Th>
                          <Th screenReaderText="Actions" className="glodrik-col-actions" />
                        </Tr>
                      </Thead>
                      <Tbody>
                        {rows.map((t, i) => (
                          <Tr key={t.id}>
                            <Td
                              select={{
                                rowIndex: i,
                                isSelected: selected.has(t.id),
                                onSelect: (_e, on) => toggle(t.id, on),
                              }}
                            />
                            <Td dataLabel="Template">
                              <span className="glodrik-template-name">
                                <TemplateIcon className={toneClass("automation")} aria-hidden />
                                <Link
                                  to={`/templates/${t.id}`}
                                  className="glodrik-name-link glodrik-ellipsis"
                                  title={t.name}
                                >
                                  {t.name}
                                </Link>
                              </span>
                              {t.description && (
                                <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                                  {t.description}
                                </div>
                              )}
                            </Td>
                            <Td dataLabel="Folder">
                              <button
                                type="button"
                                className="glodrik-folder-link glodrik-ellipsis"
                                title={where(t)}
                                onClick={() =>
                                  go(
                                    t.folder_id && byId.has(t.folder_id)
                                      ? t.folder_id
                                      : teamPlace(t.team_id),
                                  )
                                }
                              >
                                {where(t)}
                              </button>
                            </Td>
                            <Td dataLabel="Playbook">
                              <div className="glodrik-ellipsis" title={t.playbook}>
                                {t.playbook}
                                {t.branch && <> @ {t.branch}</>}
                              </div>
                            </Td>
                            <Td dataLabel="Last run" modifier="nowrap">
                              {t.last_job ? (
                                <>
                                  <StatusLabel
                                    status={t.last_job.status}
                                    onClick={() => navigate(`/jobs/${t.last_job!.id}`)}
                                  />
                                  <div className="glodrik-muted">
                                    <Tooltip
                                      content={`Started ${formatTime(t.last_job.created_at)}`}
                                    >
                                      <span tabIndex={0}>{formatAgo(t.last_job.created_at)}</span>
                                    </Tooltip>
                                  </div>
                                </>
                              ) : (
                                <span className="glodrik-badge glodrik-badge-neutral">
                                  Never run
                                </span>
                              )}
                            </Td>
                            <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                              <RowActions
                                name={t.name}
                                main={
                                  can(t, "run") && {
                                    label: "Launch",
                                    icon: <PlayIcon />,
                                    onClick: () => launch(t),
                                  }
                                }
                                edit={can(t, "edit") && `/templates/${t.id}/edit`}
                                more={[
                                  can(t, "edit") &&
                                    !t.built_in && {
                                      label: "Copy",
                                      onClick: () =>
                                        setDialog({ kind: "copyTemplate", template: t }),
                                    },
                                ]}
                                remove={
                                  can(t, "edit") &&
                                  (t.built_in
                                    ? { disabled: "Pre-defined templates can't be deleted" }
                                    : () => setDialog({ kind: "deleteTemplates", templates: [t] }))
                                }
                              />
                            </Td>
                          </Tr>
                        ))}
                      </Tbody>
                    </Table>
                  </div>
                )}
              </div>
            </div>
            {shown.length > 0 && <TableFooter {...paging.footer} />}
          </>
        )}
      </PageSection>

      {dialog?.kind === "newFolder" && (
        <FolderModal
          parent={folder}
          teamId={teamId}
          owners={owners}
          onClose={() => setDialog(null)}
          onDone={reload}
        />
      )}
      {dialog?.kind === "renameFolder" && (
        <FolderModal
          folder={dialog.folder}
          owners={owners}
          onClose={() => setDialog(null)}
          onDone={reload}
        />
      )}
      {dialog?.kind === "moveFolder" && (
        <MoveModal
          what={{ folder: dialog.folder }}
          folders={allFolders}
          owners={owners}
          onClose={() => setDialog(null)}
          onDone={reload}
        />
      )}
      {dialog?.kind === "deleteFolder" && (
        <DeleteModal
          folder={dialog.folder}
          onClose={() => setDialog(null)}
          onDone={() => {
            go(dialog.folder.parent_id ?? teamPlace(dialog.folder.team_id));
            reload();
          }}
        />
      )}
      {dialog?.kind === "copyTemplate" && (
        <CopyTemplateModal
          template={dialog.template}
          folders={allFolders}
          owners={owners}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "moveTemplates" && (
        <MoveModal
          what={{ templates: dialog.templates }}
          folders={allFolders}
          owners={owners}
          onClose={() => setDialog(null)}
          onDone={reload}
        />
      )}
      {launcher.dialog}
      {dialog?.kind === "deleteTemplates" && (
        <DeleteModal templates={dialog.templates} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "notifications" && org && (
        <NotificationsModal
          scope={{ type: dialog.type, id: dialog.id }}
          name={dialog.name}
          organizationId={org.id}
          ownerTeam={dialog.team}
          canEdit={dialog.canEdit}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog?.kind === "teamAccess" && org && (
        <AccessModal
          onClose={() => setDialog(null)}
          scope={{
            type: "team",
            id: dialog.teamId,
            name: owners.teamLabel(dialog.teamId),
            organizationId: org.id,
            canAdmin: can(owners.team(dialog.teamId), "admin"),
          }}
        />
      )}
      {dialog?.kind === "folderAccess" && org && (
        <AccessModal
          onClose={() => setDialog(null)}
          scope={{
            type: "folder",
            id: dialog.folder.id,
            name: placeLabel(
              owners.teamLabel(dialog.folder.team_id),
              dialog.folder.path,
              showTeams,
            ),
            organizationId: org.id,
            canAdmin: can(dialog.folder, "admin"),
          }}
        />
      )}
    </>
  );
}
