import { useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, Flex, PageSection, SearchInput, Title, Toolbar,
  ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, type Host, type Inventory } from "../api";
import { useLoad } from "../components/useLoad";
import { TableFooter, usePaging } from "../components/TableFooter";
import { AccessModal } from "../components/Access";
import { useOwners } from "../owners";

export function InventoryPage() {
  const { id = "" } = useParams();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${id}`, s), [id]);
  const owners = useOwners();
  const [access, setAccess] = useState(false);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${id}/hosts`, s), [id]);
  const [search, setSearch] = useState("");
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (hosts.data ?? [])
      .filter((h) => !q || h.name.toLowerCase().includes(q) || h.address.toLowerCase().includes(q))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  }, [hosts.data, search]);
  const paging = usePaging(shown, search);
  return (
    <>
      <PageSection>
        <Breadcrumb>
          <BreadcrumbItem><Link to="/inventories">Inventories</Link></BreadcrumbItem>
          <BreadcrumbItem isActive>{inventory.data?.name ?? "…"}</BreadcrumbItem>
        </Breadcrumb>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">{inventory.data?.name ?? "Inventory"}</Title>
          {inventory.data && <Button variant="secondary" onClick={() => setAccess(true)}>Access</Button>}
        </Flex>
        {inventory.data && <p className="glodrik-muted">Owner: {owners.ownerLabel(inventory.data)}</p>}
        {inventory.data?.description && <p>{inventory.data.description}</p>}
        {access && inventory.data && (
          <AccessModal onClose={() => setAccess(false)}
            scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
              ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
            scope={{ type: "inventory", id: id, name: inventory.data.name, organizationId: inventory.data.organization_id,
              canAdmin: can(inventory.data, "admin") }} />
        )}
      </PageSection>
      <PageSection isFilled>
        {(inventory.error || hosts.error) && <Alert variant="danger" isInline title={inventory.error ?? hosts.error} />}
        <div className="glodrik-panel">
          <Toolbar>
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Search hosts" placeholder="Host name or address" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
              </ToolbarItem>
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Hosts" variant="compact">
            <Thead><Tr><Th>Host</Th><Th>Address</Th><Th>Port</Th></Tr></Thead>
            <Tbody>
              {paging.shown.map((h) => (
                <Tr key={h.id}>
                  <Td dataLabel="Host"><Link to={`/inventories/${id}/hosts/${h.id}`}>{h.name}</Link></Td>
                  <Td dataLabel="Address" className="glodrik-mono">{h.address}</Td>
                  <Td dataLabel="Port" className="glodrik-number">{h.port}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </div>
        {hosts.data && (
          <TableFooter {...paging.footer} noun={["host", "hosts"]}
            notes={search.trim() ? `Matching “${search.trim()}”, of ${hosts.data.length} in the inventory` : undefined} />
        )}
      </PageSection>
    </>
  );
}
