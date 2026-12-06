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
import { KIND_ICONS } from "../kindIcons";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

const NsIcon = KIND_ICONS.namespace;
const FILLED = [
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
  const shown = all.filter(
    (n) =>
      (!q || [n.name, n.description].some((v) => v.toLowerCase().includes(q))) &&
      (!filled.length || filled.includes(n.synced ? "synced" : "published")) &&
      (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(n))),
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
      </PageSection>
      <PageSection isFilled>
        {list.error && (
          <Alert variant="danger" isInline title={list.error} className="pf-v6-u-mb-md" />
        )}
        {list.data && !all.length ? (
          <EmptyState titleText="No namespaces yet" headingLevel="h2" icon={NsIcon}>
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
                    category="Content"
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
                  <Th>Content</Th>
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
                    <Td dataLabel="Content">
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
