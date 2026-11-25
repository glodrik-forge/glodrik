// The templates page (mockups of 2026-11-24): the health of the templates in the chosen place and their runs of the
// last 7 days, the tree of teams and folders (src/components/FolderTree.tsx), and the list of every template in
// the place, subfolders included unless switched off. The place, search, status filter and that switch are in
// the URL: ?team= or ?folder=, ?q=, ?status=, ?sub=0. With teams hidden (src/teamsShown.ts) the root is also
// every team's top level: without subfolders it shows only what's in no folder.
import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, EmptyState, EmptyStateBody, Flex, PageSection, SearchInput, Switch, Title,
  Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SearchIcon from "@patternfly/react-icons/dist/esm/icons/search-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, can, FINISHED, type Folder, type Named, type Template } from "../api";
import { ChartCard, Legend, ShareBar, useChartTokens } from "../charts";
import { AccessModal } from "../components/Access";
import { ActivityCard } from "../components/ActivityCard";
import { ConfirmModal } from "../components/ConfirmModal";
import { useLaunch } from "../components/SurveyWizard";
import { NotificationsModal } from "../components/NotificationsCard";
import { FilterSelect } from "../components/FilterSelect";
import { FolderTree, ShowFoldersButton, useTreeHidden } from "../components/FolderTree";
import { RowMenu, type RowMenuItem } from "../components/RowMenu";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatAgo, formatTime } from "../components/format";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { useTeamsShown } from "../teamsShown";
import { inPlace, placeCounts, placeLabel, TEAM, TOP } from "../tree";
import { DeleteModal, FolderModal, MoveModal } from "./FolderModals";

/** A template's last job, as the health bar and the status filter group it. */
type Health = "successful" | "failed" | "running" | "canceled" | "never";
const HEALTH: { key: Health; label: string }[] = [
  { key: "successful", label: "successful" }, { key: "failed", label: "failed" }, { key: "running", label: "running" },
  { key: "canceled", label: "canceled" }, { key: "never", label: "never run" },
];
function health(t: Template): Health {
  const s = t.last_job?.status;
  if (!s) return "never";
  if (s === "successful" || s === "canceled") return s;
  if (s === "failed" || s === "error") return "failed";
  return "running";
}

type Dialog =
  | { kind: "newFolder" }
  | { kind: "renameFolder" | "moveFolder" | "deleteFolder" | "folderAccess"; folder: Folder }
  | { kind: "teamAccess"; teamId: string }
  | { kind: "notifications"; type: "team" | "folder"; id: string; name: string; canEdit: boolean }
  | { kind: "moveTemplates" | "deleteTemplates"; templates: Template[] }
  | { kind: "templateAccess"; template: Template };

/** The latest job of each template in the place, as one bar; its legend filters the list. */
function HealthCard({ rows, scope, chosen, onChoose }: {
  rows: Template[]; scope: string; chosen: string[]; onChoose: (h: Health) => void;
}) {
  const t = useChartTokens();
  const colors: Record<Health, string> = { successful: t.success, failed: t.danger, running: t.info, canceled: t.warning, never: t.neutral };
  const count = (h: Health) => rows.filter((r) => health(r) === h).length;
  const parts = HEALTH.filter((h) => ["successful", "failed", "never"].includes(h.key) || count(h.key) > 0)
    .map((h) => ({ key: h.key, label: h.label, color: colors[h.key], value: count(h.key) }));
  return (
    <ChartCard title="Template health" subtitle={<>Latest job outcome · {scope}</>}>
      <div className="glodrik-share">
        <ShareBar parts={parts} label="Templates by their latest job" onPartClick={(k) => onChoose(k as Health)} />
        <Legend direction="row" label="Templates by their latest job: filter the list" selected={chosen}
          items={parts} onSelect={(k) => onChoose(k as Health)} />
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
  const folders = useLoad((s) => (org ? api.get<Folder[]>(`/folders?${inOrg}`, s) : Promise.resolve([])), [inOrg]);
  const templates = useLoad((s) => (org ? api.get<Template[]>(`/templates?${inOrg}`, s) : Promise.resolve([])), [inOrg]);
  const inventories = useLoad((s) => (org ? api.get<Named[]>(`/inventories?${inOrg}`, s) : Promise.resolve([])), [inOrg]);
  const inventoryNames = useMemo(() => new Map((inventories.data ?? []).map((x) => [x.id, x.name])), [inventories.data]);
  const allFolders = useMemo(() => folders.data ?? [], [folders.data]);
  const all = useMemo(() => templates.data ?? [], [templates.data]);
  const byId = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);
  const [hidden, setHidden] = useTreeHidden();
  const showTeams = useTeamsShown();
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const [selected, setSelected] = useState<Set<string>>(new Set());

  // The place: a folder, a team, or everything.
  const folder = params.get("folder") ? byId.get(params.get("folder")!) ?? null : null;
  const teamId = folder?.team_id ?? params.get("team");
  const place = folder ? folder.id : teamId ? TEAM + teamId : TOP;
  const sub = params.get("sub") !== "0";
  /** The root with everything in it; without teams and subfolders it's only the teams' top levels. */
  const everything = place === TOP && (showTeams || sub);
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  const status = params.getAll("status");
  /** Changes the URL's state; a new place clears the search and the selection. */
  function update(changes: Record<string, string | string[] | null>) {
    setParams((old) => {
      const next = new URLSearchParams(old);
      for (const [k, v] of Object.entries(changes)) {
        next.delete(k);
        for (const x of v === null ? [] : Array.isArray(v) ? v : [v]) next.append(k, x);
      }
      return next;
    }, { replace: true });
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
  const here = useMemo(() => all.filter((t) => inPlace(t, place, byId, sub || everything)), [all, place, byId, sub, everything]);
  const ownHere = place === TOP && showTeams ? here.length : all.filter((t) => inPlace(t, place, byId, false)).length;
  const needle = q.trim().toLowerCase();
  const shown = useMemo(() => here.filter((t) => (!needle || [t.name, t.playbook, t.description].some((x) => x.toLowerCase().includes(needle)))
    && (!status.length || status.includes(health(t)))), [here, needle, status.join()]); // eslint-disable-line react-hooks/exhaustive-deps
  const where = (t: Template) => placeLabel(owners.teamLabel(t.team_id), t.folder_id && byId.has(t.folder_id) ? t.folder_path : [], showTeams);
  /** A team's top level, or the root when teams are hidden. */
  const teamPlace = (id: string) => (showTeams ? TEAM + id : TOP);
  const { sorted, th } = useSort(shown, {
    name: (t) => t.name, folder: where, playbook: (t) => t.playbook,
    last: (t) => (t.last_job ? -new Date(t.last_job.created_at).getTime() : null),
  }, { key: "name", dir: "asc" });
  const paging = usePaging(sorted, `${place}|${q}|${status.join()}|${sub}`);
  const rows = paging.shown;
  const chosen = sorted.filter((t) => selected.has(t.id));
  const toggle = (id: string, on: boolean) => setSelected((s) => { const n = new Set(s); if (on) n.add(id); else n.delete(id); return n; });
  const allSelected = rows.length > 0 && rows.every((t) => selected.has(t.id));

  const scopeName = folder ? folder.name : teamId ? owners.teamLabel(teamId) : "All templates";
  const scopeLabel = folder ? `${folder.name}${sub ? " and subfolders" : ""}` : teamId ? owners.teamLabel(teamId)
    : everything ? `all ${all.length} templates` : "top level";
  const canCreate = folder ? can(folder, "edit") : teamId ? can(owners.team(teamId), "edit") : owners.teams.some((t) => can(t, "edit"));
  const newTemplate = canCreate ? () => navigate(`/templates/new?${new URLSearchParams(
    teamId ? { team: teamId, ...(folder ? { folder: folder.id } : {}) } : {})}`) : undefined;
  const ancestors: Folder[] = [];
  for (let f = folder; f; f = f.parent_id ? byId.get(f.parent_id) ?? null : null) ancestors.unshift(f);
  const scopeNames: Record<string, string> = {
    ...(org ? { [org.id]: org.name } : {}),
    ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])),
    ...Object.fromEntries(allFolders.map((f) => [f.id, f.path.join(" / ")])),
  };
  const reload = () => { folders.reload(); templates.reload(); setSelected(new Set()); };

  const launcher = useLaunch((t, message) => setLaunchError(`${t.name}: ${message}`));
  const launch = (t: Template) => { setLaunchError(null); launcher.launch(t); };
  const templateActions = (t: Template): RowMenuItem[] => [
    ...(can(t, "edit") ? [
      { label: "Edit", onClick: () => navigate(`/templates/${t.id}/edit`) },
      { label: "Move", onClick: () => setDialog({ kind: "moveTemplates", templates: [t] }) },
    ] : []),
    { label: "Access", onClick: () => setDialog({ kind: "templateAccess", template: t }) },
    ...(can(t, "edit") ? [{ label: "Delete", danger: true, onClick: () => setDialog({ kind: "deleteTemplates", templates: [t] }) }] : []),
  ];
  const placeActions: RowMenuItem[] = folder ? [
    { label: "Access", onClick: () => setDialog({ kind: "folderAccess", folder }) },
    { label: "Notifications", onClick: () => setDialog({ kind: "notifications", type: "folder", id: folder.id, name: folder.name, canEdit: can(folder, "edit") }) },
    ...(can(folder, "edit") ? [
      { label: "Rename", onClick: () => setDialog({ kind: "renameFolder", folder }) },
      { label: "Move", onClick: () => setDialog({ kind: "moveFolder", folder }) },
      { label: "Delete", danger: true, onClick: () => setDialog({ kind: "deleteFolder", folder }) },
    ] : []),
  ] : teamId ? [
    { label: "Access", onClick: () => setDialog({ kind: "teamAccess", teamId }) },
    { label: "Notifications", onClick: () => setDialog({ kind: "notifications", type: "team", id: teamId, name: owners.teamLabel(teamId),
      canEdit: can(owners.team(teamId), "edit") }) },
  ] : [];
  const editable = chosen.filter((t) => can(t, "edit"));

  const keysHelp = useListKeys({
    table: "table.glodrik-templates", search: "input[aria-label='Search templates']", onNew: newTemplate,
    actions: {
      l: (i) => { const t = rows[i]; if (t && can(t, "run")) launch(t); },
      e: (i) => { const t = rows[i]; if (t && can(t, "edit")) navigate(`/templates/${t.id}/edit`); },
      x: (i) => { const t = rows[i]; if (t) toggle(t.id, !selected.has(t.id)); },
    },
    help: [{ keys: ["l"], label: "Launch the template" }, { keys: ["e"], label: "Edit the template" },
      { keys: ["x"], label: "Select the template" }, ...(newTemplate ? [{ keys: ["n"], label: "New template" }] : [])],
  });

  const filtered = !!(q || status.length);
  const clear = () => { setSearch(""); update({ q: null, status: null }); };
  const noTeams = owners.teams.length === 0 && !owners.error;
  const busy = all.some((t) => t.last_job && !FINISHED.includes(t.last_job.status));
  const activityParams: Record<string, string> = folder ? { folder: folder.id, recursive: String(sub) }
    : teamId ? { team: teamId, folder: "top", recursive: "true" } : everything ? {} : { folder: "top", recursive: "false" };
  // A new folder at the root asks for its team (FolderModal).
  const canNewFolder = folder ? can(folder, "edit") : teamId ? can(owners.team(teamId), "edit") : owners.teams.some((t) => can(t, "edit"));

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h1">Templates</Title>
            <p className="glodrik-muted">Organize and launch your automation.</p>
          </div>
          <Flex gap={{ default: "gapSm" }}>
            {canNewFolder && (
              <Button variant="secondary" icon={<FolderIcon />} onClick={() => setDialog({ kind: "newFolder" })}>New folder</Button>
            )}
            {newTemplate && <Button icon={<PlusIcon />} onClick={newTemplate}>New template</Button>}
          </Flex>
        </Flex>
        {all.length > 0 && (
          <div className="glodrik-stats-row glodrik-stats-row-two">
            <HealthCard rows={here} scope={scopeLabel} chosen={status}
              onChoose={(h) => update({ status: status.includes(h) ? status.filter((x) => x !== h) : [...status, h] })} />
            <ActivityCard title="Run activity" subtitle={<>{everything ? "" : `${scopeLabel} · `}Last 7 days</>}
              path="/templates/activity" orgId={org?.id} params={activityParams} noun="Jobs" refresh={busy} />
          </div>
        )}
      </PageSection>

      <PageSection isFilled>
        {owners.error && <Alert variant="danger" isInline title={`Teams: ${owners.error}`} />}
        {(folders.error || templates.error) && <Alert variant="danger" isInline title={folders.error ?? templates.error} />}
        {launchError && <Alert variant="danger" isInline title={`Launch failed: ${launchError}`} className="pf-v6-u-mb-sm" />}
        {noTeams ? (
          me?.is_admin ? (
            <EmptyState titleText="No teams yet" headingLevel="h2" icon={UsersIcon}>
              <EmptyStateBody>Templates belong to teams. Create one on the Organization page.</EmptyStateBody>
            </EmptyState>
          ) : (
            <EmptyState titleText="No access yet" headingLevel="h2" icon={UsersIcon}>
              <EmptyStateBody>You don't have access to any team yet. Ask an admin of your organization or team.</EmptyStateBody>
            </EmptyState>
          )
        ) : (
          <div className={hidden ? "glodrik-browse glodrik-browse-wide" : "glodrik-browse"}>
            {!hidden && (
              <FolderTree rootLabel="All templates" folders={allFolders} counts={counts} selected={place} onSelect={go}
                teams={owners.teams.map((t) => ({ id: t.id, label: owners.teamLabel(t.id) }))} onHide={() => setHidden(true)} />
            )}
            <div className="glodrik-browse-main">
              <div className="glodrik-panel">
                <div className="glodrik-browse-head">
                  {hidden && <ShowFoldersButton onShow={() => setHidden(false)} />}
                  {place !== TOP && (
                    <Breadcrumb>
                      <BreadcrumbItem to="#" onClick={(e) => { e.preventDefault(); go(TOP); }}>All templates</BreadcrumbItem>
                      {teamId && (showTeams || !folder) && (
                        <BreadcrumbItem to="#" isActive={!folder} onClick={(e) => { e.preventDefault(); go(TEAM + teamId); }}>
                          {owners.teamLabel(teamId)}
                        </BreadcrumbItem>
                      )}
                      {ancestors.map((f) => (
                        <BreadcrumbItem key={f.id} to="#" isActive={f.id === folder?.id} onClick={(e) => { e.preventDefault(); go(f.id); }}>
                          {f.name}
                        </BreadcrumbItem>
                      ))}
                    </Breadcrumb>
                  )}
                  <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapSm" }}>
                    <Title headingLevel="h2" size="xl">{scopeName}</Title>
                    <span className="glodrik-count-chip">{here.length} template{here.length === 1 ? "" : "s"}</span>
                    <RowMenu name={scopeName} items={placeActions} />
                  </Flex>
                  <p className="glodrik-muted glodrik-small">
                    {place === TOP && showTeams ? "Across all teams and folders."
                      : place === TOP ? (sub ? `${ownHere} at the top level · ${here.length - ownHere} in folders` : "Only the top level, without folders.")
                      : sub ? `${ownHere} in this ${folder ? "folder" : "team's top level"} · ${here.length - ownHere} in subfolders`
                        : `Only this ${folder ? "folder" : "team's top level"}, without subfolders.`}
                  </p>
                </div>
                <Toolbar clearAllFilters={clear}>
                  <ToolbarContent>
                    <ToolbarItem>
                      <SearchInput aria-label="Search templates" placeholder={everything ? "Search templates…" : `Search in ${scopeName}…`}
                        value={search} onChange={(_e, v) => { setSearch(v); update({ q: v || null }); }}
                        onClear={() => { setSearch(""); update({ q: null }); }} />
                    </ToolbarItem>
                    <ToolbarGroup variant="filter-group">
                      <FilterSelect category="Status" chosen={status} onChange={(v) => update({ status: v })}
                        options={HEALTH.map((h) => ({ value: h.key, label: h.label }))} />
                    </ToolbarGroup>
                    {chosen.length > 0 && (
                      <ToolbarGroup>
                        <ToolbarItem>
                          <Button variant="secondary" isDisabled={editable.length !== chosen.length}
                            onClick={() => setDialog({ kind: "moveTemplates", templates: chosen })}>Move {chosen.length}</Button>
                        </ToolbarItem>
                        <ToolbarItem>
                          <Button variant="secondary" isDanger isDisabled={editable.length !== chosen.length}
                            onClick={() => setDialog({ kind: "deleteTemplates", templates: chosen })}>Delete {chosen.length}</Button>
                        </ToolbarItem>
                      </ToolbarGroup>
                    )}
                    {(place !== TOP || !showTeams) && (
                      <ToolbarItem align={{ default: "alignEnd" }}>
                        <Switch id="templates-sub" label="Include subfolders" isChecked={sub}
                          onChange={(_e, on) => { setSelected(new Set()); update({ sub: on ? null : "0" }); }} />
                      </ToolbarItem>
                    )}
                  </ToolbarContent>
                </Toolbar>
                {templates.data && !shown.length ? (
                  <EmptyState titleText={filtered ? "No template matches" : everything ? "No templates yet" : "No templates here"}
                    headingLevel="h3" variant="sm" icon={filtered ? SearchIcon : FolderIcon}>
                    <EmptyStateBody>
                      {filtered ? <Button variant="link" isInline onClick={clear}>Clear the filters</Button>
                        : newTemplate ? "Create a template here, or move templates here." : "Nothing here you can see."}
                    </EmptyStateBody>
                  </EmptyState>
                ) : (
                  <div className="glodrik-scroll-x">
                    <Table aria-label="Templates" variant="compact" className="glodrik-templates glodrik-fixed-table">
                      <Thead>
                        <Tr>
                          <Th select={{ isSelected: allSelected, onSelect: (_e, on) => setSelected(on ? new Set(rows.map((t) => t.id)) : new Set()) }}
                            aria-label="Select all on this page" className="glodrik-col-select" />
                          <Th sort={th("name")} modifier="truncate" width={25}>Template</Th>
                          <Th sort={th("folder")} modifier="truncate" width={20}>Folder</Th>
                          <Th sort={th("playbook")} modifier="truncate" width={20}>Playbook / inventory</Th>
                          <Th sort={th("last")} modifier="truncate" width={20}>Last job</Th>
                          <Th screenReaderText="Actions" className="glodrik-col-actions" />
                        </Tr>
                      </Thead>
                      <Tbody>
                        {rows.map((t, i) => (
                          <Tr key={t.id} className={health(t) === "failed" ? "glodrik-row-failed" : undefined}>
                            <Td select={{ rowIndex: i, isSelected: selected.has(t.id), onSelect: (_e, on) => toggle(t.id, on) }} />
                            <Td dataLabel="Template">
                              <Link to={`/templates/${t.id}`} className="glodrik-strong glodrik-ellipsis" title={t.name}>{t.name}</Link>
                              {t.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{t.description}</div>}
                            </Td>
                            <Td dataLabel="Folder">
                              <div className="glodrik-ellipsis" title={where(t)}>
                                <Button variant="link" isInline onClick={() => go(t.folder_id && byId.has(t.folder_id) ? t.folder_id : teamPlace(t.team_id))}>
                                  {where(t)}
                                </Button>
                              </div>
                            </Td>
                            <Td dataLabel="Playbook / inventory">
                              <div className="glodrik-mono glodrik-ellipsis" title={t.playbook}>{t.playbook}{t.branch && <> @ {t.branch}</>}</div>
                              <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                                {inventoryNames.get(t.inventory_id) ?? "an inventory not visible to you"}
                              </div>
                            </Td>
                            <Td dataLabel="Last job" modifier="nowrap">
                              {t.last_job ? (
                                <>
                                  <StatusLabel status={t.last_job.status} onClick={() => navigate(`/jobs/${t.last_job!.id}`)} />
                                  <div>
                                    <Tooltip content={formatTime(t.last_job.created_at)}>
                                      <span tabIndex={0} className="glodrik-muted glodrik-small">{formatAgo(t.last_job.created_at)}</span>
                                    </Tooltip>
                                  </div>
                                </>
                              ) : <span className="glodrik-muted">never run</span>}
                            </Td>
                            <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                              <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                                {can(t, "run") && (
                                  <Tooltip content="Launch">
                                    <Button variant="secondary" size="sm" icon={<PlayIcon />} onClick={() => launch(t)}
                                      aria-label={`Launch ${t.name}`} />
                                  </Tooltip>
                                )}
                                <RowMenu name={t.name} items={templateActions(t)} />
                              </Flex>
                            </Td>
                          </Tr>
                        ))}
                      </Tbody>
                    </Table>
                  </div>
                )}
              </div>
              {shown.length > 0 && (
                <TableFooter {...paging.footer} noun={["template", "templates"]} notes={keysHelp.hint} />
              )}
            </div>
          </div>
        )}
      </PageSection>

      {keysHelp.dialog}
      {dialog?.kind === "newFolder" && (
        <FolderModal parent={folder} teamId={teamId} owners={owners} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "renameFolder" && (
        <FolderModal folder={dialog.folder} owners={owners} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "moveFolder" && (
        <MoveModal what={{ folder: dialog.folder }} folders={allFolders} owners={owners} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "deleteFolder" && (
        <DeleteModal kind="folder" name={dialog.folder.name} path={`/folders/${dialog.folder.id}`} onClose={() => setDialog(null)}
          onDone={() => { go(dialog.folder.parent_id ?? teamPlace(dialog.folder.team_id)); reload(); }} />
      )}
      {dialog?.kind === "moveTemplates" && (
        <MoveModal what={{ templates: dialog.templates }} folders={allFolders} owners={owners} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {launcher.dialog}
      {dialog?.kind === "deleteTemplates" && (
        <ConfirmModal title={dialog.templates.length === 1 ? `Delete template ${dialog.templates[0]!.name}?` : `Delete ${dialog.templates.length} templates?`}
          confirm="Delete" onClose={() => setDialog(null)} onDone={() => { setDialog(null); reload(); }}
          action={() => Promise.all(dialog.templates.map((t) => api.delete(`/templates/${t.id}`)))}>
          {dialog.templates.length > 1 && (
            <ul className="glodrik-confirm-list">{dialog.templates.map((t) => <li key={t.id}>{t.name}</li>)}</ul>
          )}
          <p>Their jobs and output are kept.</p>
        </ConfirmModal>
      )}
      {dialog?.kind === "notifications" && org && (
        <NotificationsModal scope={{ type: dialog.type, id: dialog.id }} name={dialog.name} organizationId={org.id}
          canEdit={dialog.canEdit} onClose={() => setDialog(null)} />
      )}
      {dialog?.kind === "teamAccess" && org && (
        <AccessModal onClose={() => setDialog(null)} scopeNames={scopeNames}
          scope={{ type: "team", id: dialog.teamId, name: owners.teamLabel(dialog.teamId), organizationId: org.id,
            canAdmin: can(owners.team(dialog.teamId), "admin") }} />
      )}
      {dialog?.kind === "folderAccess" && org && (
        <AccessModal onClose={() => setDialog(null)} scopeNames={scopeNames}
          scope={{ type: "folder", id: dialog.folder.id, name: placeLabel(owners.teamLabel(dialog.folder.team_id), dialog.folder.path, showTeams),
            organizationId: org.id, canAdmin: can(dialog.folder, "admin") }} />
      )}
      {dialog?.kind === "templateAccess" && org && (
        <AccessModal onClose={() => setDialog(null)} scopeNames={scopeNames}
          scope={{ type: "template", id: dialog.template.id, name: dialog.template.name, organizationId: org.id,
            canAdmin: can(dialog.template, "admin") }} />
      )}
    </>
  );
}
