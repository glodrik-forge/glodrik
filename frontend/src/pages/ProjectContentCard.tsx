// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The project's Content tab (design/projects.md, "What a sync shows"): what the last successful sync found. Count
 * tiles choose the kind (?content=), a chart of playbooks per top-level directory filters the list like its
 * toolbar's Directory filter, and a playbook opens beside the list (?playbook=), as an audit entry does. */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  SearchInput,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import ArchiveIcon from "@patternfly/react-icons/dist/esm/icons/archive-icon";
import CubesIcon from "@patternfly/react-icons/dist/esm/icons/cubes-icon";
import FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { ApiError, api, type Project, type ProjectContent } from "../api";
import { ChartCard, HBars, useChartTokens } from "../charts";
import { Card } from "../components/DetailCard";
import { FilterSelect } from "../components/FilterSelect";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { toneClass } from "../kindIcons";
import {
  CONTENT_TABS,
  type ContentTab,
  directoryLabel,
  fileUrl,
  playbooksByDirectory,
  projectContentRows,
  topDirectoryOf,
} from "../projects";
import { ContentItemDetails } from "./ContentItemDetails";
import { PlaybookDetails } from "./PlaybookDetails";

/** The content of the project's last successful sync of its branch: null before one that reported it. */
export function useProjectContent(project: Project) {
  return useLoad(
    async (signal) => {
      try {
        return await api.get<ProjectContent>(`/projects/${project.id}/content`, signal);
      } catch (error) {
        if (error instanceof ApiError && error.status === 404) return null;
        throw error;
      }
    },
    [project.id, project.revision, project.synced_at],
  );
}

/** A content kind's icon: the tiles, the rows and the Details tab's counts. */
export const TILE_ICONS: Record<ContentTab, typeof FileIcon> = {
  playbooks: FileIcon,
  roles: CubesIcon,
  collections: ArchiveIcon,
};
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
  const { sorted, th } = useSort(rows, {
    name: (i) => i.name,
    version: (i) => i.version,
    source: (i) => i.source,
    directory: (i) => i.directory,
    description: (i) => i.description,
  });
  const paging = usePaging(sorted, `${tab.key}:${filter}:${dirs.join(",")}`);
  const byDir = useMemo(() => playbooksByDirectory(data?.playbooks ?? []), [data]);
  const dirOptions = useMemo(
    () =>
      [...new Set((data?.playbooks ?? []).map((pb) => topDirectoryOf(pb.path)))]
        .sort()
        .map((dir) => ({ value: dir || "/", label: directoryLabel(dir) })),
    [data],
  );
  // An entry opens beside the list: a playbook as ?playbook=its path, a role or collection as ?item=its row key.
  const openParam = playbooks ? "playbook" : "item";
  const chosenKey = params.get(openParam);
  const chosen = chosenKey
    ? data?.playbooks.find((pb) => playbooks && pb.path === chosenKey)
    : undefined;
  const chosenItem =
    !playbooks && chosenKey
      ? projectContentRows(data, tab.key, "").find((r) => r.key === chosenKey)?.item
      : undefined;
  const open = chosen ?? chosenItem;
  const choose = (key: string | null) => {
    const next = new URLSearchParams(params);
    if (key && key !== chosenKey) next.set(openParam, key);
    else next.delete(openParam);
    setParams(next, { replace: true });
  };
  const showKind = (key: ContentTab) => {
    setFilter("");
    if (key !== "playbooks") setDirs([]);
    const next = new URLSearchParams(params);
    if (key === "playbooks") next.delete("content");
    else next.set("content", key);
    next.delete("playbook");
    next.delete("item");
    setParams(next, { replace: true });
  };
  // The bars of the chosen directories ("Other directories" for one it groups), highlighted in the chart.
  const chosenBars = byDir.flatMap((d, i) =>
    d.dir === null
      ? dirs.some((dir) => !byDir.some((b) => b.dir === dir))
        ? [i]
        : []
      : dirs.includes(d.dir)
        ? [i]
        : [],
  );
  // The chart's bars set the toolbar's Directory filter (AGENTS.md, "Charts"); "Other directories" isn't one.
  const pickDir = (index: number) => {
    const dir = byDir[index]?.dir;
    if (dir === null || dir === undefined) return;
    showKind("playbooks");
    setDirs([dir]);
  };
  const searchLabel = `Find a ${tab.noun}`;
  const RowIcon = TILE_ICONS[tab.key];
  useListKeys({ table: ".glodrik-project-content-table", search: "#glodrik-content-search" });

  if (!data) {
    return (
      <Card
        title="Automation content"
        subtitle={
          content.error
            ? undefined
            : data === undefined
              ? "Loading content…"
              : "Sync the project to discover automation content."
        }
        after={content.error && <Alert variant="danger" isInline title={content.error} />}
      />
    );
  }

  return (
    <div className="glodrik-content">
      {content.error && <Alert variant="danger" isInline title={content.error} />}
      <div className="glodrik-tab-overview">
        <section className="glodrik-panel glodrik-tiles" aria-label="Kinds of content">
          {CONTENT_TABS.map(({ key, label }) => {
            const Icon = TILE_ICONS[key];
            return (
              <button
                key={key}
                type="button"
                className="glodrik-tile"
                aria-pressed={tab.key === key}
                aria-label={`${label}: ${data[key].length}`}
                onClick={() => showKind(key)}
              >
                <Icon className={AUTOMATION} aria-hidden />
                <span className="glodrik-tile-count">{data[key].length}</span>
                <span>{label}</span>
              </button>
            );
          })}
        </section>
        <ChartCard
          title="Playbooks by directory"
          subtitle={`Top-level directories · ${data.playbooks.length} playbook${data.playbooks.length === 1 ? "" : "s"}`}
        >
          {byDir.length ? (
            <HBars
              label="Playbooks per top-level directory; select one to filter the list"
              categories={byDir.map((d) =>
                d.dir === null ? "Other directories" : directoryLabel(d.dir),
              )}
              series={[
                {
                  key: "playbooks",
                  label: "Playbooks",
                  color: t.blue,
                  data: byDir.map((d) => d.count),
                },
              ]}
              height={Math.max(80, byDir.length * 26)}
              onBarClick={pickDir}
              chosen={chosenBars}
            />
          ) : (
            <p className="glodrik-muted">No playbooks in this commit.</p>
          )}
        </ChartCard>
      </div>
      <div className={open ? "glodrik-details-split" : undefined}>
        <div>
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={() => setDirs([])}>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    searchInputId="glodrik-content-search"
                    aria-label={searchLabel}
                    placeholder={`${searchLabel}…`}
                    value={filter}
                    onChange={(_event, value) => setFilter(value)}
                    onClear={() => setFilter("")}
                  />
                </ToolbarItem>
                {playbooks && (
                  <FilterSelect
                    category="Directory"
                    options={dirOptions}
                    chosen={dirs.map((d) => d || "/")}
                    onChange={(v) => setDirs(v.map((d) => (d === "/" ? "" : d)))}
                  />
                )}
              </ToolbarContent>
            </Toolbar>
            {rows.length ? (
              <Table
                aria-label={tab.label}
                variant="compact"
                className="glodrik-project-content-table"
              >
                <Thead>
                  <Tr>
                    <Th sort={th("name")}>{playbooks ? "Playbook" : "Name"}</Th>
                    {!playbooks && (
                      <>
                        <Th sort={th("version")} modifier="fitContent">
                          Version
                        </Th>
                        <Th sort={th("source")} modifier="fitContent">
                          Source
                        </Th>
                      </>
                    )}
                    <Th sort={th("directory")} modifier="fitContent">
                      Directory
                    </Th>
                    <Th sort={th("description")} className="glodrik-split-hide">
                      Description
                    </Th>
                    <Th screenReaderText="Details" />
                  </Tr>
                </Thead>
                <Tbody>
                  {paging.shown.map((item) => {
                    const isOpen = item.key === chosenKey;
                    return (
                      <Tr
                        key={item.key}
                        isClickable
                        isRowSelected={isOpen}
                        onRowClick={() => choose(item.key)}
                        className={isOpen ? "glodrik-row-chosen" : undefined}
                      >
                        <Td
                          dataLabel={playbooks ? "Playbook" : "Name"}
                          className="glodrik-mono"
                          modifier="breakWord"
                        >
                          <span className="glodrik-content-name">
                            <RowIcon className={`glodrik-file-icon ${AUTOMATION}`} aria-hidden />
                            <button
                              type="button"
                              className="glodrik-row-button"
                              data-row-focus
                              aria-pressed={isOpen}
                              onClick={(e) => {
                                e.stopPropagation();
                                choose(item.key);
                              }}
                            >
                              {item.name}
                            </button>
                          </span>
                        </Td>
                        {!playbooks && (
                          <>
                            <Td dataLabel="Version" className="glodrik-mono" modifier="nowrap">
                              {item.version ?? "–"}
                            </Td>
                            <Td dataLabel="Source" modifier="nowrap">
                              {item.source === "repository" ? "Repository" : "Requirements file"}
                            </Td>
                          </>
                        )}
                        <Td
                          dataLabel="Directory"
                          className="glodrik-mono glodrik-muted"
                          modifier="nowrap"
                        >
                          {item.directory === null ? "–" : directoryLabel(item.directory)}
                        </Td>
                        <Td dataLabel="Description" className="glodrik-split-hide">
                          {item.description ? (
                            <span className="glodrik-content-description" title={item.description}>
                              {item.description}
                            </span>
                          ) : (
                            <span className="glodrik-muted">–</span>
                          )}
                        </Td>
                        <Td isActionCell>
                          <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                        </Td>
                      </Tr>
                    );
                  })}
                </Tbody>
              </Table>
            ) : (
              <EmptyState
                titleText={
                  filter.trim() || dirs.length
                    ? `No ${tab.noun} matches`
                    : `No ${tab.label.toLowerCase()} in this commit`
                }
                headingLevel="h3"
                variant="sm"
              >
                {(filter.trim() || dirs.length > 0) && (
                  <EmptyStateBody>
                    <Button
                      variant="link"
                      isInline
                      onClick={() => {
                        setFilter("");
                        setDirs([]);
                      }}
                    >
                      Clear the filters
                    </Button>
                  </EmptyStateBody>
                )}
              </EmptyState>
            )}
          </div>
          <TableFooter {...paging.footer} />
        </div>
        {chosen && (
          <PlaybookDetails
            playbook={chosen}
            revision={data.revision}
            href={fileUrl(project.url, data.revision, chosen.path)}
            onClose={() => choose(null)}
          />
        )}
        {chosenItem && (
          <ContentItemDetails
            item={chosenItem}
            noun={tab.noun}
            roles={
              tab.key === "collections"
                ? data.roles.filter(
                    (r) => r.collection === chosenItem.name && r.source === chosenItem.source,
                  )
                : []
            }
            icon={TILE_ICONS[tab.key]}
            href={
              chosenItem.source === "repository"
                ? fileUrl(project.url, data.revision, chosenItem.path)
                : null
            }
            onClose={() => choose(null)}
          />
        )}
      </div>
    </div>
  );
}
