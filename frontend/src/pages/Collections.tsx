// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Library's collections, and its roles on the Roles page (docs: design/library.md#in-the-navigation): every one
// the user may see, with its latest version, description and tags, and whether it's published here or synced. The
// search box asks the API, which also matches the latest version's modules and plugins ("nmcli" finds
// community.general).

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  PageSection,
  SearchInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useEffect, useMemo, useState } from "react";
import { Link } from "react-router";
import { api, type Collection, type CollectionRole } from "../api";
import { FilterSelect } from "../components/FilterSelect";
import { NamespaceAvatar } from "../components/NamespaceAvatar";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { KIND_ICONS } from "../kindIcons";
import { contentPath } from "../library";
import { useOrg } from "../org";
import { type Owners, useInTeam, useOwners } from "../owners";
import { FilledBy } from "./Namespaces";

const FILLED = [
  { value: "published", label: "Published" },
  { value: "synced", label: "Synced" },
];
const PACKAGED = [
  { value: "standalone", label: "Standalone" },
  { value: "collection", label: "In a collection" },
];

/** A row of the table: a collection or standalone role, or a role in a collection (inCollection: its id). */
type Row = Collection & { inCollection?: string };

/** A collection's role as a row: named ns.collection.role, as playbooks name it. */
const roleRow = (r: CollectionRole): Row => ({
  ...r,
  id: `${r.collection_id}/${r.name}`,
  kind: "role",
  namespace: `${r.namespace}.${r.collection}`,
  inCollection: r.collection_id,
});

/** Waits until typing pauses before the API is asked again. */
function useSettled(value: string, ms = 300): string {
  const [settled, setSettled] = useState(value);
  useEffect(() => {
    const t = setTimeout(() => setSettled(value), ms);
    return () => clearTimeout(t);
  }, [value, ms]);
  return settled;
}

export function CollectionsPage({ kind = "collection" }: { kind?: Collection["kind"] }) {
  const role = kind === "role";
  const { current: org } = useOrg();
  const owners = useOwners();
  const [search, setSearch] = useUrlSearch();
  const q = useSettled(search.trim());
  const list = useInTeam(
    useLoad(
      (s) =>
        org
          ? api.get<Collection[]>(
              `/collections?${new URLSearchParams({ organization: org.id, kind, ...(q ? { q } : {}) })}`,
              s,
            )
          : Promise.resolve([]),
      [org?.id, q, kind],
    ),
    owners,
  );
  const inCollections = useInTeam(
    useLoad(
      (s) =>
        org && role
          ? api.get<CollectionRole[]>(
              `/collection-roles?${new URLSearchParams({ organization: org.id, ...(q ? { q } : {}) })}`,
              s,
            )
          : Promise.resolve([]),
      [org?.id, q, role],
    ),
    owners,
  );
  const [filled, setFilled] = useState<string[]>([]);
  const [packaged, setPackaged] = useState<string[]>([]);
  const [tags, setTags] = useState<string[]>([]);
  const all = useMemo<Row[]>(
    () => [...(list.data ?? []), ...(inCollections.data ?? []).map(roleRow)],
    [list.data, inCollections.data],
  );
  const tagOptions = useMemo(
    () => [...new Set(all.flatMap((c) => c.tags))].sort().map((t) => ({ value: t, label: t })),
    [all],
  );
  const shown = all.filter(
    (c) =>
      (!filled.length || filled.includes(c.synced ? "synced" : "published")) &&
      (!packaged.length || packaged.includes(c.inCollection ? "collection" : "standalone")) &&
      (!tags.length || tags.some((t) => c.tags.includes(t))),
  );
  const clearFilters = () => {
    setSearch("");
    setFilled([]);
    setPackaged([]);
    setTags([]);
  };
  useListKeys({
    table: "table.glodrik-collections",
    search: `input[aria-label='Find a ${kind}']`,
    help: [],
  });
  return (
    <>
      <PageSection>
        <Title headingLevel="h1">{role ? "Roles" : "Collections"}</Title>
        <p className="glodrik-muted">
          {role
            ? "Standalone roles for ansible-galaxy role install, uploaded here or synced from remote sources, and the roles in collections."
            : "What the Library has to install: published here or synced from remote sources."}
        </p>
      </PageSection>
      <PageSection isFilled>
        {(list.error || inCollections.error) && (
          <Alert
            variant="danger"
            isInline
            title={list.error ?? inCollections.error}
            className="pf-v6-u-mb-md"
          />
        )}
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput
                  aria-label={`Find a ${kind}`}
                  placeholder={role ? "Find a role…" : "Find a collection, module or plugin…"}
                  value={search}
                  onChange={(_e, v) => setSearch(v)}
                  onClear={() => setSearch("")}
                  style={{ minWidth: "20rem" }}
                />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                {role && (
                  <FilterSelect
                    category="Packaging"
                    options={PACKAGED}
                    chosen={packaged}
                    onChange={setPackaged}
                  />
                )}
                <FilterSelect
                  category="Source"
                  options={FILLED}
                  chosen={filled}
                  onChange={setFilled}
                />
                {tagOptions.length > 0 && (
                  <FilterSelect
                    category="Tag"
                    options={tagOptions}
                    chosen={tags}
                    onChange={setTags}
                  />
                )}
              </ToolbarGroup>
            </ToolbarContent>
          </Toolbar>
          <CollectionsTable
            kind={kind}
            collections={shown}
            owners={owners}
            loaded={!!list.data && !!inCollections.data}
            empty={
              all.length || q ? (
                <EmptyState titleText={`No ${kind} matches`} headingLevel="h2" variant="sm">
                  <EmptyStateBody>
                    <Button variant="link" isInline onClick={clearFilters}>
                      Clear the filters
                    </Button>
                  </EmptyStateBody>
                </EmptyState>
              ) : (
                <EmptyState
                  titleText={role ? "No roles yet" : "No collections yet"}
                  headingLevel="h2"
                  variant="sm"
                  icon={KIND_ICONS[kind]}
                >
                  <EmptyStateBody>
                    {role ? "Upload" : "Publish"} one into a{" "}
                    <Link to="/library/namespaces">namespace</Link>, or sync from a{" "}
                    <Link to="/library/remote-sources">remote source</Link>.
                  </EmptyStateBody>
                </EmptyState>
              )
            }
          />
        </div>
      </PageSection>
    </>
  );
}

/** Collections (or roles) as a table, on the Collections and Roles pages and a namespace's page. */
export function CollectionsTable({
  kind = "collection",
  collections,
  owners,
  loaded,
  empty,
}: {
  kind?: Collection["kind"];
  collections: Row[];
  owners: Owners;
  loaded: boolean;
  empty: React.ReactNode;
}) {
  const { sorted, th } = useSort(
    collections,
    {
      name: (c) => `${c.namespace}.${c.name}`,
      latest: (c) => c.latest_version ?? "",
      versions: (c) => c.version_count,
      updated: (c) => c.updated_at,
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify(collections.map((c) => c.id)));
  const role = kind === "role";
  const label = role ? "Role" : "Collection";
  return (
    <>
      <Table aria-label={`${label}s`} variant="compact" className="glodrik-collections">
        <Thead>
          <Tr>
            <Th sort={th("name")}>{label}</Th>
            <Th sort={th("latest")} modifier="nowrap">
              Latest version
            </Th>
            <Th sort={th("versions")}>Versions</Th>
            <Th>Tags</Th>
            <Th>Source</Th>
          </Tr>
        </Thead>
        <Tbody>
          {paging.shown.map((c) => (
            <Tr key={c.id}>
              <Td dataLabel={label}>
                <div className="glodrik-row-identity">
                  <span className="glodrik-row-icon">
                    <NamespaceAvatar
                      namespaceId={c.namespace_id}
                      sha={c.namespace_avatar}
                      kind={kind}
                    />
                  </span>
                  <div>
                    <Link
                      to={
                        c.inCollection
                          ? `${contentPath("collection", c.inCollection)}?${new URLSearchParams({ tab: "contents", content: `role/${c.name}` })}`
                          : contentPath(c.kind, c.id)
                      }
                      className="glodrik-name-link"
                    >
                      {c.namespace}.{c.name}
                    </Link>
                    {c.deprecated && (
                      <span className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral pf-v6-u-ml-sm">
                        Deprecated
                      </span>
                    )}
                    <div className="glodrik-muted glodrik-ellipsis">
                      {c.description || owners.ownerLabel(c)}
                    </div>
                  </div>
                </div>
              </Td>
              <Td dataLabel="Latest version" className="glodrik-mono">
                {c.latest_version ?? <span className="glodrik-muted">–</span>}
              </Td>
              <Td dataLabel="Versions">{c.version_count}</Td>
              <Td dataLabel="Tags">
                <span className="glodrik-tags">
                  {c.tags.slice(0, 4).map((t) => (
                    <span key={t} className="glodrik-chip">
                      {t}
                    </span>
                  ))}
                </span>
              </Td>
              <Td dataLabel="Source">
                <FilledBy ns={c} />
                {role && (
                  <div className="glodrik-muted">{PACKAGED[c.inCollection ? 1 : 0].label}</div>
                )}
              </Td>
            </Tr>
          ))}
        </Tbody>
      </Table>
      {loaded && !collections.length && empty}
      {collections.length > 0 && <TableFooter {...paging.footer} />}
    </>
  );
}
