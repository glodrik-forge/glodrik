// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A template's page (/templates/:id), like the project's: a header with its last job, Launch, Edit and a menu,
// and the tabs Details (charts, then cards), Survey, Variables (TemplateVariables.tsx), Jobs, Schedules, Notifications,
// Permissions and Statistics (?tab=).

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Flex,
  MenuToggle,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
  Tooltip,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  can,
  FINISHED,
  type Folder,
  type Named,
  type Project,
  type ProjectStats,
  type Prompt,
  type Template,
} from "../api";
import { DurationCard, dayList, OutcomeCard } from "../components/ActivityCharts";
import { CredentialsCard } from "../components/CredentialsCard";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { SmallTag } from "../components/FormCard";
import { formatAgo, formatSeconds, formatTime, recentDays, TIME_ZONE } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { PROMPT_LABELS } from "../components/LaunchPrompts";
import { LiveUpdates } from "../components/LiveUpdates";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { SchedulesList } from "../components/SchedulesList";
import { StatusLabel } from "../components/StatusLabel";
import { useLaunch } from "../components/SurveyWizard";
import { LIVE_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { VarsView } from "../components/VarsField";
import { type Owners, useOwners } from "../owners";
import { branchLabel } from "../projects";
import { jobTypeLabel, RUN_OPTION_LABELS, splitTags, VERBOSITY_LABELS } from "../runOptions";
import { useTeamsShown } from "../teamsShown";
import { placeLabel } from "../tree";
import { CopyTemplateModal, DeleteModal, MoveModal } from "./FolderModals";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { StatsTab } from "./ProjectStats";
import { SurveyOverview } from "./SurveyOverview";
import { TemplateHostRequestsCard } from "./TemplateHostRequests";
import { TemplateVariables } from "./TemplateVariables";
import { TemplateWebhookCard } from "./TemplateWebhook";
import "./project-detail.css";
import { useBreadcrumb } from "../breadcrumb";
import { ErrorPage } from "../components/ErrorPage";
import { KindTitle } from "../components/KindTitle";
import { failedLoad } from "../errorPages";

const TABS = [
  "details",
  "survey",
  "variables",
  "jobs",
  "schedules",
  "notifications",
  "permissions",
  "stats",
] as const; // the project's order, the survey and variables
type TabKey = (typeof TABS)[number];
const REFRESH_MS = 2000;

/** A place in the templates' tree, as its URL: a folder, a team's top level, or with teams hidden
 * (src/teamsShown.ts) the root without subfolders. */
export const placeUrl = (t: { team_id: string; folder_id: string | null }, showTeams: boolean) =>
  t.folder_id
    ? `/templates?folder=${t.folder_id}`
    : showTeams
      ? `/templates?team=${t.team_id}`
      : "/templates?sub=0";

function JobCard({
  t,
  project,
  inventory,
  owners,
  onEdit,
}: {
  t: Template;
  project: Project | null | undefined;
  inventory: Named | null | undefined;
  owners: Owners;
  onEdit?: () => void;
}) {
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  return (
    <Card title="Job" onEdit={onEdit}>
      <Row term="Project">
        {project ? (
          <KindLink kind="project" to={`/projects/${project.id}`}>
            {project.name}
          </KindLink>
        ) : project === null ? (
          none("not visible to you")
        ) : (
          "…"
        )}
      </Row>
      <Row term="Playbook">
        <span className="glodrik-mono">{t.playbook}</span>
      </Row>
      <Row term="Branch">
        {t.branch ? (
          <>
            <span className="glodrik-chip glodrik-mono">{t.branch}</span>{" "}
            <span className="glodrik-muted">its own: every launch syncs it first</span>
          </>
        ) : project?.kind === "git" ? (
          <>
            <span className="glodrik-mono">{branchLabel(project)}</span>{" "}
            <span className="glodrik-muted">(the project's)</span>
          </>
        ) : project ? (
          none("none: a local directory")
        ) : (
          none("the project's")
        )}
      </Row>
      <Row term="Inventory">
        {!t.inventory_id ? (
          none("chosen at launch")
        ) : inventory ? (
          <KindLink kind="inventory" to={`/inventories/${inventory.id}`}>
            {inventory.name}
          </KindLink>
        ) : inventory === null ? (
          none("not visible to you")
        ) : (
          "…"
        )}
      </Row>
      <Row term="Limit">
        <span className="glodrik-mono">{t.limit}</span>
      </Row>
      <Row term="Simultaneous jobs">
        <SettingStatus enabled={t.allow_simultaneous} />
      </Row>
      <Row term="Fact cache">
        <SettingStatus enabled={t.fact_cache} />
      </Row>
      <Row term="Strict scope">
        <SettingStatus enabled={t.strict_scope} />
      </Row>
      <Row term="Webhooks">
        <SettingStatus enabled={t.webhook_enabled} />
        {t.webhook_enabled &&
          (t.webhook_secret_count ? (
            <Link to="?tab=permissions">
              {t.webhook_secret_count} webhook secret{t.webhook_secret_count === 1 ? "" : "s"}
            </Link>
          ) : (
            <Link to="?tab=permissions" className="glodrik-warning-text">
              no webhook secret yet: calls are refused
            </Link>
          ))}
      </Row>
      <Row term="Host requests">
        <SettingStatus enabled={t.host_requests_enabled} />
        {t.host_requests_enabled && (
          <Link to="?tab=permissions">
            {t.host_request_auth === "certificate" ? "client certificate" : "token"}
          </Link>
        )}
      </Row>
      <Row term="Delegate hosts">
        {t.delegate_hosts.length ? (
          <span className="glodrik-tags">
            {t.delegate_hosts.map((h) => (
              <span key={h} className="glodrik-tag glodrik-mono">
                {h}
              </span>
            ))}
          </span>
        ) : (
          none("none")
        )}
      </Row>
      <Row term="Execution environment">
        {t.effective_execution_environment_id ? (
          <span>
            <KindLink
              kind="execution_environment"
              to={`/environments/${t.effective_execution_environment_id}`}
              className="glodrik-mono glodrik-break"
            >
              {t.ee_image}
            </KindLink>
            {t.execution_environment_from && t.execution_environment_from !== "template" && (
              <>
                {" "}
                <SmallTag>{owners.inheritedTag(t.execution_environment_from, t.team_id)}</SmallTag>
              </>
            )}
          </span>
        ) : (
          none("None: set one, or a default")
        )}
      </Row>
      <Row term="Timeout">
        {t.timeout_seconds ? formatSeconds(t.timeout_seconds) : none("no limit")}
      </Row>
      <Row term="Prompt on launch">
        {t.prompts.length ? (
          <span className="glodrik-tags">
            {(Object.keys(PROMPT_LABELS) as Prompt[])
              .filter((p) => t.prompts.includes(p))
              .map((p) => (
                <span key={p} className="glodrik-tag">
                  {PROMPT_LABELS[p]}
                </span>
              ))}
          </span>
        ) : (
          none("nothing")
        )}
      </Row>
    </Card>
  );
}

/** ansible-playbook's options, as the form's Run options card sets them. */
function RunOptionsCard({ t, onEdit }: { t: Template; onEdit?: () => void }) {
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  const tags = (value: string, empty: string) =>
    value ? (
      <span className="glodrik-tags">
        {splitTags(value).map((tag) => (
          <span key={tag} className="glodrik-tag glodrik-mono">
            {tag}
          </span>
        ))}
      </span>
    ) : (
      none(empty)
    );
  return (
    <Card title="Run options" onEdit={onEdit}>
      <Row term={RUN_OPTION_LABELS.check_mode}>{jobTypeLabel(t.check_mode)}</Row>
      <Row term={RUN_OPTION_LABELS.job_tags}>{tags(t.job_tags, "None: every task")}</Row>
      <Row term={RUN_OPTION_LABELS.skip_tags}>{tags(t.skip_tags, "None")}</Row>
      <Row term={RUN_OPTION_LABELS.diff_mode}>
        <SettingStatus enabled={t.diff_mode} />
      </Row>
      <Row term={RUN_OPTION_LABELS.verbosity}>{VERBOSITY_LABELS[t.verbosity]}</Row>
      <Row term={RUN_OPTION_LABELS.forks}>
        {t.forks || none("Default: the project's ansible.cfg, else 5")}
      </Row>
      <Row term={RUN_OPTION_LABELS.start_at_task}>
        {t.start_at_task ? (
          <span className="glodrik-mono">{t.start_at_task}</span>
        ) : (
          none("None: the first task")
        )}
      </Row>
      <Row term={RUN_OPTION_LABELS.force_handlers}>
        <SettingStatus enabled={t.force_handlers} />
      </Row>
      <Row term={RUN_OPTION_LABELS.become}>
        <SettingStatus enabled={t.become} />
      </Row>
    </Card>
  );
}

/** The Details tab's charts, as the project's (DetailsActivity): its jobs of the last 30 days, how they ended and
 * how long they took; a day or Open list opens them on the Jobs tab. */
function TemplateActivity({ t, now }: { t: Template; now: number }) {
  const navigate = useNavigate();
  const span = recentDays(30, now);
  const query = new URLSearchParams({
    template: t.id,
    tz: TIME_ZONE,
    start: new Date(span.start).toISOString(),
    end: new Date(span.end).toISOString(),
  });
  const jobs = useLoad(
    (signal) => api.get<ProjectStats["days"]>(`/job-runs/activity?${query}`, signal),
    [query.toString()],
  );
  const days = dayList(jobs.data, span.start, span.end);
  const jobsTab = (period: { start: number; end: number }, status?: string | null) =>
    `/templates/${t.id}?${new URLSearchParams({ tab: "jobs", from: String(period.start), to: String(period.end), ...(status ? { status } : {}) })}`;
  const link = { to: jobsTab(span), list: "jobs of this template" };
  return (
    <>
      {jobs.error && <Alert variant="danger" isInline title={jobs.error} />}
      <div className="glodrik-stats-row glodrik-stats-row-two">
        <OutcomeCard
          title="Job outcomes"
          subtitle="Last 30 days"
          label="Job outcomes per day"
          days={days}
          link={link}
          height={136}
          onDay={(day, status) => navigate(jobsTab(day, status))}
        />
        <DurationCard
          title="Job duration"
          subtitle="Last 30 days"
          label="Typical job duration per day"
          days={days}
          link={link}
          height={136}
        />
      </div>
    </>
  );
}

export function TemplatePage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const showTeams = useTeamsShown();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "")
    ? (params.get("tab") as TabKey)
    : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const template = useLoad((s) => api.get<Template>(`/templates/${id}`, s), [id]);
  const t = template.data;
  useBreadcrumb(
    [{ label: t?.name ?? "…" }],
    t ? { label: "Templates", to: placeUrl(t, showTeams) } : undefined,
  );
  const project = useLoad(
    (s) =>
      t
        ? api.get<Project>(`/projects/${t.project_id}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [t?.project_id],
  );
  const inventory = useLoad(
    (s) =>
      t?.inventory_id
        ? api.get<Named>(`/inventories/${t.inventory_id}`, s).catch(() => null)
        : Promise.resolve(undefined),
    [t?.inventory_id],
  );
  const organizationId = t ? owners.team(t.team_id)?.organization_id : undefined;
  const folders = useLoad(
    (s) =>
      organizationId
        ? api.get<Folder[]>(`/folders?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const [dialog, setDialog] = useState<"copy" | "move" | "delete" | null>(null);
  const [live, setLive] = useState(true);
  const [menu, setMenu] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const auditLink = useAuditLink(
    t && organizationId ? { id: t.id, name: t.name, organization_id: organizationId } : null,
  );
  const edit = t && can(t, "edit") ? () => navigate(`/templates/${t.id}/edit`) : undefined;
  // As the project's page: live on Details, where the toggle is (Jobs has its own); on other tabs only while its
  // last job runs, for the header.
  const running = !!t?.last_job && !FINISHED.includes(t.last_job.status);
  const [now, setNow] = useState(Date.now);
  const interval = running ? REFRESH_MS : LIVE_REFRESH_MS;
  useLiveRefresh(Boolean(t) && (tab === "details" ? live : running), interval, () => {
    template.reload();
    setNow(Date.now());
  });

  const launcher = useLaunch((_t, message) => setLaunchError(message));
  const launch = () => {
    if (t) {
      setLaunchError(null);
      launcher.launch(t);
    }
  };

  const failed = failedLoad(template);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(template.error || launchError) && (
          <Alert
            variant="danger"
            isInline
            title={template.error ?? `Launch failed: ${launchError}`}
            className="pf-v6-u-my-sm"
          />
        )}
        {t && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="template">{t.name}</KindTitle>
                {t.last_job && (
                  <StatusLabel
                    status={t.last_job.status}
                    onClick={() => navigate(`/jobs/${t.last_job!.id}`)}
                  />
                )}
              </Flex>
              {t.description && <p className="glodrik-project-description">{t.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Folder:{" "}
                <Link to={placeUrl(t, showTeams)} className="glodrik-folder-link glodrik-inline">
                  {placeLabel(owners.teamLabel(t.team_id), t.folder_path, showTeams)}
                </Link>
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {(tab === "details" || tab === "jobs") && (
                  <LiveUpdates
                    active={live}
                    interval={tab === "jobs" ? JOBS_LIVE_MS : interval}
                    onToggle={() => setLive((value) => !value)}
                  />
                )}
                {can(t, "run") && (
                  <Button icon={<PlayIcon />} onClick={launch}>
                    Launch
                  </Button>
                )}
                {edit && (
                  <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                    Edit template
                  </Button>
                )}
                {can(t, "edit") && (
                  <Dropdown
                    isOpen={menu}
                    onOpenChange={setMenu}
                    popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="plain"
                        className="glodrik-kebab"
                        aria-label="More actions"
                        isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}
                      >
                        <EllipsisVIcon />
                      </MenuToggle>
                    )}
                  >
                    <DropdownList>
                      {!t.built_in && (
                        <DropdownItem
                          onClick={() => {
                            setMenu(false);
                            setDialog("copy");
                          }}
                        >
                          Copy template
                        </DropdownItem>
                      )}
                      <DropdownItem
                        onClick={() => {
                          setMenu(false);
                          setDialog("move");
                        }}
                      >
                        Move template
                      </DropdownItem>
                      <DropdownItem
                        isDanger
                        isAriaDisabled={Boolean(t.built_in)}
                        tooltipProps={
                          t.built_in
                            ? { content: "Pre-defined templates can't be deleted" }
                            : undefined
                        }
                        onClick={() => {
                          setMenu(false);
                          setDialog("delete");
                        }}
                      >
                        Delete template
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {t.last_job ? (
                  <>
                    Last launched{" "}
                    <Tooltip content={formatTime(t.last_job.created_at)}>
                      <span tabIndex={0}>{formatAgo(t.last_job.created_at)}</span>
                    </Tooltip>
                    {" · "}
                    <span className="glodrik-mono">{t.playbook}</span>
                  </>
                ) : (
                  <>
                    Not launched yet · <span className="glodrik-mono">{t.playbook}</span>
                  </>
                )}
              </div>
            </div>
          </Flex>
        )}
        {t && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => setTab(k as TabKey)}
            aria-label="Template"
            className="glodrik-project-tabs"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="survey" title={<TabTitleText>Survey</TabTitleText>} />
            <Tab eventKey="variables" title={<TabTitleText>Variables</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />
            {!!organizationId && (
              <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
            )}
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      {t && (
        <PageSection isFilled>
          {tab === "details" && (
            <div className="glodrik-project-details" key={t.id}>
              <TemplateActivity t={t} now={now} />
              <div className="glodrik-card-grid">
                <JobCard
                  t={t}
                  project={project.data}
                  inventory={inventory.data}
                  owners={owners}
                  onEdit={edit}
                />
                <div className="glodrik-card-column">
                  <RunOptionsCard t={t} onEdit={edit} />
                  {organizationId && (
                    <CredentialsCard t={t} organizationId={organizationId} onEdit={edit} />
                  )}
                  <Card
                    title="Extra variables"
                    onEdit={edit}
                    after={
                      Object.keys(t.extra_vars).length ? (
                        <VarsView vars={t.extra_vars} />
                      ) : (
                        <span className="glodrik-muted">None</span>
                      )
                    }
                  />
                </div>
              </div>
              <History
                title="Recent changes"
                owner="template"
                path={`/templates/${t.id}/history`}
                auditLink={auditLink}
                refresh={now}
              />
            </div>
          )}
          {tab === "survey" && (
            <SurveyOverview
              key={t.id}
              t={t}
              onEdit={
                edit && !t.built_in ? () => navigate(`/templates/${t.id}/survey/edit`) : undefined
              }
              onChange={template.reload}
            />
          )}
          {tab === "variables" && <TemplateVariables key={t.id} t={t} />}
          {tab === "permissions" && organizationId && (
            <>
              <PermissionsView
                organizationName={owners.organizations.find((o) => o.id === organizationId)?.name}
                scope={{
                  type: "template",
                  id: t.id,
                  name: t.name,
                  organizationId,
                  canAdmin: can(t, "admin"),
                }}
              >
                <TemplateWebhookCard t={t} project={project.data} onChange={template.reload} />
                <TemplateHostRequestsCard t={t} onChange={template.reload} />
              </PermissionsView>
              <History
                title="Recent changes"
                owner="template"
                path={`/templates/${t.id}/history?topic=access`}
                auditLink={auditLink}
              />
            </>
          )}
          {tab === "jobs" && (
            <JobRunsTab
              scope={{ kind: "template", template: t, project: project.data ?? undefined }}
              live={live}
            />
          )}
          {tab === "schedules" && (
            <SchedulesList
              scope={{ kind: "template", id: t.id }}
              mayCreate={can(t, "run")}
              history={{ path: `/templates/${t.id}/history`, owner: "template", auditLink }}
            />
          )}
          {tab === "notifications" && organizationId && (
            <NotificationsTab
              scope={{ type: "template", id: t.id }}
              organizationId={organizationId}
              ownerTeam={t.team_id}
              canEdit={can(t, "edit")}
              history={{ path: `/templates/${t.id}/history`, owner: "template", auditLink }}
            />
          )}
          {tab === "stats" && (
            <StatsTab
              scope={{ kind: "template", template: t, project: project.data ?? undefined }}
            />
          )}
        </PageSection>
      )}
      {launcher.dialog}
      {dialog === "copy" && t && (
        <CopyTemplateModal
          template={t}
          folders={folders.data ?? []}
          owners={owners}
          onClose={() => setDialog(null)}
        />
      )}
      {dialog === "move" && t && (
        <MoveModal
          what={{ templates: [t] }}
          folders={folders.data ?? []}
          owners={owners}
          onClose={() => setDialog(null)}
          onDone={() => {
            setDialog(null);
            template.reload();
          }}
        />
      )}
      {dialog === "delete" && t && (
        <DeleteModal
          templates={[t]}
          onClose={() => setDialog(null)}
          onDone={() => navigate(placeUrl(t, showTeams))}
        />
      )}
    </>
  );
}
