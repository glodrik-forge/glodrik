import { useEffect } from "react";
import { Link } from "react-router";
import { Alert, EmptyState, EmptyStateBody, PageSection, Title } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, FINISHED, shortCommit, type Job } from "../api";
import { StatusLabel } from "../components/StatusLabel";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatDuration, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { useTeamsShown } from "../teamsShown";

export function JobsPage() {
  const { current: org } = useOrg();
  const jobs = useLoad((s) => (org ? api.get<Job[]>(`/jobs?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const owners = useOwners();
  const showTeams = useTeamsShown();
  const all = jobs.data ?? [];
  const paging = usePaging(all);
  const busy = all.some((j) => !FINISHED.includes(j.status));
  // Refresh while jobs are pending or running.
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(jobs.reload, 3000);
    return () => clearInterval(t);
  }, [busy, jobs.reload]);

  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Jobs</Title>
      </PageSection>
      <PageSection isFilled>
        {jobs.error && <Alert variant="danger" isInline title={jobs.error} />}
        {jobs.data && !jobs.data.length ? (
          <EmptyState titleText="No jobs yet" headingLevel="h2">
            <EmptyStateBody>Launch a template to run a job.</EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Table aria-label="Jobs" variant="compact">
              <Thead>
                <Tr>
                  <Th>Template or project</Th>
                  {showTeams && <Th>Team</Th>}
                  <Th>Status</Th>
                  <Th>Created</Th>
                  <Th>Launched by</Th>
                  <Th>Duration</Th>
                  <Th>Hosts</Th>
                  <Th>Commit</Th>
                </Tr>
              </Thead>
              <Tbody>
                {paging.shown.map((j) => (
                  <Tr key={j.id}>
                    <Td dataLabel="Template"><Link to={`/jobs/${j.id}`}>{j.template_name}</Link>
                      {j.kind === "project_sync" && <span className="glodrik-muted"> (sync)</span>}
                      {j.kind === "inventory_sync" && <span className="glodrik-muted"> (inventory sync)</span>}</Td>
                    {showTeams && <Td dataLabel="Team">{owners.teamLabel(j.team_id)}</Td>}
                    <Td dataLabel="Status"><StatusLabel status={j.status} /></Td>
                    <Td dataLabel="Created">{formatTime(j.created_at)}</Td>
                    <Td dataLabel="Launched by">{j.launched_by ?? ""}</Td>
                    <Td dataLabel="Duration">{formatDuration(j.started_at, j.finished_at)}</Td>
                    <Td dataLabel="Hosts">{j.scope.length || ""}</Td>
                    <Td dataLabel="Commit" className="glodrik-mono">{shortCommit(j.project_revision)}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        )}
        {all.length > 0 && (
          <TableFooter {...paging.footer} noun={["job", "jobs"]}
            notes={all.length >= 200 ? "The newest 200 jobs; older ones are on their projects' Job runs tab" : undefined} />
        )}
      </PageSection>
    </>
  );
}
