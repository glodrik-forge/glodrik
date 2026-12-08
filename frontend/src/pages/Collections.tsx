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
import { Link, useNavigate } from "react-router";
import { api, type Collection, type CollectionRole, can } from "../api";
import { ChartCard, HBars, Legend, ShareBar, useChartTokens } from "../charts";
import { FilterSelect } from "../components/FilterSelect";
import { NamespaceAvatar } from "../components/NamespaceAvatar";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { tonedIcon } from "../kindIcons";
import { contentPath, kindNoun, largest } from "../library";
import { useOrg } from "../org";
import { type Owners, useInTeam, useOwners } from "../owners";
import { DeleteCollectionModal } from "./Collection";
import { FILLED, FilledBy } from "./Namespaces";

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
  // As the projects list: the charts count what the filters leave, each share without its own filter.
  const source = (c: Row) => (c.synced ? "synced" : "published");
  const packaging = (c: Row) => (c.inCollection ? "collection" : "standalone");
  const tagged = all.filter((c) => !tags.length || tags.some((t) => c.tags.includes(t)));
  const shown = tagged.filter(
    (c) =>
      (!filled.length || filled.includes(source(c))) &&
      (!packaged.length || packaged.includes(packaging(c))),
  );
  const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
    set(chosen.length === 1 && chosen[0] === k ? [] : [k]);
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
        {all.length > 0 && (
          <CollectionCharts
            kind={kind}
            bySource={tagged.filter((c) => !packaged.length || packaged.includes(packaging(c)))}
            byPackaging={tagged.filter((c) => !filled.length || filled.includes(source(c)))}
            shown={shown}
            filled={filled}
            packaged={packaged}
            onSource={pick(filled, setFilled)}
            onPackaging={pick(packaged, setPackaged)}
          />
        )}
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
            onChange={list.reload}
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
                  icon={tonedIcon(kind)}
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
  onChange,
}: {
  kind?: Collection["kind"];
  collections: Row[];
  owners: Owners;
  loaded: boolean;
  empty: React.ReactNode;
  /** After a row was deprecated or deleted. */
  onChange: () => void;
}) {
  const [deleting, setDeleting] = useState<Collection | null>(null);
  const [error, setError] = useState<string | null>(null);
  async function deprecate(c: Collection) {
    setError(null);
    try {
      await api.patch(`/collections/${c.id}`, { deprecated: !c.deprecated });
      onChange();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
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
      {error && <Alert variant="danger" isInline title={error} className="pf-v6-u-mb-md" />}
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
            <Th screenReaderText="Actions" />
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
              <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                {!c.inCollection && can(c, "edit") && (
                  <RowActions
                    name={`${c.namespace}.${c.name}`}
                    more={[
                      {
                        label: `${c.deprecated ? "Undeprecate" : "Deprecate"} ${kindNoun(c.kind)}`,
                        onClick: () => void deprecate(c),
                      },
                    ]}
                    remove={() => setDeleting(c)}
                  />
                )}
              </Td>
            </Tr>
          ))}
        </Tbody>
      </Table>
      {loaded && !collections.length && empty}
      {collections.length > 0 && <TableFooter {...paging.footer} />}
      {deleting && (
        <DeleteCollectionModal
          c={deleting}
          onClose={() => setDeleting(null)}
          onDone={() => {
            setDeleting(null);
            onChange();
          }}
        />
      )}
    </>
  );
}

/** Above the list, for what the other filters leave: what fills them as one bar whose legend sets the Source
 * filter; beside it the collections with the most versions (a bar opens one), or the roles standalone or in a
 * collection as one bar setting the Packaging filter. */
function CollectionCharts({
  kind,
  bySource,
  byPackaging,
  shown,
  filled,
  packaged,
  onSource,
  onPackaging,
}: {
  kind: Collection["kind"];
  bySource: Row[];
  byPackaging: Row[];
  shown: Row[];
  filled: string[];
  packaged: string[];
  onSource: (k: string) => void;
  onPackaging: (k: string) => void;
}) {
  const t = useChartTokens();
  const navigate = useNavigate();
  const role = kind === "role";
  const noun = role ? "role" : "collection";
  const plural = (n: number) => `${n} ${noun}${n === 1 ? "" : "s"}`;
  const shares = (
    rows: Row[],
    options: { value: string; label: string }[],
    of: (c: Row) => string,
  ) =>
    options.map((o, i) => ({
      key: o.value,
      label: o.label,
      color: i === 0 ? t.library : t.neutral,
      value: rows.filter((c) => of(c) === o.value).length,
    }));
  const sourceParts = shares(bySource, FILLED, (c) => (c.synced ? "synced" : "published"));
  const title = `${role ? "Roles" : "Collections"} by source`;
  const share = (
    heading: string,
    rows: Row[],
    parts: typeof sourceParts,
    selected: string[],
    onSelect: (k: string) => void,
  ) => (
    <ChartCard title={heading} subtitle={plural(rows.length)}>
      <div className="glodrik-share">
        <ShareBar parts={parts} label={heading} onPartClick={onSelect} />
        <Legend
          direction="row"
          label={`${heading}: filter the list`}
          selected={selected}
          items={parts}
          onSelect={onSelect}
        />
      </div>
    </ChartCard>
  );
  const top = largest(
    shown.map((c) => ({ ...c, name: `${c.namespace}.${c.name}` })),
    (c) => c.version_count,
  );
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      {share(title, bySource, sourceParts, filled, onSource)}
      {role ? (
        share(
          "Roles by packaging",
          byPackaging,
          shares(byPackaging, PACKAGED, (c) => (c.inCollection ? "collection" : "standalone")),
          packaged,
          onPackaging,
        )
      ) : (
        <ChartCard title="Most versions" subtitle={plural(shown.length)}>
          {top.length ? (
            <HBars
              label="Collections with the most versions; select one to open it"
              categories={top.map((c) => c.name)}
              series={[
                {
                  key: "versions",
                  label: "Versions",
                  color: t.library,
                  data: top.map((c) => c.version_count),
                },
              ]}
              height={Math.max(80, top.length * 26)}
              onBarClick={(i) => {
                const c = top[i];
                if (c) navigate(contentPath("collection", c.id));
              }}
            />
          ) : (
            <p className="glodrik-muted">None imported yet.</p>
          )}
        </ChartCard>
      )}
    </div>
  );
}
