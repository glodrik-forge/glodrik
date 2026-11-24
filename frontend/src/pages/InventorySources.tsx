// An inventory's Sources tab: its sources in their order, with their last sync and the Sync button
// (docs: design/inventory-sources.md, "UI"). Adding and editing is a form page (SourceForm.tsx).
import { useEffect, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, EmptyState, EmptyStateBody, Flex, MenuToggle, Toolbar,
  ToolbarContent, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { api, can, shortCommit, type Inventory, type InventorySource, type Project } from "../api";
import { ConfirmModal } from "../components/ConfirmModal";
import { SyncStateCell } from "../components/ProjectStatus";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatAgo, formatTime } from "../components/format";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { sourceState, sourceTriggers } from "../sources";

const REFRESH_MS = 2000;

export function SourcesTab({ inventory, onSynced }: { inventory: Inventory; onSynced: () => void }) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/sources`;
  const sources = useLoad((s) => api.get<InventorySource[]>(base, s), [base]);
  const projects = useLoad((s) => api.get<Project[]>(`/projects?organization=${inventory.organization_id}`, s),
    [inventory.organization_id]);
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
  useEffect(() => {
    if (!syncing) return;
    const t = setInterval(reload, REFRESH_MS);
    return () => { clearInterval(t); onSynced(); };
  }, [syncing, reload, onSynced]);

  async function act(run: () => Promise<unknown>) {
    setError(null);
    try {
      await run();
      reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const sync = (x: InventorySource) => act(() => api.post(`${base}/${x.id}/sync`, {}));
  const move = (i: number, d: number) => act(() => {
    const ids = rows.map((x) => x.id);
    [ids[i], ids[i + d]] = [ids[i + d], ids[i]];
    return api.post(`${base}/order`, { ids });
  });

  const keysHelp = useListKeys({
    table: "table.glodrik-sources",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: {
      s: (i) => { const x = paging.shown[i]; if (x && mayUse && sourceState(x) !== "syncing") void sync(x); },
      e: (i) => { const x = paging.shown[i]; if (x && mayEdit) navigate(`${base}/${x.id}/edit`); },
    },
    help: [{ keys: ["s"], label: "Sync the source" }, { keys: ["e"], label: "Edit the source" }],
  });

  return (
    <>
      {(error || sources.error) && <Alert variant="danger" isInline title={error ?? sources.error} className="pf-v6-u-mb-sm" />}
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <span className="glodrik-muted">
                Sources fill the inventory from a project with ansible-inventory. Later sources' variables win.
              </span>
            </ToolbarItem>
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>Add source</Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {sources.data && rows.length === 0 ? (
          <EmptyState titleText="No sources" headingLevel="h2" variant="sm">
            <EmptyStateBody>
              The hosts and groups here are all made by hand. A source reads them from a project: inventory files,
              or a plugin configuration such as netbox_inventory.yml.
            </EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Sources" variant="compact" className="glodrik-sources">
            <Thead>
              <Tr>
                <Th>#</Th><Th>Source</Th><Th>Project and path</Th><Th modifier="nowrap">Last sync</Th>
                <Th>Status</Th><Th className="glodrik-number" modifier="nowrap">Hosts</Th><Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((x) => {
                const i = rows.indexOf(x);
                const state = sourceState(x);
                const project = projectOf(x.project_id);
                const triggers = sourceTriggers(x);
                return (
                  <Tr key={x.id} className={state === "failed" ? "glodrik-row-failed" : undefined}>
                    <Td dataLabel="#" className="glodrik-number">{i + 1}</Td>
                    <Td dataLabel="Source">
                      {mayEdit ? <Link to={`${base}/${x.id}/edit`} className="glodrik-strong">{x.name}</Link>
                        : <span className="glodrik-strong" data-row-focus tabIndex={0}>{x.name}</span>}
                      {x.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{x.description}</div>}
                      {triggers.length > 0 && <div className="glodrik-muted glodrik-small">Syncs {triggers.join(" and ")}</div>}
                      {state === "failed" && x.sync_error && (
                        <div className="glodrik-danger-text glodrik-small glodrik-ellipsis" title={x.sync_error}>{x.sync_error}</div>
                      )}
                    </Td>
                    <Td dataLabel="Project and path">
                      {project ? <Link to={`/projects/${project.id}`}>{project.name}</Link>
                        : <span className="glodrik-muted">{projects.data ? "a project not visible to you" : "…"}</span>}
                      <div className="glodrik-muted glodrik-small glodrik-mono glodrik-ellipsis" title={x.path}>{x.path}</div>
                    </Td>
                    <Td dataLabel="Last sync" modifier="nowrap">
                      {x.synced_at ? (
                        <>
                          <Tooltip content={formatTime(x.synced_at)}><span tabIndex={0}>{formatAgo(x.synced_at)}</span></Tooltip>
                          {x.revision && (
                            <div className="glodrik-muted glodrik-small glodrik-mono" title={x.revision}>{shortCommit(x.revision).slice(0, 8)}</div>
                          )}
                        </>
                      ) : <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="Status"><SyncStateCell state={state} p={x} /></Td>
                    <Td dataLabel="Hosts" className="glodrik-number">{x.host_count}</Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                        {mayUse && (state === "failed"
                          ? <Button variant="secondary" size="sm" icon={<RedoIcon />} onClick={() => void sync(x)}>Retry</Button>
                          : <Button variant="secondary" size="sm" icon={<SyncIcon />} isDisabled={state === "syncing"}
                              onClick={() => void sync(x)}>Sync</Button>)}
                        {mayEdit && (
                          <RowMenu name={x.name} first={i === 0} last={i === rows.length - 1}
                            onEdit={() => navigate(`${base}/${x.id}/edit`)} onUp={() => void move(i, -1)}
                            onDown={() => void move(i, 1)} onRemove={() => setRemoving(x)} />
                        )}
                      </Flex>
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
      </div>
      {rows.length > 0 && <TableFooter {...paging.footer} noun={["source", "sources"]} notes={keysHelp.hint} />}
      {removing && (
        <ConfirmModal title={`Remove the source ${removing.name}?`} confirm="Remove source"
          action={() => api.delete(`${base}/${removing.id}`)} onClose={() => setRemoving(null)}
          onDone={() => { setRemoving(null); reload(); onSynced(); }}>
          {removing.exclusive_host_count
            ? `${removing.exclusive_host_count} host${removing.exclusive_host_count === 1 ? "" : "s"} only this source reports will be deleted, with the groups only it holds.`
            : "No host goes: every host it reports is also made by hand or reported by another source."}
          {" "}Templates using the inventory no longer get its variables.
        </ConfirmModal>
      )}
      {keysHelp.dialog}
    </>
  );
}

/** The row's "…": edit, order, remove. */
function RowMenu({ name, first, last, onEdit, onUp, onDown, onRemove }: {
  name: string; first: boolean; last: boolean; onEdit: () => void; onUp: () => void; onDown: () => void; onRemove: () => void;
}) {
  const [open, setOpen] = useState(false);
  const pick = (f: () => void) => () => { setOpen(false); f(); };
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="plain" className="glodrik-kebab" aria-label={`More actions for ${name}`}
          isExpanded={open} onClick={() => setOpen((o) => !o)}><EllipsisHIcon /></MenuToggle>
      )}>
      <DropdownList>
        <DropdownItem onClick={pick(onEdit)}>Edit</DropdownItem>
        <DropdownItem isDisabled={first} onClick={pick(onUp)}>Move up</DropdownItem>
        <DropdownItem isDisabled={last} onClick={pick(onDown)}>Move down</DropdownItem>
        <DropdownItem isDanger onClick={pick(onRemove)}>Remove</DropdownItem>
      </DropdownList>
    </Dropdown>
  );
}
