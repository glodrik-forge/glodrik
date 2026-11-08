import { useEffect } from "react";
import { Link } from "react-router";
import { Alert, EmptyState, EmptyStateBody, PageSection, Title } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, FINISHED, shortCommit, type Job } from "../api";
import { StatusLabel } from "../components/StatusLabel";
import { formatDuration, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners } from "../owners";

export function JobsPage() {
  const { current: org } = useOrg();
  const jobs = useLoad((s) => (org ? api.get<Job[]>(`/jobs?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const owners = useOwners();
  const busy = (jobs.data ?? []).some((j) => !FINISHED.includes(j.status));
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
          <div className="sindri-panel">
            <Table aria-label="Jobs" variant="compact">
              <Thead>
                <Tr>
                  <Th>Template or project</Th>
                  <Th>Team</Th>
                  <Th>Status</Th>
                  <Th>Created</Th>
                  <Th>Launched by</Th>
                  <Th>Duration</Th>
                  <Th>Hosts</Th>
                  <Th>Commit</Th>
                </Tr>
              </Thead>
              <Tbody>
                {(jobs.data ?? []).map((j) => (
                  <Tr key={j.id}>
                    <Td dataLabel="Template"><Link to={`/jobs/${j.id}`}>{j.template_name}</Link>
                      {j.kind === "project_sync" && <span className="sindri-muted"> (sync)</span>}</Td>
                    <Td dataLabel="Team">{owners.teamLabel(j.team_id)}</Td>
                    <Td dataLabel="Status"><StatusLabel status={j.status} /></Td>
                    <Td dataLabel="Created">{formatTime(j.created_at)}</Td>
                    <Td dataLabel="Launched by">{j.launched_by ?? ""}</Td>
                    <Td dataLabel="Duration">{formatDuration(j.started_at, j.finished_at)}</Td>
                    <Td dataLabel="Hosts">{j.scope.length || ""}</Td>
                    <Td dataLabel="Commit" className="sindri-mono">{shortCommit(j.project_revision)}</Td>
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
