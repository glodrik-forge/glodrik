// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useMemo } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { Alert, Button, Flex, EmptyState, EmptyStateBody, PageSection, Title } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { api, can, type Credential, type Gateway, type Group, type Host, type HostJob, type Inventory } from "../api";
import { Card, Row } from "../components/DetailCard";
import { CredentialLink } from "../components/CredentialIcon";
import "./project-detail.css";
import { hostGroups } from "../groups";
import { Origin } from "./InventoryTabs";
import { HostVariables } from "./HostVars";
import { ResultLabels } from "../components/Results";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatDate, formatSeconds, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { ChartTone, ChartCard, Lines, statusColors, TimeBars, useChartTokens } from "../charts";
import { RESULT_LOOK, split } from "../components/Results";
import { useBreadcrumb } from "../breadcrumb";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { useSort } from "../components/useSort";

const RESULTS = ["ok", "changed", "failed", "ignored", "unreachable", "skipped"] as const;
const SHOWN_RUNS = 50;

/** The host's last runs (oldest first): its results in each, and how long it took; a bar opens that job
 * with only this host's output. */
function HostCharts({ host, rows }: { host: string; rows: HostJob[] }) {
  const navigate = useNavigate();
  const t = useChartTokens();
  const colors = statusColors(t);
  const runs = useMemo(() => rows.slice(0, SHOWN_RUNS).reverse(), [rows]);
  const labels = runs.map((r) => formatDate(r.job.created_at, { year: false }));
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
  const { sorted, th } = useSort(rows, {
    job: (r) => r.job.number, status: (r) => r.job.status, created: (r) => -new Date(r.job.created_at).getTime(),
    results: (r) => r.failed + r.unreachable, duration: (r) => r.duration,
  });
  const paging = usePaging(sorted);
  const withFailures = rows.filter((r) => r.failed > 0 || r.unreachable > 0).length;
  const error = inventory.error ?? host.error ?? jobs.error;
  // Its own connection, as the form sets it (null: not visible to you).
  const credId = h?.credential_id, gwId = h?.gateway_id;
  const cred = useLoad((s) => (credId ? api.get<Credential>(`/credentials/${credId}`, s).catch(() => null) : Promise.resolve(undefined)), [credId]);
  const gw = useLoad((s) => (gwId ? api.get<Gateway>(`/gateways/${gwId}`, s).catch(() => null) : Promise.resolve(undefined)), [gwId]);
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {h && (
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
            <div className="glodrik-project-title">
              <KindTitle kind="host">{h.name}</KindTitle>
              <div className="glodrik-muted glodrik-project-path">
                Inventory: <Link to={`/inventories/${inv}`} className="glodrik-folder-link glodrik-inline">{inventory.data?.name ?? "…"}</Link>
              </div>
            </div>
            {can(inventory.data, "edit") && (
              <Button icon={<PencilAltIcon />} onClick={() => navigate(`/inventories/${inv}/hosts/${h.id}/edit`)}>Edit host</Button>
            )}
          </Flex>
        )}
      </PageSection>
      <PageSection>
        {error && <Alert variant="danger" isInline title={error} />}
        {h && (
          // The form's sections as cards, in its order.
          <div className="glodrik-card-grid glodrik-card-grid-even">
            <Card title="General">
              <Row term="Address"><span className="glodrik-mono">{h.address}:{h.port}</span></Row>
              <Row term="From"><Origin manual={h.manual} sources={h.sources} /></Row>
              <Row term="Groups">
                {inGroups.length ? (
                  <span className="glodrik-tags">
                    {inGroups.map((x) => (
                      <span key={x.group.id} className="glodrik-tag"
                        title={x.via ? `Through its child group ${x.via}` : undefined}>
                        {x.group.name}
                        {x.group.priority !== null && <span className="glodrik-muted"> · priority {x.group.priority}</span>}
                        {x.via && <span className="glodrik-muted"> · via {x.via}</span>}
                      </span>
                    ))}
                  </span>
                ) : none("none")}
              </Row>
              <Row term="Jobs">{rows.length}{withFailures ? `, ${withFailures} with failures` : ""}</Row>
            </Card>
            <Card title="Connection">
              <Row term="Machine credential">
                {cred.data ? <CredentialLink c={cred.data} />
                  : cred.data === null ? none("not visible to you") : credId ? "…" : none("None: from its groups, the template, team or organization")}
              </Row>
              <Row term="Gateway">
                {gw.data ? <span>{gw.data.name}: <span className="glodrik-mono">{gw.data.address}</span></span>
                  : gw.data === null ? none("not visible to you") : gwId ? "…" : none("None: from its groups, else a direct connection")}
              </Row>
            </Card>
          </div>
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
      <ChartTone tone="infra"><PageSection isFilled>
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
                <Tr><Th sort={th("job")}>Job</Th><Th sort={th("status")}>Status</Th><Th sort={th("created")}>Created</Th><Th sort={th("results")} modifier="wrap">Results on this host</Th>
                  <Th sort={th("duration")} modifier="fitContent">Duration</Th></Tr>
              </Thead>
              <Tbody>
                {paging.shown.map((r) => (
                  <Tr key={r.job.id}>
                    <Td dataLabel="Job">
                      <Link to={`/jobs/${r.job.id}?host=${encodeURIComponent(r.host)}`} className="glodrik-name-link">{r.job.template_name}</Link>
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
      </PageSection></ChartTone>
    </>
  );
}
