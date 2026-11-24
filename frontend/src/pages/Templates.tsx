import { useContext, useMemo, useState } from "react";
import { Link, useNavigate, useSearchParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, Card, CardBody, EmptyState, EmptyStateBody, Flex, FlexItem, PageSection,
  SearchInput, Title, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip, TreeView, type TreeViewDataItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import FolderOpenIcon from "@patternfly/react-icons/dist/esm/icons/folder-open-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import SearchIcon from "@patternfly/react-icons/dist/esm/icons/search-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { api, can, type Folder, type Job, type Named, type Template } from "../api";
import { RowMenu, type RowMenuItem } from "../components/RowMenu";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { formatAgo, formatTime } from "../components/format";
import { StatusLabel } from "../components/StatusLabel";
import { useLoad } from "../components/useLoad";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { AccessModal } from "../components/Access";
import { buildTree, locationLabel, type FolderNode } from "../tree";
import { DeleteModal, FolderModal, MoveModal } from "./FolderModals";

const TOP = "top";
type Entry = { kind: "folder"; folder: Folder } | { kind: "template"; t: Template };
const TEAM = "team:";

type Dialog =
  | { kind: "newFolder" }
  | { kind: "renameFolder" | "moveFolder" | "deleteFolder"; folder: Folder }
  | { kind: "moveTemplate" | "deleteTemplate" | "templateAccess"; template: Template }
  | { kind: "folderAccess"; folder: Folder }
  | { kind: "teamAccess"; teamId: string };

function treeItems(nodes: FolderNode[], expanded: Set<string>): TreeViewDataItem[] {
  return nodes.map((n) => ({
    id: n.folder.id,
    name: n.folder.name,
    icon: <FolderIcon />,
    expandedIcon: <FolderOpenIcon />,
    customBadgeContent: n.total,
    hasBadge: true,
    defaultExpanded: expanded.has(n.folder.id),
    children: n.children.length ? treeItems(n.children, expanded) : undefined,
  }));
}

function findItem(items: TreeViewDataItem[], id: string): TreeViewDataItem | undefined {
  for (const i of items) {
    if (i.id === id) return i;
    const hit = i.children && findItem(i.children, id);
    if (hit) return hit;
  }
}

/**
 * Templates live in teams: the tree's top level are the teams, each with its folders. The URL
 * holds the open place: ?team=<id> (a team's top level), ?folder=<id>, or nothing (all teams).
 */
export function TemplatesPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const folderParam = params.get("folder");
  const teamParam = params.get("team");
  const query = params.get("q") ?? "";
  const [search, setSearch] = useState(query);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);

  const owners = useOwners();
  const me = useContext(MeContext);
  const { current: org } = useOrg();
  const inOrg = org ? `organization=${org.id}` : "";
  const folders = useLoad((signal) => (org ? api.get<Folder[]>(`/folders?${inOrg}`, signal) : Promise.resolve([])), [inOrg]);
  // Templates at the teams' top levels, for the teams' counts.
  const topLevel = useLoad((signal) => (org ? api.get<Template[]>(`/templates?folder=top&${inOrg}`, signal)
    : Promise.resolve([])), [inOrg]);
  const allFolders = folders.data ?? [];
  // The names of the projects and inventories the templates use (those the user can see).
  const projects = useLoad((signal) => (org ? api.get<Named[]>(`/projects?${inOrg}`, signal) : Promise.resolve([])), [inOrg]);
  const inventories = useLoad((signal) => (org ? api.get<Named[]>(`/inventories?${inOrg}`, signal) : Promise.resolve([])), [inOrg]);
  const projectNames = useMemo(() => new Map((projects.data ?? []).map((x) => [x.id, x.name])), [projects.data]);
  const inventoryNames = useMemo(() => new Map((inventories.data ?? []).map((x) => [x.id, x.name])), [inventories.data]);
  const byId = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);
  const folder = folderParam ? byId.get(folderParam) ?? null : null;
  const teamId = folder?.team_id ?? (folderParam ? null : teamParam);
  const current = folderParam ?? (teamId ? TEAM + teamId : TOP);

  const templates = useLoad(
    (signal) => query ? api.get<Template[]>(`/templates?q=${encodeURIComponent(query)}&${inOrg}`, signal)
      : folderParam ? api.get<Template[]>(`/templates?folder=${encodeURIComponent(folderParam)}`, signal)
        : teamId ? api.get<Template[]>(`/templates?folder=top&team=${encodeURIComponent(teamId)}`, signal)
          : Promise.resolve([]),
    [folderParam, teamId, query, inOrg],
  );

  // A folder whose parent the user can't see counts as at its team's top level.
  const shownParent = (f: Folder) => (f.parent_id && byId.has(f.parent_id) ? f.parent_id : null);
  const subfolders = useMemo(
    () => (teamId ? allFolders : [])
      .filter((f) => f.team_id === teamId && shownParent(f) === (folder?.id ?? null))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true })),
    [allFolders, folder, teamId],
  );
  const trees = useMemo(() => new Map(owners.teams.map((t) => [t.id, buildTree(allFolders.filter((f) => f.team_id === t.id))])),
    [owners.teams, allFolders]);
  const totals = useMemo(() => {
    const t = new Map<string, number>();
    const walk = (ns: FolderNode[]) => ns.forEach((n) => { t.set(n.folder.id, n.total); walk(n.children); });
    for (const [team, tree] of trees) {
      walk(tree);
      const top = (topLevel.data ?? []).filter((x) => x.team_id === team).length;
      t.set(TEAM + team, top + tree.reduce((sum, n) => sum + n.total, 0));
    }
    return t;
  }, [trees, topLevel.data]);

  // Expand the path to the current place.
  const expanded = useMemo(() => {
    const e = new Set<string>([TOP]);
    if (teamId) e.add(TEAM + teamId);
    for (let f = folder; f; f = f.parent_id ? byId.get(f.parent_id) ?? null : null) e.add(f.id);
    return e;
  }, [folder, byId, teamId]);
  const items: TreeViewDataItem[] = useMemo(() => [{
    id: TOP, name: "Templates", icon: <FolderIcon />, expandedIcon: <FolderOpenIcon />, defaultExpanded: true,
    hasBadge: false,
    children: owners.teams.map((t) => ({
      id: TEAM + t.id, name: owners.teamLabel(t.id), icon: <UsersIcon />, hasBadge: true,
      customBadgeContent: totals.get(TEAM + t.id) ?? 0, defaultExpanded: expanded.has(TEAM + t.id),
      children: (trees.get(t.id) ?? []).length ? treeItems(trees.get(t.id)!, expanded) : undefined,
    })),
  }], [owners, trees, totals, expanded]);
  const active = findItem(items, current);

  const open = (id: string) => {
    setSearch("");
    setParams(id === TOP ? {} : id.startsWith(TEAM) ? { team: id.slice(TEAM.length) } : { folder: id });
  };
  const here = (): Record<string, string> => (folderParam ? { folder: folderParam } : teamId ? { team: teamId } : {});
  const reload = () => { folders.reload(); templates.reload(); topLevel.reload(); };

  async function launch(t: Template) {
    setLaunchError(null);
    try {
      const job = await api.post<Job>(`/templates/${t.id}/launch`, {});
      navigate(`/jobs/${job.id}`);
    } catch (e) {
      setLaunchError(`${t.name}: ${e instanceof Error ? e.message : e}`);
    }
  }

  const ancestors: Folder[] = [];
  for (let f = folder; f; f = f.parent_id ? byId.get(f.parent_id) ?? null : null) ancestors.unshift(f);

  // Actions follow the user's access; what they can't do isn't offered.
  const folderActions = (f: Folder): RowMenuItem[] => [
    { label: "Access", onClick: () => setDialog({ kind: "folderAccess", folder: f }) },
    ...(can(f, "edit") ? [
      { label: "Rename", onClick: () => setDialog({ kind: "renameFolder", folder: f }) },
      { label: "Move", onClick: () => setDialog({ kind: "moveFolder", folder: f }) },
      { label: "Delete", danger: true, onClick: () => setDialog({ kind: "deleteFolder", folder: f }) },
    ] : []),
  ];
  const templateActions = (t: Template): RowMenuItem[] => [
    ...(can(t, "edit") ? [
      { label: "Edit", onClick: () => navigate(`/templates/${t.id}/edit`) },
      { label: "Move", onClick: () => setDialog({ kind: "moveTemplate", template: t }) },
    ] : []),
    { label: "Access", onClick: () => setDialog({ kind: "templateAccess", template: t }) },
    ...(can(t, "edit") ? [{ label: "Delete", danger: true, onClick: () => setDialog({ kind: "deleteTemplate", template: t }) }] : []),
  ];
  // Names for "inherited from" in Access: the organization, its teams and the folders.
  const scopeNames: Record<string, string> = {
    ...(org ? { [org.id]: org.name } : {}),
    ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])),
    ...Object.fromEntries(allFolders.map((f) => [f.id, f.path.join(" / ")])),
  };
  // Creating here needs edit on the open folder, or on the team at its top level.
  const canCreate = folder ? can(folder, "edit") : can(owners.team(teamId), "edit");

  const rows = templates.data ?? [];
  const shownFolders = query ? [] : subfolders;
  const empty = templates.data && !rows.length && !shownFolders.length;
  // Folders first, then templates, paged together.
  const entries: Entry[] = useMemo(() => [
    ...shownFolders.map((f): Entry => ({ kind: "folder", folder: f })),
    ...rows.map((t): Entry => ({ kind: "template", t })),
  ], [shownFolders, rows]);
  const paging = usePaging(entries, `${current}|${query}`);
  const newTemplate = teamId && !query && canCreate
    ? () => navigate(`/templates/new?${new URLSearchParams({ team: teamId, ...(folder ? { folder: folder.id } : {}) })}`)
    : undefined;
  const keysHelp = useListKeys({
    table: "table.glodrik-templates", search: "input[aria-label='Search all templates']", onNew: newTemplate,
    actions: {
      l: (i) => { const e = paging.shown[i]; if (e?.kind === "template" && can(e.t, "run")) void launch(e.t); },
      e: (i) => { const e = paging.shown[i]; if (e?.kind === "template" && can(e.t, "edit")) navigate(`/templates/${e.t.id}/edit`); },
    },
    help: [{ keys: ["l"], label: "Launch the template" }, { keys: ["e"], label: "Edit the template" },
      ...(newTemplate ? [{ keys: ["n"], label: "New template" }] : [])],
  });

  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Templates</Title>
      </PageSection>
      <PageSection isFilled>
        <Flex alignItems={{ default: "alignItemsFlexStart" }} flexWrap={{ default: "wrap", lg: "nowrap" }}>
          <FlexItem className="glodrik-folders">
            <Card isPlain>
              <CardBody>
                <TreeView aria-label="Folders" data={items} activeItems={active ? [active] : []} hasBadges
                  variant="compactNoBackground" onSelect={(_e, item) => item.id && open(item.id)} />
              </CardBody>
            </Card>
          </FlexItem>
          <FlexItem grow={{ default: "grow" }} style={{ minWidth: 0 }}>
            {owners.error && <Alert variant="danger" isInline title={`Teams: ${owners.error}`} />}
            {folders.error && <Alert variant="danger" isInline title={`Folders: ${folders.error}`} />}
            {templates.error && <Alert variant="danger" isInline title={`Templates: ${templates.error}`} />}
            {launchError && <Alert variant="danger" isInline title={`Launch failed: ${launchError}`} />}
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Search all templates" placeholder="Search all templates"
                    value={search} onChange={(_e, v) => setSearch(v)}
                    onSearch={(_e, v) => setParams(v ? { q: v } : here())}
                    onClear={() => { setSearch(""); setParams(here()); }} />
                </ToolbarItem>
                {teamId && !query && canCreate && (
                  <ToolbarGroup>
                    <ToolbarItem>
                      <Button variant="primary" onClick={newTemplate}>New template</Button>
                    </ToolbarItem>
                    <ToolbarItem>
                      <Button variant="secondary" onClick={() => setDialog({ kind: "newFolder" })}>New folder</Button>
                    </ToolbarItem>
                  </ToolbarGroup>
                )}
              </ToolbarContent>
            </Toolbar>
            {query ? (
              <Title headingLevel="h2" size="md">Search results for “{query}” in all teams</Title>
            ) : (
              <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
                <Breadcrumb>
                  <BreadcrumbItem to="#" isActive={!teamId}
                    onClick={(e) => { e.preventDefault(); open(TOP); }}>Templates</BreadcrumbItem>
                  {teamId && (
                    <BreadcrumbItem to="#" isActive={!folder}
                      onClick={(e) => { e.preventDefault(); open(TEAM + teamId); }}>{owners.teamLabel(teamId)}</BreadcrumbItem>
                  )}
                  {ancestors.map((f) => (
                    <BreadcrumbItem key={f.id} to="#" isActive={f.id === folder?.id}
                      onClick={(e) => { e.preventDefault(); open(f.id); }}>{f.name}</BreadcrumbItem>
                  ))}
                </Breadcrumb>
                {folder && (
                  <Flex gap={{ default: "gapSm" }}>
                    <Button variant="link" isInline onClick={() => setDialog({ kind: "folderAccess", folder })}>Access</Button>
                    {can(folder, "edit") && (
                      <>
                        <Button variant="link" isInline onClick={() => setDialog({ kind: "renameFolder", folder })}>Rename</Button>
                        <Button variant="link" isInline onClick={() => setDialog({ kind: "moveFolder", folder })}>Move</Button>
                        <Button variant="link" isInline isDanger onClick={() => setDialog({ kind: "deleteFolder", folder })}>Delete</Button>
                      </>
                    )}
                  </Flex>
                )}
                {!folder && teamId && can(owners.team(teamId), "view") && (
                  <Button variant="link" isInline onClick={() => setDialog({ kind: "teamAccess", teamId })}>Access</Button>
                )}
              </Flex>
            )}
            {!teamId && !query ? (
              owners.teams.length ? (
                <div className="glodrik-panel">
                  <Table aria-label="Teams" variant="compact">
                    <Thead><Tr><Th>Team</Th><Th>Templates</Th><Th>Description</Th></Tr></Thead>
                    <Tbody>
                      {owners.teams.map((t) => (
                        <Tr key={t.id}>
                          <Td dataLabel="Team">
                            <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                              <UsersIcon />
                              <Button variant="link" isInline onClick={() => open(TEAM + t.id)}>{owners.teamLabel(t.id)}</Button>
                            </Flex>
                          </Td>
                          <Td dataLabel="Templates">{totals.get(TEAM + t.id) ?? 0}</Td>
                          <Td dataLabel="Description">{t.description}</Td>
                        </Tr>
                      ))}
                    </Tbody>
                  </Table>
                </div>
              ) : (
                me?.is_admin ? (
                  <EmptyState titleText="No teams yet" headingLevel="h2" icon={UsersIcon}>
                    <EmptyStateBody>Templates belong to teams. Create one on the Organization page.</EmptyStateBody>
                  </EmptyState>
                ) : (
                  <EmptyState titleText="No access yet" headingLevel="h2" icon={UsersIcon}>
                    <EmptyStateBody>
                      You don't have access to any team yet. Ask an admin of your organization or team.
                    </EmptyStateBody>
                  </EmptyState>
                )
              )
            ) : empty ? (
              <EmptyState titleText={query ? "No templates found" : folder ? "This folder is empty" : "This team has no templates yet"} headingLevel="h2"
                icon={query ? SearchIcon : FolderOpenIcon}>
                <EmptyStateBody>
                  {query ? "No template's name or playbook contains this text."
                    : canCreate ? "Create a template or a folder here, or move templates here." : "Nothing here you can see."}
                </EmptyStateBody>
              </EmptyState>
            ) : (
              <>
                <div className="glodrik-panel glodrik-scroll-x">
                  <Table aria-label="Folders and templates" variant="compact" className="glodrik-templates">
                    <Thead>
                      <Tr>
                        <Th>Name</Th>
                        <Th modifier="wrap">Playbook and inventory</Th>
                        <Th modifier="nowrap">Last job</Th>
                        <Th screenReaderText="Actions" />
                      </Tr>
                    </Thead>
                    <Tbody>
                      {paging.shown.map((e) => (e.kind === "folder" ? (
                        <Tr key={e.folder.id}>
                          <Td dataLabel="Name">
                            <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                              <FolderIcon />
                              <Button variant="link" isInline data-row-focus onClick={() => open(e.folder.id)}>{e.folder.name}</Button>
                            </Flex>
                          </Td>
                          <Td dataLabel="Contents" colSpan={2} className="glodrik-muted">
                            {(() => {
                              const n = totals.get(e.folder.id) ?? 0;
                              return `${n} template${n === 1 ? "" : "s"}`;
                            })()}
                          </Td>
                          <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                            <Flex justifyContent={{ default: "justifyContentFlexEnd" }}>
                              <RowMenu name={e.folder.name} items={folderActions(e.folder)} />
                            </Flex>
                          </Td>
                        </Tr>
                      ) : (
                        <Tr key={e.t.id} className={e.t.last_job && ["failed", "error"].includes(e.t.last_job.status) ? "glodrik-row-failed" : undefined}>
                          <Td dataLabel="Name">
                            <div className="glodrik-template-name">
                              <Link to={`/templates/${e.t.id}`} className="glodrik-strong glodrik-ellipsis" title={e.t.name}>{e.t.name}</Link>
                              {e.t.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{e.t.description}</div>}
                              {query && (
                                <div className="glodrik-small">
                                  <Button variant="link" isInline onClick={() => open(e.t.folder_id ?? TEAM + e.t.team_id)}>
                                    {locationLabel(owners.teamLabel(e.t.team_id), e.t.folder_path)}
                                  </Button>
                                </div>
                              )}
                            </div>
                          </Td>
                          <Td dataLabel="Playbook and inventory"
                            title={`Project ${projectNames.get(e.t.project_id) ?? "(not visible to you)"}, inventory ${inventoryNames.get(e.t.inventory_id) ?? "(not visible to you)"}`}>
                            <div className="glodrik-mono glodrik-ellipsis">{e.t.playbook}{e.t.branch && <> @ {e.t.branch}</>}</div>
                            <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                              on {inventoryNames.get(e.t.inventory_id) ?? "an inventory not visible to you"}
                            </div>
                          </Td>
                          <Td dataLabel="Last job" modifier="nowrap">
                            {e.t.last_job ? (
                              <>
                                <StatusLabel status={e.t.last_job.status} onClick={() => navigate(`/jobs/${e.t.last_job!.id}`)} />
                                <div>
                                  <Tooltip content={formatTime(e.t.last_job.created_at)}>
                                    <span tabIndex={0} className="glodrik-muted glodrik-small">{formatAgo(e.t.last_job.created_at)}</span>
                                  </Tooltip>
                                </div>
                              </>
                            ) : <span className="glodrik-muted">not launched yet</span>}
                          </Td>
                          <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                            <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                              {can(e.t, "run") && (
                                <Tooltip content="Launch">
                                  <Button variant="secondary" size="sm" icon={<PlayIcon />} onClick={() => void launch(e.t)}
                                    aria-label={`Launch ${e.t.name}`} />
                                </Tooltip>
                              )}
                              <RowMenu name={e.t.name} items={templateActions(e.t)} />
                            </Flex>
                          </Td>
                        </Tr>
                      )))}
                    </Tbody>
                  </Table>
                </div>
                <TableFooter {...paging.footer} noun={["entry", "entries"]}
                  notes={<>{shownFolders.length > 0 && <>{shownFolders.length} folder{shownFolders.length === 1 ? "" : "s"}, </>}
                    {rows.length} template{rows.length === 1 ? "" : "s"} · {keysHelp.hint}</>} />
              </>
            )}
          </FlexItem>
        </Flex>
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
      {dialog?.kind === "moveTemplate" && (
        <MoveModal what={{ template: dialog.template }} folders={allFolders} owners={owners} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "deleteFolder" && (
        <DeleteModal kind="folder" name={dialog.folder.name} path={`/folders/${dialog.folder.id}`}
          onClose={() => setDialog(null)}
          onDone={() => { if (dialog.folder.id === current) open(dialog.folder.parent_id ?? TEAM + dialog.folder.team_id); reload(); }} />
      )}
      {dialog?.kind === "deleteTemplate" && (
        <DeleteModal kind="template" name={dialog.template.name} path={`/templates/${dialog.template.id}`}
          onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "teamAccess" && org && (
        <AccessModal onClose={() => setDialog(null)} scopeNames={scopeNames}
          scope={{ type: "team", id: dialog.teamId, name: owners.teamLabel(dialog.teamId), organizationId: org.id,
            canAdmin: can(owners.team(dialog.teamId), "admin") }} />
      )}
      {dialog?.kind === "folderAccess" && org && (
        <AccessModal onClose={() => setDialog(null)} scopeNames={scopeNames}
          scope={{ type: "folder", id: dialog.folder.id, name: locationLabel(owners.teamLabel(dialog.folder.team_id), dialog.folder.path),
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
