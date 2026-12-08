// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Library's namespaces (docs: design/library.md#namespaces-and-ownership): the organization's, with their owner,
// collections, roles and latest publication; each opens its page (Namespace.tsx), the form is a page of its own
// (NamespaceForm.tsx).

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  SearchInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, can, type Namespace } from "../api";
import { ChartCard, HBars, Legend, ShareBar, useChartTokens } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CreateFirst } from "../components/CreateFirst";
import { FilterSelect } from "../components/FilterSelect";
import { formatAgo, formatTime } from "../components/format";
import { UploadModal } from "../components/LibraryUpload";
import { NamespaceAvatar } from "../components/NamespaceAvatar";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { tonedIcon } from "../kindIcons";
import { largest } from "../library";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

/** What fills a namespace (and so its collections and roles), as the Source filter's choices. */
export const FILLED = [
  { value: "published", label: "Published" },
  { value: "synced", label: "Synced" },
];

/** Whether a namespace gets its content by publishing (and uploads) or from remote sources' syncs. */
export function FilledBy({ ns }: { ns: { synced: boolean } }) {
  return ns.synced ? (
    <Tooltip content="Remote sources' syncs fill it; nothing can be published into it">
      <span className="glodrik-chip" tabIndex={0}>
        Synced
      </span>
    </Tooltip>
  ) : (
    <span className="glodrik-chip">Published</span>
  );
}

export function NamespacesPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const list = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<Namespace[]>(`/namespaces?organization=${org.id}`, s) : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [search, setSearch] = useUrlSearch();
  const [filled, setFilled] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Namespace | null>(null);
  const [uploading, setUploading] = useState<Namespace | null>(null);
  const all = useMemo(() => list.data ?? [], [list.data]);
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((n) => owners.ownerLabel(n)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );
  const q = search.trim().toLowerCase();
  // As the projects list: the charts count what the filters leave, the source chart without its own filter.
  const matching = all.filter(
    (n) =>
      (!q || [n.name, n.description].some((v) => v.toLowerCase().includes(q))) &&
      (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(n))),
  );
  const shown = matching.filter(
    (n) => !filled.length || filled.includes(n.synced ? "synced" : "published"),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (n) => n.name,
      count: (n) => n.collection_count,
      roles: (n) => n.role_count,
      latest: (n) => n.latest_at ?? "",
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, filled, ownerFilter]));
  const rows = paging.shown;
  const filtered = !!(q || filled.length || ownerFilter.length);
  const clearFilters = () => {
    setSearch("");
    setFilled([]);
    setOwnerFilter([]);
  };
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));

  useListKeys({
    table: "table.glodrik-namespaces",
    search: "input[aria-label='Find a namespace']",
    onNew: mayCreate ? () => navigate("/library/namespaces/new") : undefined,
    actions: {
      e: (i) => {
        const n = rows[i];
        if (n && can(n, "edit")) navigate(`/library/namespaces/${n.id}/edit`);
      },
      u: (i) => {
        const n = rows[i];
        if (n && can(n, "edit") && !n.synced) setUploading(n);
      },
    },
    help: [
      { keys: ["u"], label: "Upload a collection" },
      { keys: ["e"], label: "Edit the namespace" },
      ...(mayCreate ? [{ keys: ["n"], label: "New namespace" }] : []),
    ],
  });

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Namespaces</Title>
            <p className="glodrik-muted">
              Where the Library's collections and roles are published, each owned by a team or the
              organization.
            </p>
          </div>
          {mayCreate && (
            <Button icon={<PlusIcon />} onClick={() => navigate("/library/namespaces/new")}>
              New namespace
            </Button>
          )}
        </Flex>
        {all.length > 0 && (
          <NamespaceCharts
            bySource={matching}
            shown={shown}
            filled={filled}
            onSource={(k) => setFilled(filled.length === 1 && filled[0] === k ? [] : [k])}
            onOpen={(n) => navigate(`/library/namespaces/${n.id}`)}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {list.error && (
          <Alert variant="danger" isInline title={list.error} className="pf-v6-u-mb-md" />
        )}
        {list.data && !all.length ? (
          <EmptyState titleText="No namespaces yet" headingLevel="h2" icon={tonedIcon("namespace")}>
            {mayCreate && <CreateFirst what="namespace" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find a namespace"
                    placeholder="Find a namespace…"
                    value={search}
                    onChange={(_e, v) => setSearch(v)}
                    onClear={() => setSearch("")}
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect
                    category="Source"
                    options={FILLED}
                    chosen={filled}
                    onChange={setFilled}
                  />
                  {ownerOptions.length > 1 && (
                    <FilterSelect
                      category="Owner"
                      options={ownerOptions}
                      chosen={ownerFilter}
                      onChange={setOwnerFilter}
                    />
                  )}
                </ToolbarGroup>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Namespaces" variant="compact" className="glodrik-namespaces">
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Namespace</Th>
                  <Th sort={th("count")} modifier="nowrap">
                    Collections
                  </Th>
                  <Th sort={th("roles")}>Roles</Th>
                  <Th sort={th("latest")} modifier="nowrap">
                    Latest version
                  </Th>
                  <Th>Source</Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((n) => (
                  <Tr key={n.id}>
                    <Td dataLabel="Namespace">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-row-icon">
                          <NamespaceAvatar
                            namespaceId={n.id}
                            sha={n.avatar_sha256}
                            kind="namespace"
                          />
                        </span>
                        <div>
                          <Link to={`/library/namespaces/${n.id}`} className="glodrik-name-link">
                            {n.name}
                          </Link>
                          <div className="glodrik-muted glodrik-ellipsis">
                            {n.description || owners.ownerLabel(n)}
                          </div>
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="Collections">{n.collection_count}</Td>
                    <Td dataLabel="Roles">{n.role_count}</Td>
                    <Td dataLabel="Latest version" modifier="nowrap">
                      {n.latest_at ? (
                        <Tooltip content={formatTime(n.latest_at)}>
                          <span tabIndex={0}>{formatAgo(n.latest_at)}</span>
                        </Tooltip>
                      ) : (
                        <span className="glodrik-muted">–</span>
                      )}
                    </Td>
                    <Td dataLabel="Source">
                      <FilledBy ns={n} />
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={n.name}
                        main={
                          can(n, "edit") &&
                          !n.synced && {
                            label: "Upload a collection",
                            icon: <UploadIcon />,
                            onClick: () => setUploading(n),
                          }
                        }
                        edit={can(n, "edit") && `/library/namespaces/${n.id}/edit`}
                        remove={
                          can(n, "edit") &&
                          (n.collection_count || n.role_count
                            ? { disabled: "Only an empty namespace can be deleted" }
                            : () => setDeleting(n))
                        }
                      />
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            {list.data && !shown.length && (
              <EmptyState titleText="No namespace matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered && (
                    <Button variant="link" isInline onClick={clearFilters}>
                      Clear the filters
                    </Button>
                  )}
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {deleting && (
        <DeleteNamespaceModal
          ns={deleting}
          onClose={() => setDeleting(null)}
          onDone={list.reload}
        />
      )}
      {uploading && (
        <UploadModal
          namespace={uploading}
          onClose={() => setUploading(null)}
          onDone={(v) => navigate(`/library/collections/${v.collection_id}`)}
        />
      )}
    </>
  );
}

export function DeleteNamespaceModal({
  ns,
  onClose,
  onDone,
}: {
  ns: Namespace;
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <ConfirmModal
      title="Delete namespace?"
      confirm="Delete namespace"
      icon={<TrashIcon />}
      action={() => api.delete(`/namespaces/${ns.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject kind="namespace" label="Namespace" name={ns.name} />
    </ConfirmModal>
  );
}

/** Above the list: the namespaces by what fills them, as one bar whose legend sets the Source filter, and the
 * largest by their collections and roles (a bar opens the namespace); both for what the other filters leave. */
function NamespaceCharts({
  bySource,
  shown,
  filled,
  onSource,
  onOpen,
}: {
  bySource: Namespace[];
  shown: Namespace[];
  filled: string[];
  onSource: (k: string) => void;
  onOpen: (n: Namespace) => void;
}) {
  const t = useChartTokens();
  const colors: Record<string, string> = { published: t.library, synced: t.neutral };
  const parts = FILLED.map((o) => ({
    key: o.value,
    label: o.label,
    color: colors[o.value],
    value: bySource.filter((n) => (n.synced ? "synced" : "published") === o.value).length,
  }));
  const top = largest(shown, (n) => n.collection_count + n.role_count);
  const series = [
    {
      key: "collections",
      label: "Collections",
      color: t.library,
      data: top.map((n) => n.collection_count),
    },
    { key: "roles", label: "Roles", color: t.neutral, data: top.map((n) => n.role_count) },
  ];
  const plural = (n: number) => `${n} namespace${n === 1 ? "" : "s"}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      <ChartCard title="Namespaces by source" subtitle={plural(bySource.length)}>
        <div className="glodrik-share">
          <ShareBar parts={parts} label="Namespaces by source" onPartClick={onSource} />
          <Legend
            direction="row"
            label="Namespaces by source: filter the list"
            selected={filled}
            items={parts}
            onSelect={onSource}
          />
        </div>
      </ChartCard>
      <ChartCard title="Largest namespaces" legend={top.length ? series : undefined}>
        {top.length ? (
          <HBars
            label="Largest namespaces by collections and roles; select one to open it"
            categories={top.map((n) => n.name)}
            series={series}
            height={Math.max(80, top.length * 26)}
            onBarClick={(i) => {
              const n = top[i];
              if (n) onOpen(n);
            }}
          />
        ) : (
          <p className="glodrik-muted">Nothing published or synced yet.</p>
        )}
      </ChartCard>
    </div>
  );
}
