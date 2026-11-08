import { Link, useParams } from "react-router";
import {
  Alert, Flex, Grid, GridItem, Breadcrumb, BreadcrumbItem, Card, CardBody, CodeBlock, CodeBlockCode, DescriptionList,
  DescriptionListDescription, DescriptionListGroup, DescriptionListTerm, EmptyState, EmptyStateBody, PageSection,
  Title,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, type Host, type HostJob, type Inventory } from "../api";
import { ResultLabels } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { formatSeconds, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { GrafanaPanel } from "../components/GrafanaPanel";
import { StatsLink } from "../components/StatsLink";
import { DASHBOARDS, dashboardUrl, PANELS } from "../grafana";
import { useGrafanaOrg } from "../org";

/** A host and every job it took part in. Each job opens with only this host's output. */
export function HostPage() {
  const { inv = "", id = "" } = useParams();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const host = useLoad((s) => api.get<Host>(`/inventories/${inv}/hosts/${id}`, s), [inv, id]);
  const jobs = useLoad((s) => api.get<HostJob[]>(`/inventories/${inv}/hosts/${id}/jobs`, s), [inv, id]);
  const h = host.data;
  const grafanaOrg = useGrafanaOrg(inventory.data?.organization_id ?? null);
  const rows = jobs.data ?? [];
  const withFailures = rows.filter((r) => r.failed > 0 || r.unreachable > 0).length;
  const error = inventory.error ?? host.error ?? jobs.error;
  return (
    <>
      <PageSection>
        <Breadcrumb>
          <BreadcrumbItem><Link to="/inventories">Inventories</Link></BreadcrumbItem>
          <BreadcrumbItem><Link to={`/inventories/${inv}`}>{inventory.data?.name ?? "…"}</Link></BreadcrumbItem>
          <BreadcrumbItem isActive>{h?.name ?? "…"}</BreadcrumbItem>
        </Breadcrumb>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
          <Title headingLevel="h1">{h?.name ?? "Host"}</Title>
          {h && <StatsLink href={grafanaOrg === null ? null : dashboardUrl(DASHBOARDS.hosts, grafanaOrg, { inventory: inv, host: h.name })} />}
        </Flex>
      </PageSection>
      <PageSection>
        {error && <Alert variant="danger" isInline title={error} />}
        {h && (
          <Card isPlain>
            <CardBody>
              <DescriptionList isHorizontal isCompact columnModifier={{ lg: "2Col" }}>
                <DescriptionListGroup>
                  <DescriptionListTerm>Address</DescriptionListTerm>
                  <DescriptionListDescription className="sindri-mono">{h.address}:{h.port}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Jobs</DescriptionListTerm>
                  <DescriptionListDescription>
                    {rows.length}{withFailures ? `, ${withFailures} with failures` : ""}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                {Object.keys(h.vars).length > 0 && (
                  <DescriptionListGroup>
                    <DescriptionListTerm>Variables</DescriptionListTerm>
                    <DescriptionListDescription>
                      <CodeBlock><CodeBlockCode>{JSON.stringify(h.vars, null, 2)}</CodeBlockCode></CodeBlock>
                    </DescriptionListDescription>
                  </DescriptionListGroup>
                )}
              </DescriptionList>
            </CardBody>
          </Card>
        )}
      </PageSection>
      {h && rows.length > 0 && (
        <PageSection>
          <Grid hasGutter md={6}>
            <GridItem><GrafanaPanel panel={PANELS.hostResults} orgId={grafanaOrg} vars={{ inventory: inv, host: h.name }} /></GridItem>
            <GridItem><GrafanaPanel panel={PANELS.hostDuration} orgId={grafanaOrg} vars={{ inventory: inv, host: h.name }} /></GridItem>
          </Grid>
        </PageSection>
      )}
      <PageSection isFilled>
        <Title headingLevel="h2" size="lg">Jobs</Title>
        {jobs.data && !rows.length ? (
          <EmptyState titleText="No jobs yet" headingLevel="h3">
            <EmptyStateBody>
              Jobs show up here a few seconds after they finish. Delegated tasks count for the host they run for, as in
              Ansible's recap.
            </EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="sindri-panel">
            <Table aria-label="Jobs of this host" variant="compact">
              <Thead>
                <Tr><Th>Job</Th><Th>Status</Th><Th>Created</Th><Th modifier="wrap">Results on this host</Th>
                  <Th modifier="fitContent">Duration</Th></Tr>
              </Thead>
              <Tbody>
                {rows.map((r) => (
                  <Tr key={r.job.id}>
                    <Td dataLabel="Job">
                      <Link to={`/jobs/${r.job.id}?host=${encodeURIComponent(r.host)}`}>{r.job.template_name}</Link>
                    </Td>
                    <Td dataLabel="Status"><StatusLabel status={r.job.status} /></Td>
                    <Td dataLabel="Created">{formatTime(r.job.created_at)}</Td>
                    <Td dataLabel="Results on this host"><ResultLabels counts={r} /></Td>
                    <Td dataLabel="Duration" className="sindri-number">{formatSeconds(r.duration)}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        )}
      </PageSection>
    </>
  );
}
