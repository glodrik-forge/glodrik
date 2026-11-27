/** Content from the project's last successful sync (design/ui-cli-and-tui.md). */
import { useState } from "react";
import { useSearchParams } from "react-router";
import { Alert, Button, EmptyState, EmptyStateBody, SearchInput, Tab, Tabs, TabTitleText, Toolbar, ToolbarContent, ToolbarItem } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import { api, ApiError, shortCommit, type Project, type ProjectContent } from "../api";
import { Card } from "../components/DetailCard";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { CONTENT_TABS, fileUrl, projectContentRows } from "../projects";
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

/** The project's Content tab (?tab=content, its category ?content=). */
export function ProjectContentCard({ project }: { project: Project }) {
  const [params, setParams] = useSearchParams();
  const tab = CONTENT_TABS.find(({ key }) => key === params.get("content")) ?? CONTENT_TABS[0];
  const [filter, setFilter] = useState("");
  const content = useProjectContent(project);
  const data = content.data;
  const rows = projectContentRows(data, tab.key, filter);
  const paging = usePaging(rows, `${tab.key}:${filter}`);
  const playbooks = tab.key === "playbooks";
  // A playbook opens beside the list (?playbook=its path), as a history entry does.
  const chosenPath = playbooks ? params.get("playbook") : null;
  const chosen = chosenPath ? data?.playbooks.find((pb) => pb.path === chosenPath) : undefined;
  const choose = (path: string | null) => {
    const next = new URLSearchParams(params);
    if (path && path !== chosenPath) next.set("playbook", path); else next.delete("playbook");
    setParams(next, { replace: true });
  };
  const searchLabel = `Find a ${tab.noun}`;
  useListKeys({ table: ".glodrik-project-content-table", search: "#glodrik-content-search" });

  if (!data) {
    return <Card title="Automation content"
      subtitle={content.error ? undefined : data === undefined ? "Loading content…" : "Sync the project to discover automation content."}
      after={content.error && <Alert variant="danger" isInline title={content.error} />} />;
  }

  return (
    <Card title="Automation content" subtitle={<>Last successful sync · revision{" "}
      <span className="glodrik-mono" title={data.revision}>{shortCommit(data.revision).slice(0, 8)}</span>
      {data.content_revision && <> · requirements <span className="glodrik-mono" title={data.content_revision}>
        {shortCommit(data.content_revision).slice(0, 8)}</span></>}
    </>} after={<>
      <Tabs activeKey={tab.key} onSelect={(_event, key) => {
        setFilter("");
        const next = new URLSearchParams(params);
        if (key === "playbooks") next.delete("content"); else next.set("content", String(key));
        next.delete("playbook");
        setParams(next, { replace: true });
      }} aria-label="Automation content" isOverflowHorizontal>
        {CONTENT_TABS.map(({ key, label }) => (
          <Tab key={key} eventKey={key} title={<TabTitleText>{label} <span className="glodrik-count-chip">{data[key].length}</span></TabTitleText>} />
        ))}
      </Tabs>
      {content.error && <Alert variant="danger" isInline title={content.error} />}
      <div className="glodrik-project-content-panel">
        {/* The details lie over the list's right side, so the list keeps its columns (AGENTS.md). */}
        <div className="glodrik-details-overlay">
          <div className="glodrik-panel">
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput searchInputId="glodrik-content-search" aria-label={searchLabel} placeholder={`${searchLabel}…`}
                    value={filter} onChange={(_event, value) => setFilter(value)} onClear={() => setFilter("")} />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            {rows.length ? (
              <Table aria-label={tab.label} variant="compact" className="glodrik-project-content-table">
                <Thead><Tr>
                  <Th width={25}>{playbooks ? "Playbook" : "Name"}</Th>
                  {playbooks ? <Th width={30}>Path</Th> : <><Th>Version</Th><Th>Source</Th></>}
                  <Th>Description</Th>
                  {playbooks && <Th screenReaderText="Details" />}
                </Tr></Thead>
                <Tbody>
                  {paging.shown.map((item) => {
                    const open = item.path === chosenPath;
                    return (
                      <Tr key={item.key} isClickable={playbooks} isRowSelected={open} onRowClick={playbooks ? () => choose(item.path) : undefined}
                        className={open ? "glodrik-row-chosen" : undefined}>
                        <Td dataLabel={playbooks ? "Playbook" : "Name"} className="glodrik-mono glodrik-break">
                          {playbooks && <FileIcon className="glodrik-file-icon" aria-hidden />}
                          {playbooks ? (
                            <button type="button" className="glodrik-row-button" data-row-focus aria-pressed={open}
                              onClick={(e) => { e.stopPropagation(); choose(item.path); }}>{item.name}</button>
                          ) : <strong>{item.name}</strong>}
                          {tab.key === "roles" && item.source === "repository" && item.path !== `roles/${item.name}` &&
                            <div className="glodrik-muted">{item.path}</div>}
                        </Td>
                        {playbooks ? <Td dataLabel="Path" className="glodrik-mono glodrik-break">{item.path}</Td> : <>
                          <Td dataLabel="Version" className="glodrik-mono">{item.version ?? "–"}</Td>
                          <Td dataLabel="Source">{item.source === "repository" ? "Repository" : "Requirements file"}</Td>
                        </>}
                        <Td dataLabel="Description">{item.description ?? <span className="glodrik-muted">–</span>}</Td>
                        {playbooks && <Td isActionCell><AngleRightIcon className="glodrik-row-chevron" aria-hidden /></Td>}
                      </Tr>
                    );
                  })}
                </Tbody>
              </Table>
            ) : (
              <EmptyState titleText={filter.trim() ? `No ${tab.noun} matches` : `No ${tab.label.toLowerCase()} in this commit`}
                headingLevel="h3" variant="sm">
                {filter.trim() && <EmptyStateBody><Button variant="link" isInline onClick={() => setFilter("")}>Clear the filters</Button></EmptyStateBody>}
              </EmptyState>
            )}
          </div>
          {chosen && (
            <div className="glodrik-details-float">
              <PlaybookDetails playbook={chosen} revision={data.revision}
                href={fileUrl(project.url, data.revision, chosen.path)} onClose={() => choose(null)} />
            </div>
          )}
        </div>
        <TableFooter {...paging.footer} />
      </div>
    </>} />
  );
}
