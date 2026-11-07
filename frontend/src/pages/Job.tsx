import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Button, Card, CardBody, CodeBlock, CodeBlockCode, DescriptionList, DescriptionListDescription,
  DescriptionListGroup, DescriptionListTerm, Flex, PageSection, Switch, Title,
} from "@patternfly/react-core";
import { LogViewer } from "@patternfly/react-log-viewer";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import { api, FINISHED, getToken, type Job, type JobEvent, type Template } from "../api";
import { StatusLabel } from "../components/StatusLabel";
import { formatDuration, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { streamEvents } from "../sse";
import { pathLabel } from "../tree";

/** Events arrive in counter order; keep them sorted and without duplicates anyway. */
function addEvents(prev: JobEvent[], more: JobEvent[]): JobEvent[] {
  const seen = new Set(prev.map((e) => e.counter));
  const add = more.filter((e) => !seen.has(e.counter));
  if (!add.length) return prev;
  return [...prev, ...add].sort((a, b) => a.counter - b.counter);
}

export function JobPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const job = useLoad((s) => api.get<Job>(`/jobs/${id}`, s), [id]);
  const templateId = job.data?.template_id;
  const template = useLoad((s) => (templateId ? api.get<Template>(`/templates/${templateId}`, s)
    : Promise.resolve(undefined)), [templateId]);
  const [events, setEvents] = useState<JobEvent[]>([]);
  const [streamError, setStreamError] = useState<string | null>(null);
  const [follow, setFollow] = useState(true);
  const [now, setNow] = useState(Date.now());
  const finished = job.data ? FINISHED.includes(job.data.status) : false;

  // Live output: stored events first, then new ones as they're stored.
  useEffect(() => {
    setEvents([]);
    const ctl = new AbortController();
    streamEvents(`/api/jobs/${id}/events/stream`, getToken() ?? "", (m) => {
      if (m.event === "job_event") setEvents((prev) => addEvents(prev, [JSON.parse(m.data)]));
      if (m.event === "end") job.reload();
    }, ctl.signal).catch((e) => setStreamError(e instanceof Error ? e.message : String(e)));
    return () => ctl.abort();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [id]);

  // Status and duration while the job runs.
  useEffect(() => {
    if (!job.data || finished) return;
    const t = setInterval(() => { job.reload(); setNow(Date.now()); }, 2000);
    return () => clearInterval(t);
  }, [job.data, finished, job.reload]);

  const lines = useMemo(() => events.flatMap((e) => (e.stdout ? e.stdout.split(/\r?\n/) : [])), [events]);

  async function relaunch() {
    if (!job.data?.template_id) return;
    const next = await api.post<Job>(`/templates/${job.data.template_id}/launch`, {});
    navigate(`/jobs/${next.id}`);
  }

  const j = job.data;
  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsCenter" }}>
          <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
            <Title headingLevel="h1">{j ? j.template_name : "Job"}</Title>
            {j && <StatusLabel status={j.status} />}
          </Flex>
          {j?.template_id && (
            <Button variant="secondary" icon={<RedoIcon />} onClick={relaunch}>Launch again</Button>
          )}
        </Flex>
      </PageSection>
      <PageSection>
        {job.error && <Alert variant="danger" isInline title={job.error} />}
        {j?.error && (
          <Alert variant="danger" isInline title="The job couldn't run">
            <CodeBlock><CodeBlockCode>{j.error}</CodeBlockCode></CodeBlock>
          </Alert>
        )}
        {j && (
          <Card isPlain>
            <CardBody>
              <DescriptionList isHorizontal isCompact columnModifier={{ lg: "2Col" }}>
                <DescriptionListGroup>
                  <DescriptionListTerm>Created</DescriptionListTerm>
                  <DescriptionListDescription>{formatTime(j.created_at)}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Duration</DescriptionListTerm>
                  <DescriptionListDescription>{formatDuration(j.started_at, j.finished_at, now) || "not started"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Hosts in scope</DescriptionListTerm>
                  <DescriptionListDescription>{j.scope.length ? j.scope.join(", ") : "–"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Limit</DescriptionListTerm>
                  <DescriptionListDescription>{j.limit || "–"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Return code</DescriptionListTerm>
                  <DescriptionListDescription>{j.rc ?? "–"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Worker</DescriptionListTerm>
                  <DescriptionListDescription>{j.worker ?? "–"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>EE digest</DescriptionListTerm>
                  <DescriptionListDescription className="sindri-mono">{j.ee_digest ?? "–"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Template</DescriptionListTerm>
                  <DescriptionListDescription>
                    {template.data ? (
                      <Link to={template.data.folder_id ? `/templates?folder=${template.data.folder_id}` : "/templates"}>
                        {pathLabel([...template.data.folder_path, template.data.name])}
                      </Link>
                    ) : j.template_id ? j.template_name : `${j.template_name} (deleted)`}
                  </DescriptionListDescription>
                </DescriptionListGroup>
              </DescriptionList>
            </CardBody>
          </Card>
        )}
      </PageSection>
      <PageSection isFilled>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h2" size="lg">Output</Title>
          <Switch id="follow" label="Follow" isChecked={follow} onChange={(_e, v) => setFollow(v)} />
        </Flex>
        {streamError && <Alert variant="warning" isInline title={`Live output stopped: ${streamError}`} />}
        <LogViewer data={lines.length ? lines : [finished ? "(no output)" : "Waiting for output…"]}
          hasLineNumbers height={600} theme="dark" isTextWrapped
          scrollToRow={follow ? lines.length : undefined} />
      </PageSection>
    </>
  );
}
