// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Library's remote sources (docs: design/library.md#remote-sources-and-syncing): the Galaxy servers content is
// synced from, with what they sync and their last sync; each opens its page (RemoteSource.tsx), the form is a
// page of its own (RemoteSourceForm.tsx).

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
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import { api, can, type Job, type RemoteSource } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CreateFirst } from "../components/CreateFirst";
import { formatAgo, formatTime } from "../components/format";
import { LiveUpdates } from "../components/LiveUpdates";
import { RowActions } from "../components/RowActions";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

const SrcIcon = KIND_ICONS.remote_source;
export const syncing = (r: RemoteSource) =>
  r.sync_status === "pending" || r.sync_status === "waiting" || r.sync_status === "running";

/** What a source syncs, in a few words: "community.general, ansible.posix and 3 more". */
export function syncsText(r: RemoteSource): string {
  const names = r.collections.map((c) => c.name);
  if (!names.length) return "Nothing yet";
  if (names.length <= 2) return names.join(", ");
  return `${names.slice(0, 2).join(", ")} and ${names.length - 2} more`;
}

/** Starts a source's sync; the job's page shows it. */
export async function syncNow(r: RemoteSource): Promise<Job> {
  return api.post<Job>(`/remote-sources/${r.id}/sync`, {});
}

export function RemoteSourcesPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const list = useInTeam(
    useLoad(
      (s) =>
        org
          ? api.get<RemoteSource[]>(`/remote-sources?organization=${org.id}`, s)
          : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [search, setSearch] = useUrlSearch();
  const [deleting, setDeleting] = useState<RemoteSource | null>(null);
  const [error, setError] = useState<string | null>(null);
  const all = useMemo(() => list.data ?? [], [list.data]);
  const [live, setLive] = useState(true);
  const interval = all.some(syncing) ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  useLiveRefresh(live, interval, list.reload);
  const q = search.trim().toLowerCase();
  const shown = all.filter(
    (r) =>
      !q ||
      [r.name, r.url, r.description, ...r.collections.map((c) => c.name)].some((v) =>
        v.toLowerCase().includes(q),
      ),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (r) => r.name,
      url: (r) => r.url,
      synced: (r) => r.synced_at ?? "",
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, search);
  const rows = paging.shown;
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));

  async function sync(r: RemoteSource) {
    setError(null);
    try {
      await syncNow(r);
      list.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  useListKeys({
    table: "table.glodrik-remote-sources",
    search: "input[aria-label='Find a remote source']",
    onNew: mayCreate ? () => navigate("/library/remote-sources/new") : undefined,
    actions: {
      s: (i) => {
        const r = rows[i];
        if (r && can(r, "use") && !syncing(r)) void sync(r);
      },
      e: (i) => {
        const r = rows[i];
        if (r && can(r, "edit")) navigate(`/library/remote-sources/${r.id}/edit`);
      },
    },
    help: [
      { keys: ["s"], label: "Sync the source" },
      { keys: ["e"], label: "Edit the source" },
      ...(mayCreate ? [{ keys: ["n"], label: "New remote source" }] : []),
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
            <Title headingLevel="h1">Remote sources</Title>
            <p className="glodrik-muted">
              Galaxy servers whose collections the Library copies: syncing only adds.
            </p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates active={live} onToggle={() => setLive((on) => !on)} interval={interval} />
            {mayCreate && (
              <Button icon={<PlusIcon />} onClick={() => navigate("/library/remote-sources/new")}>
                New remote source
              </Button>
            )}
          </Flex>
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {(list.error || error) && (
          <Alert variant="danger" isInline title={list.error ?? error} className="pf-v6-u-mb-md" />
        )}
        {list.data && !all.length ? (
          <EmptyState titleText="No remote sources yet" headingLevel="h2" icon={SrcIcon}>
            {mayCreate && <CreateFirst what="remote source" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find a remote source"
                    placeholder="Find a remote source…"
                    value={search}
                    onChange={(_e, v) => setSearch(v)}
                    onClear={() => setSearch("")}
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Remote sources" variant="compact" className="glodrik-remote-sources">
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Remote source</Th>
                  <Th sort={th("url")}>URL</Th>
                  <Th>Syncs</Th>
                  <Th sort={th("synced")} modifier="nowrap">
                    Last sync
                  </Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((r) => (
                  <Tr key={r.id}>
                    <Td dataLabel="Remote source">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-row-icon">
                          <SrcIcon className={toneClass(KIND_TONES.remote_source)} aria-hidden />
                        </span>
                        <div>
                          <Link
                            to={`/library/remote-sources/${r.id}`}
                            className="glodrik-name-link"
                          >
                            {r.name}
                          </Link>
                          <div className="glodrik-muted glodrik-ellipsis">
                            {owners.ownerLabel(r)}
                          </div>
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="URL" className="glodrik-mono glodrik-break">
                      {r.url}
                    </Td>
                    <Td dataLabel="Syncs" className="glodrik-mono">
                      {syncsText(r)}
                    </Td>
                    <Td dataLabel="Last sync" modifier="nowrap">
                      <LastSync r={r} />
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={r.name}
                        main={
                          can(r, "use") && {
                            label: "Sync",
                            icon: <SyncIcon />,
                            onClick: () => void sync(r),
                            disabled: syncing(r) || !r.collections.length,
                          }
                        }
                        edit={can(r, "edit") && `/library/remote-sources/${r.id}/edit`}
                        remove={can(r, "edit") && (() => setDeleting(r))}
                      />
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            {list.data && !shown.length && (
              <EmptyState titleText="No remote source matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  <Button variant="link" isInline onClick={() => setSearch("")}>
                    Clear the search
                  </Button>
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {deleting && (
        <DeleteRemoteSourceModal
          source={deleting}
          onClose={() => setDeleting(null)}
          onDone={list.reload}
        />
      )}
    </>
  );
}

/** The last sync: its status linking to its job, and when. */
export function LastSync({ r }: { r: RemoteSource }) {
  if (!r.sync_status) return <span className="glodrik-muted">Never</span>;
  return (
    <Flex
      gap={{ default: "gapSm" }}
      alignItems={{ default: "alignItemsCenter" }}
      flexWrap={{ default: "nowrap" }}
    >
      {r.sync_job_id ? (
        <Link to={`/jobs/${r.sync_job_id}`}>
          <StatusLabel status={r.sync_status} />
        </Link>
      ) : (
        <StatusLabel status={r.sync_status} />
      )}
      {r.synced_at && (
        <Tooltip content={formatTime(r.synced_at)}>
          <span tabIndex={0} className="glodrik-muted">
            {formatAgo(r.synced_at)}
          </span>
        </Tooltip>
      )}
    </Flex>
  );
}

export function DeleteRemoteSourceModal({
  source,
  onClose,
  onDone,
}: {
  source: RemoteSource;
  onClose: () => void;
  onDone: () => void;
}) {
  return (
    <ConfirmModal
      title="Delete remote source?"
      confirm="Delete remote source"
      icon={<TrashIcon />}
      action={() => api.delete(`/remote-sources/${source.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject
        kind="remote_source"
        label="Remote source"
        name={source.name}
        detail={<span className="glodrik-mono">{source.url}</span>}
      />
      <p>What it synced stays in the Library.</p>
    </ConfirmModal>
  );
}
