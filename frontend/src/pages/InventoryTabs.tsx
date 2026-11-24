// An inventory's Hosts, Groups and Variables tabs (its Sources tab is InventorySources.tsx). Hand-made hosts and
// groups are added and edited on form pages (HostForm.tsx, GroupForm.tsx); sourced ones change only what the
// design allows (docs: design/inventory-sources.md, "Editing sourced entries").
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  Alert, Button, CodeBlock, CodeBlockCode, EmptyState, EmptyStateBody, Form, Modal, ModalBody, ModalFooter,
  ModalHeader, SearchInput, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { api, can, type Group, type Host, type Inventory, type SourceRef } from "../api";
import { ConfirmModal } from "../components/ConfirmModal";
import { Card, Row } from "../components/DetailCard";
import { RowMenu } from "../components/RowMenu";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { parseVars, VarsField, varsText } from "../components/VarsField";

const SOURCED = "It comes from a source: remove it there";
const byName = (a: { name: string }, b: { name: string }) => a.name.localeCompare(b.name, undefined, { numeric: true });

/** Where a host or group comes from: its sources by name, and "manual" if it's also made by hand. */
export function Origin({ manual, sources }: { manual: boolean; sources: SourceRef[] }) {
  if (!sources.length) return <span className="glodrik-muted">Manual</span>;
  return (
    <span className="glodrik-tags" title="From git: only its credential, gateway and hand-made memberships change here">
      {sources.map((x) => <span key={x.id} className="glodrik-tag glodrik-mono">{x.name}</span>)}
      {manual && <span className="glodrik-tag">manual</span>}
    </span>
  );
}

export function HostsTab({ inventory, hosts, onChange }: { inventory: Inventory; hosts: Host[] | undefined; onChange: () => void }) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/hosts`;
  const mayEdit = can(inventory, "edit");
  const [search, setSearch] = useState("");
  const [deleting, setDeleting] = useState<Host | null>(null);
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (hosts ?? []).filter((h) => !q || h.name.toLowerCase().includes(q) || h.address.toLowerCase().includes(q)
      || h.sources.some((x) => x.name.toLowerCase().includes(q))).sort(byName);
  }, [hosts, search]);
  const paging = usePaging(shown, search);
  const keysHelp = useListKeys({
    table: "table.glodrik-inventory-hosts", search: "input[aria-label='Find a host']",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: { e: (i) => { const h = paging.shown[i]; if (h && mayEdit) navigate(`${base}/${h.id}/edit`); } },
    help: [{ keys: ["e"], label: "Edit the host" }, ...(mayEdit ? [{ keys: ["n"], label: "New host" }] : [])],
  });
  return (
    <>
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Find a host" placeholder="Find a host by name, address or source" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
            </ToolbarItem>
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>Add host</Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {hosts && !hosts.length ? (
          <EmptyState titleText="No hosts yet" headingLevel="h2" variant="sm">
            <EmptyStateBody>Add hosts by hand, or let a source bring them from a project.</EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Hosts" variant="compact" className="glodrik-inventory-hosts">
            <Thead><Tr><Th>Host</Th><Th>Address</Th><Th className="glodrik-number">Port</Th><Th>From</Th><Th screenReaderText="Actions" /></Tr></Thead>
            <Tbody>
              {paging.shown.map((h) => (
                <Tr key={h.id}>
                  <Td dataLabel="Host"><Link to={`${base}/${h.id}`} className="glodrik-strong">{h.name}</Link></Td>
                  <Td dataLabel="Address" className="glodrik-mono">{h.address}</Td>
                  <Td dataLabel="Port" className="glodrik-number">{h.port}</Td>
                  <Td dataLabel="From"><Origin manual={h.manual} sources={h.sources} /></Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    {mayEdit && (
                      <RowMenu name={h.name} items={[
                        { label: "Edit", onClick: () => navigate(`${base}/${h.id}/edit`) },
                        { label: "Delete", onClick: () => setDeleting(h), danger: true, disabled: h.sources.length > 0 && SOURCED },
                      ]} />
                    )}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </div>
      {hosts && hosts.length > 0 && (
        <TableFooter {...paging.footer} noun={["host", "hosts"]}
          notes={<>{search.trim() ? `Matching “${search.trim()}”, of ${hosts.length} in the inventory. ` : ""}{keysHelp.hint}</>} />
      )}
      {deleting && (
        <ConfirmModal title={`Delete host ${deleting.name}?`} confirm="Delete host"
          action={() => api.delete(`${base}/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); onChange(); }}>
          It leaves its groups. Past jobs keep their results for it.
        </ConfirmModal>
      )}
      {keysHelp.dialog}
    </>
  );
}

export function GroupsTab({ inventory, groups, onChange }: { inventory: Inventory; groups: Group[] | undefined; onChange: () => void }) {
  const navigate = useNavigate();
  const base = `/inventories/${inventory.id}/groups`;
  const mayEdit = can(inventory, "edit");
  const [search, setSearch] = useState("");
  const [deleting, setDeleting] = useState<Group | null>(null);
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (groups ?? []).filter((g) => !q || g.name.toLowerCase().includes(q)
      || g.sources.some((x) => x.name.toLowerCase().includes(q))).sort(byName);
  }, [groups, search]);
  const paging = usePaging(shown, search);
  const parents = (g: Group) => (groups ?? []).filter((p) => p.children.includes(g.name)).map((p) => p.name);
  const keysHelp = useListKeys({
    table: "table.glodrik-inventory-groups", search: "input[aria-label='Find a group']",
    onNew: mayEdit ? () => navigate(`${base}/new`) : undefined,
    actions: { e: (i) => { const g = paging.shown[i]; if (g && mayEdit) navigate(`${base}/${g.id}/edit`); } },
    help: [{ keys: ["e"], label: "Edit the group" }, ...(mayEdit ? [{ keys: ["n"], label: "New group" }] : [])],
  });
  return (
    <>
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Find a group" placeholder="Find a group by name or source" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
            </ToolbarItem>
            {mayEdit && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button icon={<PlusIcon />} onClick={() => navigate(`${base}/new`)}>Add group</Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        {groups && !groups.length ? (
          <EmptyState titleText="No groups yet" headingLevel="h2" variant="sm">
            <EmptyStateBody>Groups let templates and limits target several hosts by one name, with variables for all of them.</EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Groups" variant="compact" className="glodrik-inventory-groups">
            <Thead>
              <Tr>
                <Th>Group</Th><Th className="glodrik-number">Hosts</Th><Th>Child groups</Th><Th>In</Th>
                <Th className="glodrik-number">Priority</Th><Th>From</Th><Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((g) => {
                const inGroups = parents(g);
                return (
                  <Tr key={g.id}>
                    <Td dataLabel="Group">
                      {mayEdit ? <Link to={`${base}/${g.id}/edit`} className="glodrik-strong glodrik-mono">{g.name}</Link>
                        : <span className="glodrik-strong glodrik-mono" data-row-focus tabIndex={0}>{g.name}</span>}
                    </Td>
                    <Td dataLabel="Hosts" className="glodrik-number">{g.hosts.length}</Td>
                    <Td dataLabel="Child groups" className="glodrik-mono glodrik-small">{g.children.join(", ") || <span className="glodrik-muted">–</span>}</Td>
                    <Td dataLabel="In" className="glodrik-mono glodrik-small">{inGroups.join(", ") || <span className="glodrik-muted">–</span>}</Td>
                    <Td dataLabel="Priority" className="glodrik-number">{g.priority ?? <span className="glodrik-muted">–</span>}</Td>
                    <Td dataLabel="From"><Origin manual={g.manual} sources={g.sources} /></Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      {mayEdit && (
                        <RowMenu name={g.name} items={[
                          { label: "Edit", onClick: () => navigate(`${base}/${g.id}/edit`) },
                          { label: "Delete", onClick: () => setDeleting(g), danger: true, disabled: g.sources.length > 0 && SOURCED },
                        ]} />
                      )}
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
      </div>
      {groups && groups.length > 0 && (
        <TableFooter {...paging.footer} noun={["group", "groups"]}
          notes={<>{search.trim() ? `Matching “${search.trim()}”, of ${groups.length} in the inventory. ` : ""}{keysHelp.hint}</>} />
      )}
      {deleting && (
        <ConfirmModal title={`Delete group ${deleting.name}?`} confirm="Delete group"
          action={() => api.delete(`${base}/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); onChange(); }}>
          Its hosts and child groups stay in the inventory; they lose its variables. Templates or limits naming it
          no longer match anything.
        </ConfirmModal>
      )}
      {keysHelp.dialog}
    </>
  );
}

/** The inventory's own variables for "all" and those in effect with its sources'. Editing is a dialog: one field. */
export function VariablesTab({ inventory, onChange }: { inventory: Inventory; onChange: () => void }) {
  const [editing, setEditing] = useState(false);
  const own = inventory.vars;
  const effect = inventory.vars_in_effect ?? own;
  const differs = JSON.stringify(effect) !== JSON.stringify(own);
  return (
    <div className="glodrik-card-grid">
      <Card title="Its own variables" onEdit={can(inventory, "edit") ? () => setEditing(true) : undefined}>
        <Row term="For">every host, before its groups' and its own</Row>
        <Row term="Variables">
          {Object.keys(own).length ? <CodeBlock><CodeBlockCode>{JSON.stringify(own, null, 2)}</CodeBlockCode></CodeBlock>
            : <span className="glodrik-muted">None</span>}
        </Row>
      </Card>
      <Card title="In effect">
        <Row term="Layers">its own first, then each source's group_vars/all in source order, later ones winning</Row>
        <Row term="Variables">
          {!differs ? <span className="glodrik-muted">The same: no source sets any.</span>
            : <CodeBlock><CodeBlockCode>{JSON.stringify(effect, null, 2)}</CodeBlockCode></CodeBlock>}
        </Row>
      </Card>
      {editing && <VarsModal inventory={inventory} onClose={() => setEditing(false)} onDone={() => { setEditing(false); onChange(); }} />}
    </div>
  );
}

function VarsModal({ inventory, onClose, onDone }: { inventory: Inventory; onClose: () => void; onDone: () => void }) {
  const [text, setText] = useState(varsText(inventory.vars));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const vars = parseVars(text);
  async function save(e?: React.FormEvent) {
    e?.preventDefault();
    if (vars === null || busy) return;
    setBusy(true);
    setError(null);
    try {
      await api.patch(`/inventories/${inventory.id}`, { vars });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  return (
    <Modal isOpen onClose={busy ? undefined : onClose} variant="medium" aria-labelledby="vars-title">
      <ModalHeader title={`Variables of ${inventory.name}`} labelId="vars-title" />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-sm" />}
        <Form id="vars-form" onSubmit={save}>
          <VarsField id="inv-vars" value={text} onChange={setText} rows={12}
            help="JSON. For every host; groups', hosts' and the sources' variables win. Not secret." />
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="vars-form" isLoading={busy} isDisabled={busy || vars === null}>Save</Button>
        <Button variant="link" onClick={onClose} isDisabled={busy}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}
