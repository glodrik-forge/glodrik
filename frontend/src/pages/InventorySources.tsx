// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An inventory's Sources tab: its sources in their order, with their last sync and the Sync button.
// Adding and editing is a form page (SourceForm.tsx).

import {
  Alert,
  Button,
  EmptyState,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { useNavigate } from "react-router";
import {
  api,
  can,
  type Inventory,
  type InventorySource,
  type Project,
  SOURCE_KINDS,
  shortCommit,
} from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CreateFirst } from "../components/CreateFirst";
import { CredentialIcon } from "../components/CredentialIcon";
import { KindLink } from "../components/DetailCard";
import { formatAgo, formatTime } from "../components/format";
import { SyncStateCell } from "../components/ProjectStatus";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { sourceState, sourceTriggers } from "../sources";

export function SourcesTab({
  inventory,
  onSynced,
  live,
}: {
  inventory: Inventory;
  onSynced: () => void;
  live: boolean;
}) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/sources`;
  const sources = useLoad((s) => api.get<InventorySource[]>(base, s), [base]);
  const projects = useLoad(
    (s) => api.get<Project[]>(`/projects?organization=${inventory.organization_id}`, s),
    [inventory.organization_id],
  );
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<InventorySource | null>(null);
  const rows = sources.data ?? [];
  const paging = usePaging(rows);
  const mayEdit = can(inventory, "edit");
  const mayUse = can(inventory, "use");
  const projectOf = (id: string) => projects.data?.find((p) => p.id === id);

  // While a sync runs: its progress, and the hosts it changed once it's done.
  const syncing = rows.some((x) => sourceState(x) === "syncing");
  const { reload } = sources;
  useLiveRefresh(live, syncing ? SYNC_REFRESH_MS : LIVE_REFRESH_MS, reload);

  async function act(run: () => Promise<unknown>) {
    setError(null);
    try {
      await run();
      reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const sync = (x: InventorySource) =>
    act(async () => {
      await api.post(`${base}/${x.id}/sync`, {});
      onSynced();
    });
  const move = (i: number, d: number) =>
    act(() => {
      const ids = rows.map((x) => x.id);
      [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
      return api.post(`${base}/order`, { ids });
    });

  useListKeys({
    table: "table.glodrik-sources",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: {
      s: (i) => {
        const x = paging.shown[i];
        if (x && mayUse && sourceState(x) !== "syncing") void sync(x);
      },
      e: (i) => {
        const x = paging.shown[i];
        if (x && mayEdit) navigate(`${base}/${x.id}/edit`);
      },
    },
    help: [
      { keys: ["s"], label: "Sync the source" },
      { keys: ["e"], label: "Edit the source" },
    ],
  });

  return (
    <>
      {(error || sources.error) && (
        <Alert variant="danger" isInline title={error ?? sources.error} className="pf-v6-u-mb-sm" />
      )}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>
                  Add source
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {sources.data && rows.length === 0 ? (
          <EmptyState titleText="No sources" headingLevel="h2" variant="sm">
            {mayEdit && <CreateFirst what="source" />}
          </EmptyState>
        ) : (
          <Table aria-label="Sources" variant="compact" className="glodrik-sources">
            <Thead>
              <Tr>
                <Th>#</Th>
                <Th>Source</Th>
                <Th>Reads from</Th>
                <Th modifier="nowrap">Last sync</Th>
                <Th>Status</Th>
                <Th className="glodrik-number" modifier="nowrap">
                  Hosts
                </Th>
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((x) => {
                const i = rows.indexOf(x);
                const state = sourceState(x);
                const project = x.project_id ? projectOf(x.project_id) : undefined;
                const triggers = sourceTriggers(x);
                return (
                  <Tr key={x.id} className={state === "failed" ? "glodrik-row-failed" : undefined}>
                    <Td dataLabel="#" className="glodrik-number">
                      {i + 1}
                    </Td>
                    <Td dataLabel="Source">
                      {mayEdit ? (
                        <KindLink
                          kind="inventory"
                          to={`${base}/${x.id}/edit`}
                          className="glodrik-name-link"
                        >
                          {x.name}
                        </KindLink>
                      ) : (
                        <span className="glodrik-strong" data-row-focus tabIndex={0}>
                          {x.name}
                        </span>
                      )}
                      {x.description && (
                        <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                          {x.description}
                        </div>
                      )}
                      {triggers.length > 0 && (
                        <div className="glodrik-muted glodrik-small">
                          Syncs {triggers.join(" and ")}
                        </div>
                      )}
                      {state === "failed" && x.sync_error && (
                        <div
                          className="glodrik-danger-text glodrik-small glodrik-ellipsis"
                          title={x.sync_error}
                        >
                          {x.sync_error}
                        </div>
                      )}
                    </Td>
                    <Td dataLabel="Reads from">
                      {x.kind !== "project" ? (
                        <>
                          <CredentialIcon kind={x.kind} /> {SOURCE_KINDS[x.kind]}
                        </>
                      ) : project ? (
                        <KindLink kind="project" to={`/projects/${project.id}`}>
                          {project.name}
                        </KindLink>
                      ) : (
                        <span className="glodrik-muted">
                          {projects.data ? "a project not visible to you" : "…"}
                        </span>
                      )}
                      <div
                        className="glodrik-muted glodrik-small glodrik-mono glodrik-ellipsis"
                        title={x.path}
                      >
                        {x.path}
                      </div>
                      {x.branch && (
                        <div className="glodrik-muted glodrik-small glodrik-ellipsis">
                          Branch <span className="glodrik-mono">{x.branch}</span>
                        </div>
                      )}
                      {x.limit && (
                        <div
                          className="glodrik-muted glodrik-small glodrik-ellipsis"
                          title={x.limit}
                        >
                          Limit <span className="glodrik-mono">{x.limit}</span>
                        </div>
                      )}
                    </Td>
                    <Td dataLabel="Last sync" modifier="nowrap">
                      {x.synced_at ? (
                        <>
                          <Tooltip content={formatTime(x.synced_at)}>
                            <span tabIndex={0}>{formatAgo(x.synced_at)}</span>
                          </Tooltip>
                          {x.revision && (
                            <div
                              className="glodrik-muted glodrik-small glodrik-mono"
                              title={x.revision}
                            >
                              {shortCommit(x.revision).slice(0, 8)}
                            </div>
                          )}
                        </>
                      ) : (
                        <span className="glodrik-muted">–</span>
                      )}
                    </Td>
                    <Td dataLabel="Status">
                      <SyncStateCell state={state} p={x} />
                    </Td>
                    <Td dataLabel="Hosts" className="glodrik-number">
                      {x.host_count}
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={x.name}
                        main={
                          mayUse &&
                          (state === "failed"
                            ? {
                                label: "Retry sync",
                                icon: <RedoIcon />,
                                onClick: () => void sync(x),
                              }
                            : {
                                label: "Sync",
                                icon: <SyncIcon />,
                                onClick: () => void sync(x),
                                disabled: state === "syncing",
                              })
                        }
                        edit={mayEdit && `${base}/${x.id}/edit`}
                        remove={mayEdit && (() => setRemoving(x))}
                        more={
                          mayEdit
                            ? [
                                {
                                  label: "Move up",
                                  onClick: () => void move(i, -1),
                                  disabled: i === 0 && "It's first",
                                },
                                {
                                  label: "Move down",
                                  onClick: () => void move(i, 1),
                                  disabled: i === rows.length - 1 && "It's last",
                                },
                              ]
                            : []
                        }
                      />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
      </div>
      {rows.length > 0 && (
        <TableFooter {...paging.footer} notes="In sync order: later sources' variables win" />
      )}
      {removing && (
        <ConfirmModal
          title="Remove source?"
          confirm="Remove source"
          icon={<TrashIcon />}
          action={() => api.delete(`${base}/${removing.id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            reload();
            onSynced();
          }}
        >
          <DialogObject kind="inventory" label="Inventory source" name={removing.name} />
          <p>
            {removing.exclusive_host_count
              ? `${removing.exclusive_host_count} host${removing.exclusive_host_count === 1 ? "" : "s"} only this source reports will be deleted, with the groups only it holds.`
              : "No host is deleted: every host it reports is also direct or reported by another source."}{" "}
            Templates using the inventory no longer get its variables.
          </p>
        </ConfirmModal>
      )}
    </>
  );
}
