import { useMemo, useState } from "react";
import { useNavigate, useSearchParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, Card, CardBody, EmptyState, EmptyStateBody, Flex, FlexItem, PageSection,
  SearchInput, Title, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, TreeView, type TreeViewDataItem,
} from "@patternfly/react-core";
import { ActionsColumn, Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import FolderOpenIcon from "@patternfly/react-icons/dist/esm/icons/folder-open-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import SearchIcon from "@patternfly/react-icons/dist/esm/icons/search-icon";
import { api, type Folder, type Job, type Template } from "../api";
import { StatusLabel } from "../components/StatusLabel";
import { useLoad } from "../components/useLoad";
import { buildTree, pathLabel, type FolderNode } from "../tree";
import { DeleteModal, FolderModal, MoveModal } from "./FolderModals";
import { TemplateModal } from "./TemplateModal";
import { DASHBOARDS, dashboardUrl } from "../grafana";

const TOP = "top";

type Dialog =
  | { kind: "newFolder" }
  | { kind: "renameFolder" | "moveFolder" | "deleteFolder"; folder: Folder }
  | { kind: "newTemplate" }
  | { kind: "editTemplate" | "moveTemplate" | "deleteTemplate"; template: Template };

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

export function TemplatesPage() {
  const [params, setParams] = useSearchParams();
  const navigate = useNavigate();
  const current = params.get("folder") ?? TOP;
  const query = params.get("q") ?? "";
  const [search, setSearch] = useState(query);
  const [dialog, setDialog] = useState<Dialog | null>(null);
  const [launchError, setLaunchError] = useState<string | null>(null);

  const folders = useLoad((signal) => api.get<Folder[]>("/folders", signal), []);
  const templates = useLoad(
    (signal) => api.get<Template[]>(query ? `/templates?q=${encodeURIComponent(query)}`
      : `/templates?folder=${encodeURIComponent(current)}`, signal),
    [current, query],
  );

  const allFolders = folders.data ?? [];
  const byId = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);
  const folder = current === TOP ? null : byId.get(current) ?? null;
  const subfolders = useMemo(
    () => allFolders
      .filter((f) => f.parent_id === (folder?.id ?? null))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { sensitivity: "base", numeric: true })),
    [allFolders, folder],
  );
  const totals = useMemo(() => {
    const t = new Map<string, number>();
    const walk = (ns: FolderNode[]) => ns.forEach((n) => { t.set(n.folder.id, n.total); walk(n.children); });
    walk(buildTree(allFolders));
    return t;
  }, [allFolders]);

  // Expand the path to the current folder.
  const expanded = useMemo(() => {
    const e = new Set<string>([TOP]);
    for (let f = folder; f; f = f.parent_id ? byId.get(f.parent_id) ?? null : null) e.add(f.id);
    return e;
  }, [folder, byId]);
  const items: TreeViewDataItem[] = useMemo(() => [{
    id: TOP, name: "Templates", icon: <FolderIcon />, expandedIcon: <FolderOpenIcon />, defaultExpanded: true,
    hasBadge: false,
    children: treeItems(buildTree(allFolders), expanded),
  }], [allFolders, expanded]);
  const active = findItem(items, current);

  const open = (id: string) => {
    setSearch("");
    setParams(id === TOP ? {} : { folder: id });
  };
  const reload = () => { folders.reload(); templates.reload(); };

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

  const folderActions = (f: Folder) => [
    { title: "Rename", onClick: () => setDialog({ kind: "renameFolder", folder: f }) },
    { title: "Move", onClick: () => setDialog({ kind: "moveFolder", folder: f }) },
    { isSeparator: true },
    { title: "Delete", onClick: () => setDialog({ kind: "deleteFolder", folder: f }) },
  ];
  const templateActions = (t: Template) => [
    { title: "Edit", onClick: () => setDialog({ kind: "editTemplate", template: t }) },
    { title: "Move", onClick: () => setDialog({ kind: "moveTemplate", template: t }) },
    { title: "Statistics ↗", onClick: () => window.open(dashboardUrl(DASHBOARDS.templates, { template: t.id }), "_blank", "noopener") },
    { isSeparator: true },
    { title: "Delete", onClick: () => setDialog({ kind: "deleteTemplate", template: t }) },
  ];

  const rows = templates.data ?? [];
  const shownFolders = query ? [] : subfolders;
  const empty = templates.data && !rows.length && !shownFolders.length;

  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Templates</Title>
      </PageSection>
      <PageSection isFilled>
        <Flex alignItems={{ default: "alignItemsFlexStart" }} flexWrap={{ default: "wrap", lg: "nowrap" }}>
          <FlexItem className="sindri-folders">
            <Card isPlain>
              <CardBody>
                <TreeView aria-label="Folders" data={items} activeItems={active ? [active] : []} hasBadges
                  variant="compactNoBackground" onSelect={(_e, item) => item.id && open(item.id)} />
              </CardBody>
            </Card>
          </FlexItem>
          <FlexItem grow={{ default: "grow" }} style={{ minWidth: 0 }}>
            {folders.error && <Alert variant="danger" isInline title={`Folders: ${folders.error}`} />}
            {templates.error && <Alert variant="danger" isInline title={`Templates: ${templates.error}`} />}
            {launchError && <Alert variant="danger" isInline title={`Launch failed: ${launchError}`} />}
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Search all templates" placeholder="Search all templates"
                    value={search} onChange={(_e, v) => setSearch(v)}
                    onSearch={(_e, v) => setParams(v ? { q: v } : current === TOP ? {} : { folder: current })}
                    onClear={() => { setSearch(""); setParams(current === TOP ? {} : { folder: current }); }} />
                </ToolbarItem>
                <ToolbarGroup>
                  <ToolbarItem>
                    <Button variant="primary" onClick={() => setDialog({ kind: "newTemplate" })}>New template</Button>
                  </ToolbarItem>
                  <ToolbarItem>
                    <Button variant="secondary" onClick={() => setDialog({ kind: "newFolder" })}>New folder</Button>
                  </ToolbarItem>
                </ToolbarGroup>
              </ToolbarContent>
            </Toolbar>
            {query ? (
              <Title headingLevel="h2" size="md">Search results for “{query}” in all folders</Title>
            ) : (
              <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
                <Breadcrumb>
                  <BreadcrumbItem to="#" isActive={!folder}
                    onClick={(e) => { e.preventDefault(); open(TOP); }}>Templates</BreadcrumbItem>
                  {ancestors.map((f) => (
                    <BreadcrumbItem key={f.id} to="#" isActive={f.id === folder?.id}
                      onClick={(e) => { e.preventDefault(); open(f.id); }}>{f.name}</BreadcrumbItem>
                  ))}
                </Breadcrumb>
                {folder && (
                  <Flex gap={{ default: "gapSm" }}>
                    <Button variant="link" isInline onClick={() => setDialog({ kind: "renameFolder", folder })}>Rename</Button>
                    <Button variant="link" isInline onClick={() => setDialog({ kind: "moveFolder", folder })}>Move</Button>
                    <Button variant="link" isInline isDanger onClick={() => setDialog({ kind: "deleteFolder", folder })}>Delete</Button>
                  </Flex>
                )}
              </Flex>
            )}
            {empty ? (
              <EmptyState titleText={query ? "No templates found" : "This folder is empty"} headingLevel="h2"
                icon={query ? SearchIcon : FolderOpenIcon}>
                <EmptyStateBody>
                  {query ? "No template's name or playbook contains this text."
                    : "Create a template or a folder here, or move templates into it."}
                </EmptyStateBody>
              </EmptyState>
            ) : (
              <Table aria-label="Folders and templates" variant="compact">
                <Thead>
                  <Tr>
                    <Th>Name</Th>
                    {query && <Th>Folder</Th>}
                    <Th>Playbook</Th>
                    <Th>Last job</Th>
                    <Th screenReaderText="Launch" />
                    <Th screenReaderText="Actions" />
                  </Tr>
                </Thead>
                <Tbody>
                  {shownFolders.map((f) => (
                    <Tr key={f.id}>
                      <Td dataLabel="Name">
                        <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                          <FolderIcon />
                          <Button variant="link" isInline onClick={() => open(f.id)}>{f.name}</Button>
                        </Flex>
                      </Td>
                      <Td dataLabel="Playbook" colSpan={2}>
                        {(() => {
                          const n = totals.get(f.id) ?? 0;
                          return `${n} template${n === 1 ? "" : "s"}`;
                        })()}
                      </Td>
                      <Td />
                      <Td isActionCell><ActionsColumn items={folderActions(f)} /></Td>
                    </Tr>
                  ))}
                  {rows.map((t) => (
                    <Tr key={t.id}>
                      <Td dataLabel="Name">{t.name}</Td>
                      {query && (
                        <Td dataLabel="Folder">
                          <Button variant="link" isInline onClick={() => open(t.folder_id ?? TOP)}>
                            {pathLabel(t.folder_path)}
                          </Button>
                        </Td>
                      )}
                      <Td dataLabel="Playbook" className="sindri-mono">{t.playbook}</Td>
                      <Td dataLabel="Last job">
                        {t.last_job ? <StatusLabel status={t.last_job.status}
                          onClick={() => navigate(`/jobs/${t.last_job!.id}`)} /> : "never run"}
                      </Td>
                      <Td isActionCell>
                        <Button variant="secondary" size="sm" icon={<PlayIcon />} onClick={() => launch(t)}
                          aria-label={`Launch ${t.name}`}>Launch</Button>
                      </Td>
                      <Td isActionCell><ActionsColumn items={templateActions(t)} /></Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            )}
          </FlexItem>
        </Flex>
      </PageSection>

      {dialog?.kind === "newFolder" && (
        <FolderModal parent={folder} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "renameFolder" && (
        <FolderModal folder={dialog.folder} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "moveFolder" && (
        <MoveModal what={{ folder: dialog.folder }} folders={allFolders} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "moveTemplate" && (
        <MoveModal what={{ template: dialog.template }} folders={allFolders} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "deleteFolder" && (
        <DeleteModal kind="folder" name={dialog.folder.name} path={`/folders/${dialog.folder.id}`}
          onClose={() => setDialog(null)}
          onDone={() => { if (dialog.folder.id === current) open(dialog.folder.parent_id ?? TOP); reload(); }} />
      )}
      {dialog?.kind === "deleteTemplate" && (
        <DeleteModal kind="template" name={dialog.template.name} path={`/templates/${dialog.template.id}`}
          onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "newTemplate" && (
        <TemplateModal folders={allFolders} folderId={folder?.id ?? null} onClose={() => setDialog(null)} onDone={reload} />
      )}
      {dialog?.kind === "editTemplate" && (
        <TemplateModal folders={allFolders} template={dialog.template} onClose={() => setDialog(null)} onDone={reload} />
      )}
    </>
  );
}
