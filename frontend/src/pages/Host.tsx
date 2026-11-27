import { useMemo } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Button, Flex, Card, CardBody, DescriptionList,
  DescriptionListDescription, DescriptionListGroup, DescriptionListTerm, EmptyState, EmptyStateBody, PageSection,
  Title,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { api, can, type Group, type Host, type HostJob, type Inventory } from "../api";
import { hostGroups } from "../groups";
import { Origin } from "./InventoryTabs";
import { HostVariables } from "./HostVars";
import { ResultLabels } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatSeconds, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { ChartCard, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { RESULT_LOOK, split } from "../components/Results";
import { useBreadcrumb } from "../breadcrumb";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";

const RESULTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"] as const;
const SHOWN_RUNS = 50;

/** The host's last runs (oldest first): its results in each, and how long it took; a bar opens that job
 * with only this host's output. */
function HostCharts({ host, rows }: { host: string; rows: HostJob[] }) {
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  const runs = useMemo(() => rows.slice(0, SHOWN_RUNS).reverse(), [rows]);
  const labels = runs.map((r) => new Date(r.job.created_at).toLocaleDateString(undefined, { day: "numeric", month: "short" }));
  const titles = runs.map((r) => `#${r.job.number} ${r.job.template_name}, ${formatTime(r.job.created_at)}`);
  const results = useMemo(() => RESULTS.map((k) => ({
    key: k, label: RESULT_LOOK[k].label, color: colors[k]!, data: runs.map((r) => split(r)[k]),
  })).filter((x) => x.data.some((n) => n > 0)), [runs, colors]);
  const durations = useMemo(() => [{ key: "duration", label: "Duration", color: t.accent, data: runs.map((r) => r.duration as number) }],
    [runs, t]);
  const open = (i: number) => {
    const r = runs[i];
    if (r) navigate(`/jobs/${r.job.id}?host=${encodeURIComponent(host)}`);
  };
  const title = `Last ${runs.length} run${runs.length === 1 ? "" : "s"}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-wide">
      <ChartCard title={`Results · ${title}`} legend={results.map((x) => ({ key: x.key, label: x.label, color: x.color }))}>
        <TimeBars label="Task results on this host per run; select a run for its output" labels={labels} titles={titles}
          series={results} height={190} onBarClick={(i) => open(i)} />
      </ChartCard>
      <ChartCard title={`Duration · ${title}`}>
        <Lines label="This host's duration per run" labels={labels} titles={titles} series={durations} height={190}
          format={(n) => formatSeconds(n)} />
      </ChartCard>
    </div>
  );
}

/** A host and every job it took part in. Each job opens with only this host's output. */
export function HostPage() {
  const { inv = "", id = "" } = useParams();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const host = useLoad((s) => api.get<Host>(`/inventories/${inv}/hosts/${id}`, s), [inv, id]);
  const jobs = useLoad((s) => api.get<HostJob[]>(`/inventories/${inv}/hosts/${id}/jobs`, s), [inv, id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  const navigate = useNavigate();
  const h = host.data;
  useBreadcrumb([{ label: inventory.data?.name ?? "…", to: `/inventories/${inv}` }, { label: h?.name ?? "…" }]);
  const auditLink = useAuditLink(h && inventory.data ? { id: h.id, name: h.name, organization_id: inventory.data.organization_id } : null);
  const inGroups = useMemo(() => (h ? hostGroups(h.name, groups.data ?? []) : []), [h, groups.data]);
  const rows = jobs.data ?? [];
  const paging = usePaging(rows);
  const withFailures = rows.filter((r) => r.failed > 0 || r.unreachable > 0).length;
  const error = inventory.error ?? host.error ?? jobs.error;
  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
          <KindTitle kind="host">{h?.name ?? "Host"}</KindTitle>
          {h && can(inventory.data, "edit") && (
            <Button icon={<PencilAltIcon />} onClick={() => navigate(`/inventories/${inv}/hosts/${h.id}/edit`)}>Edit host</Button>
          )}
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
                  <DescriptionListDescription className="glodrik-mono">{h.address}:{h.port}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>From</DescriptionListTerm>
                  <DescriptionListDescription><Origin manual={h.manual} sources={h.sources} /></DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Groups</DescriptionListTerm>
                  <DescriptionListDescription>
                    {inGroups.length ? (
                      <>
                        <span className="glodrik-tags">
                          {inGroups.map((x) => (
                            <span key={x.group.id} className="glodrik-tag glodrik-mono"
                              title={x.via ? `Through its child group ${x.via}` : undefined}>
                              {x.group.name}
                              {x.group.priority !== null && <span className="glodrik-muted"> · priority {x.group.priority}</span>}
                              {x.via && <span className="glodrik-muted"> · via {x.via}</span>}
                            </span>
                          ))}
                        </span>
                        {inGroups.length > 1 && (
                          <div className="glodrik-muted pf-v6-u-font-size-sm pf-v6-u-mt-xs">
                            In the order their variables apply: a later group wins. Child groups come after their
                            parents; on one level, the higher priority, then the name.
                          </div>
                        )}
                      </>
                    ) : <span className="glodrik-muted">none</span>}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Jobs</DescriptionListTerm>
                  <DescriptionListDescription>
                    {rows.length}{withFailures ? `, ${withFailures} with failures` : ""}
                  </DescriptionListDescription>
                </DescriptionListGroup>
              </DescriptionList>
            </CardBody>
          </Card>
        )}
      </PageSection>
      {h && inventory.data && groups.data && (
        <PageSection>
          <HostVariables inventoryVars={inventory.data.vars_in_effect ?? inventory.data.vars} groups={inGroups} own={h.vars} />
        </PageSection>
      )}
      {h && rows.length > 0 && (
        <PageSection>
          <HostCharts host={h.name} rows={rows} />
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
          <div className="glodrik-panel">
            <Table aria-label="Jobs of this host" variant="compact">
              <Thead>
                <Tr><Th>Job</Th><Th>Status</Th><Th>Created</Th><Th modifier="wrap">Results on this host</Th>
                  <Th modifier="fitContent">Duration</Th></Tr>
              </Thead>
              <Tbody>
                {paging.shown.map((r) => (
                  <Tr key={r.job.id}>
                    <Td dataLabel="Job">
                      <Link to={`/jobs/${r.job.id}?host=${encodeURIComponent(r.host)}`}>{r.job.template_name}</Link>
                    </Td>
                    <Td dataLabel="Status"><StatusLabel status={r.job.status} /></Td>
                    <Td dataLabel="Created">{formatTime(r.job.created_at)}</Td>
                    <Td dataLabel="Results on this host"><ResultLabels counts={r} /></Td>
                    <Td dataLabel="Duration" className="glodrik-number">{formatSeconds(r.duration)}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        )}
        {rows.length > 0 && (
          <TableFooter {...paging.footer}
            notes={rows.length >= 100 ? "The newest 100 jobs of this host" : undefined} />
        )}
        {h && <History title="Recent changes" owner="host" path={`/inventories/${inv}/hosts/${h.id}/history`} auditLink={auditLink} />}
      </PageSection>
    </>
  );
}
