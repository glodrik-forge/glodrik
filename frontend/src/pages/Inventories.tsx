import { useMemo, useState } from "react";
import { Link, useParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, EmptyState, EmptyStateBody, PageSection, SearchInput, Title, Toolbar,
  ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, type Host, type Inventory } from "../api";
import { useLoad } from "../components/useLoad";
import { useOwners } from "../owners";

export function InventoriesPage() {
  const inventories = useLoad((s) => api.get<Inventory[]>("/inventories", s), []);
  const owners = useOwners();
  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Inventories</Title>
      </PageSection>
      <PageSection isFilled>
        {inventories.error && <Alert variant="danger" isInline title={inventories.error} />}
        {inventories.data && !inventories.data.length ? (
          <EmptyState titleText="No inventories yet" headingLevel="h2">
            <EmptyStateBody>Inventories are created through the API for now.</EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Inventories" variant="compact">
            <Thead><Tr><Th>Name</Th><Th>Owner</Th><Th>Description</Th></Tr></Thead>
            <Tbody>
              {(inventories.data ?? []).map((i) => (
                <Tr key={i.id}>
                  <Td dataLabel="Name"><Link to={`/inventories/${i.id}`}>{i.name}</Link></Td>
                  <Td dataLabel="Owner">{owners.ownerLabel(i)}</Td>
                  <Td dataLabel="Description">{i.description}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </PageSection>
    </>
  );
}

export function InventoryPage() {
  const { id = "" } = useParams();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${id}`, s), [id]);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${id}/hosts`, s), [id]);
  const [search, setSearch] = useState("");
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (hosts.data ?? [])
      .filter((h) => !q || h.name.toLowerCase().includes(q) || h.address.toLowerCase().includes(q))
      .sort((a, b) => a.name.localeCompare(b.name, undefined, { numeric: true }));
  }, [hosts.data, search]);
  return (
    <>
      <PageSection>
        <Breadcrumb>
          <BreadcrumbItem><Link to="/inventories">Inventories</Link></BreadcrumbItem>
          <BreadcrumbItem isActive>{inventory.data?.name ?? "…"}</BreadcrumbItem>
        </Breadcrumb>
        <Title headingLevel="h1">{inventory.data?.name ?? "Inventory"}</Title>
        {inventory.data?.description && <p>{inventory.data.description}</p>}
      </PageSection>
      <PageSection isFilled>
        {(inventory.error || hosts.error) && <Alert variant="danger" isInline title={inventory.error ?? hosts.error} />}
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Search hosts" placeholder="Host name or address" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
            </ToolbarItem>
            <ToolbarItem align={{ default: "alignEnd" }}>
              <span className="sindri-muted">{shown.length} of {hosts.data?.length ?? 0} hosts</span>
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Hosts" variant="compact">
          <Thead><Tr><Th>Host</Th><Th>Address</Th><Th>Port</Th></Tr></Thead>
          <Tbody>
            {shown.map((h) => (
              <Tr key={h.id}>
                <Td dataLabel="Host"><Link to={`/inventories/${id}/hosts/${h.id}`}>{h.name}</Link></Td>
                <Td dataLabel="Address" className="sindri-mono">{h.address}</Td>
                <Td dataLabel="Port" className="sindri-number">{h.port}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </PageSection>
    </>
  );
}
