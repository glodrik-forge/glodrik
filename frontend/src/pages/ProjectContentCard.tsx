/** The project's Content tab (design/projects.md, "What a sync shows"): what the last successful sync found. Count
 * tiles choose the kind (?content=), a chart of playbooks per top-level directory filters the list like its
 * toolbar's Directory filter, and a playbook opens beside the list (?playbook=), as an audit entry does. */
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { Alert, Button, EmptyState, EmptyStateBody, SearchInput, Toolbar, ToolbarContent, ToolbarItem } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import ArchiveIcon from "@patternfly/react-icons/dist/esm/icons/archive-icon";
import CubesIcon from "@patternfly/react-icons/dist/esm/icons/cubes-icon";
import FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import { api, ApiError, type Project, type ProjectContent } from "../api";
import { ChartCard, HBars, useChartTokens } from "../charts";
import { Card } from "../components/DetailCard";
import { FilterSelect } from "../components/FilterSelect";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { toneClass } from "../kindIcons";
import {
  CONTENT_TABS, directoryLabel, fileUrl, playbooksByDirectory, projectContentRows, topDirectoryOf, type ContentTab,
} from "../projects";
import { PlaybookDetails } from "./PlaybookDetails";

/** The content of the project's last successful sync of its branch: null before one that reported it. */
export function useProjectContent(project: Project) {
  return useLoad(async (signal) => {
    try {
      return await api.get<ProjectContent>(`/projects/${project.id}/content`, signal);
    } catch (error) {
      if (error instanceof ApiError && error.status === 404) return null;
      throw error;
    }
  }, [project.id, project.revision, project.synced_at]);
}

const TILE_ICONS: Record<ContentTab, typeof FileIcon> = { playbooks: FileIcon, roles: CubesIcon, collections: ArchiveIcon };
const AUTOMATION = toneClass("automation");

export function ProjectContentCard({ project }: { project: Project }) {
  const [params, setParams] = useSearchParams();
  const tab = CONTENT_TABS.find(({ key }) => key === params.get("content")) ?? CONTENT_TABS[0];
  const [filter, setFilter] = useState("");
  const [dirs, setDirs] = useState<string[]>([]);
  const t = useChartTokens();
  const content = useProjectContent(project);
  const data = content.data;
  const playbooks = tab.key === "playbooks";
  const rows = projectContentRows(data, tab.key, filter, playbooks ? dirs : []);
  const paging = usePaging(rows, `${tab.key}:${filter}:${dirs.join(",")}`);
  const byDir = useMemo(() => playbooksByDirectory(data?.playbooks ?? []), [data]);
  const dirOptions = useMemo(() => [...new Set((data?.playbooks ?? []).map((pb) => topDirectoryOf(pb.path)))].sort()
    .map((dir) => ({ value: dir || "/", label: directoryLabel(dir) })), [data]);
  // A playbook opens beside the list (?playbook=its path).
  const chosenPath = playbooks ? params.get("playbook") : null;
  const chosen = chosenPath ? data?.playbooks.find((pb) => pb.path === chosenPath) : undefined;
  const choose = (path: string | null) => {
    const next = new URLSearchParams(params);
    if (path && path !== chosenPath) next.set("playbook", path); else next.delete("playbook");
    setParams(next, { replace: true });
  };
  const showKind = (key: ContentTab) => {
    setFilter("");
    if (key !== "playbooks") setDirs([]);
    const next = new URLSearchParams(params);
    if (key === "playbooks") next.delete("content"); else next.set("content", key);
    next.delete("playbook");
    setParams(next, { replace: true });
  };
  // The chart's bars set the toolbar's Directory filter (AGENTS.md, "Charts"); "Other directories" isn't one.
  const pickDir = (index: number) => {
    const dir = byDir[index]?.dir;
    if (dir === null || dir === undefined) return;
    showKind("playbooks");
    setDirs([dir]);
  };
  const searchLabel = `Find a ${tab.noun}`;
  useListKeys({ table: ".glodrik-project-content-table", search: "#glodrik-content-search" });

  if (!data) {
    return <Card title="Automation content"
      subtitle={content.error ? undefined : data === undefined ? "Loading content…" : "Sync the project to discover automation content."}
      after={content.error && <Alert variant="danger" isInline title={content.error} />} />;
  }

  return (
    <div className="glodrik-content">
      {content.error && <Alert variant="danger" isInline title={content.error} />}
      <div className="glodrik-content-overview">
        <section className="glodrik-panel glodrik-content-tiles" aria-label="Kinds of content">
          {CONTENT_TABS.map(({ key, label }) => {
            const Icon = TILE_ICONS[key];
            return (
              <button key={key} type="button" className="glodrik-content-tile" aria-pressed={tab.key === key}
                aria-label={`${label}: ${data[key].length}`} onClick={() => showKind(key)}>
                <Icon className={AUTOMATION} aria-hidden />
                <span className="glodrik-content-tile-count">{data[key].length}</span>
                <span>{label}</span>
              </button>
            );
          })}
        </section>
        <ChartCard title="Playbooks by directory"
          subtitle={`Top-level directories · ${data.playbooks.length} playbook${data.playbooks.length === 1 ? "" : "s"}`}>
          {byDir.length ? (
            <HBars label="Playbooks per top-level directory; select one to filter the list"
              categories={byDir.map((d) => (d.dir === null ? "Other directories" : directoryLabel(d.dir)))}
              series={[{ key: "playbooks", label: "Playbooks", color: t.blue, data: byDir.map((d) => d.count) }]}
              height={Math.max(80, byDir.length * 26)} onBarClick={pickDir} />
          ) : <p className="glodrik-muted">No playbooks in this commit.</p>}
        </ChartCard>
      </div>
      <div className={chosen ? "glodrik-details-split" : undefined}>
        <div>
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={() => setDirs([])}>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput searchInputId="glodrik-content-search" aria-label={searchLabel} placeholder={`${searchLabel}…`}
                    value={filter} onChange={(_event, value) => setFilter(value)} onClear={() => setFilter("")} />
                </ToolbarItem>
                {playbooks && (
                  <FilterSelect category="Directory" options={dirOptions} chosen={dirs.map((d) => d || "/")}
                    onChange={(v) => setDirs(v.map((d) => (d === "/" ? "" : d)))} />
                )}
              </ToolbarContent>
            </Toolbar>
            {rows.length ? (
              <Table aria-label={tab.label} variant="compact" className="glodrik-project-content-table">
                <Thead><Tr>
                  <Th width={playbooks ? undefined : 25}>{playbooks ? "Playbook" : "Name"}</Th>
                  {playbooks ? <><Th>Directory</Th><Th className="glodrik-split-hide">Description</Th></> : <><Th>Version</Th><Th>Source</Th><Th>Description</Th></>}
                  {playbooks && <Th screenReaderText="Details" />}
                </Tr></Thead>
                <Tbody>
                  {paging.shown.map((item) => {
                    const open = item.path === chosenPath;
                    return (
                      <Tr key={item.key} isClickable={playbooks} isRowSelected={open} onRowClick={playbooks ? () => choose(item.path) : undefined}
                        className={open ? "glodrik-row-chosen" : undefined}>
                        <Td dataLabel={playbooks ? "Playbook" : "Name"} className="glodrik-mono" modifier="breakWord">
                          {playbooks ? (
                            <span className="glodrik-content-name">
                              <FileIcon className={`glodrik-file-icon ${AUTOMATION}`} aria-hidden />
                              <button type="button" className="glodrik-row-button" data-row-focus aria-pressed={open}
                                onClick={(e) => { e.stopPropagation(); choose(item.path); }}>{item.name}</button>
                            </span>
                          ) : <strong>{item.name}</strong>}
                          {tab.key === "roles" && item.source === "repository" && item.path !== `roles/${item.name}` &&
                            <div className="glodrik-muted">{item.path}</div>}
                        </Td>
                        {playbooks ? (
                          <>
                            <Td dataLabel="Directory" className="glodrik-mono glodrik-muted" modifier="breakWord">{directoryLabel(item.directory)}</Td>
                            <Td dataLabel="Description" className="glodrik-split-hide" modifier="breakWord">
                              {item.description ?? <span className="glodrik-muted">–</span>}</Td>
                          </>
                        ) : <>
                          <Td dataLabel="Version" className="glodrik-mono">{item.version ?? "–"}</Td>
                          <Td dataLabel="Source">{item.source === "repository" ? "Repository" : "Requirements file"}</Td>
                          <Td dataLabel="Description">{item.description ?? <span className="glodrik-muted">–</span>}</Td>
                        </>}
                        {playbooks && <Td isActionCell><AngleRightIcon className="glodrik-row-chevron" aria-hidden /></Td>}
                      </Tr>
                    );
                  })}
                </Tbody>
              </Table>
            ) : (
              <EmptyState titleText={filter.trim() || dirs.length ? `No ${tab.noun} matches` : `No ${tab.label.toLowerCase()} in this commit`}
                headingLevel="h3" variant="sm">
                {(filter.trim() || dirs.length > 0) && (
                  <EmptyStateBody>
                    <Button variant="link" isInline onClick={() => { setFilter(""); setDirs([]); }}>Clear the filters</Button>
                  </EmptyStateBody>
                )}
              </EmptyState>
            )}
          </div>
          <TableFooter {...paging.footer} />
        </div>
        {chosen && <PlaybookDetails playbook={chosen} revision={data.revision}
          href={fileUrl(project.url, data.revision, chosen.path)} onClose={() => choose(null)} />}
      </div>
    </div>
  );
}
