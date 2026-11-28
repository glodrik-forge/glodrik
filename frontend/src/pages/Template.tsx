// A template's page (/templates/:id), like the project's: a header with its last job, Launch, Edit and a menu,
// and the tabs Details, Permissions, Jobs and Statistics (in the URL, ?tab=).
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Flex, MenuToggle, PageSection, Tab, Tabs, TabTitleText,
  Tooltip,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import { api, can, FINISHED, type Folder, type Named, type Project, type Template } from "../api";
import { CredentialsCard } from "../components/CredentialsCard";
import { Card, Row } from "../components/DetailCard";
import { History, useAuditLink } from "../components/History";
import { PermissionsView } from "../components/Permissions";
import { StatusLabel } from "../components/StatusLabel";
import { VarsView } from "../components/VarsField";
import { NotificationsTab } from "../components/NotificationsCard";
import { SchedulesList } from "../components/SchedulesList";
import { SurveyWizard, useLaunch } from "../components/SurveyWizard";
import { formatAgo, formatSeconds, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOwners } from "../owners";
import { branchLabel } from "../projects";
import { useTeamsShown } from "../teamsShown";
import { placeLabel } from "../tree";
import { DeleteModal, MoveModal } from "./FolderModals";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { LiveUpdates } from "../components/LiveUpdates";
import { StatsTab } from "./ProjectStats";
import "./project-detail.css";
import { useBreadcrumb } from "../breadcrumb";
import { KindTitle } from "../components/KindTitle";

const TABS = ["details", "permissions", "jobs", "schedules", "notifications", "stats"] as const;
type TabKey = (typeof TABS)[number];
const REFRESH_MS = 2000;

/** A place in the templates' tree, as its URL: a folder, a team's top level, or with teams hidden
 * (src/teamsShown.ts) the root without subfolders. */
export const placeUrl = (t: { team_id: string; folder_id: string | null }, showTeams: boolean) => (t.folder_id
  ? `/templates?folder=${t.folder_id}` : showTeams ? `/templates?team=${t.team_id}` : "/templates?sub=0");

function JobCard({ t, project, inventory, onEdit }: {
  t: Template; project: Project | null | undefined; inventory: Named | null | undefined; onEdit?: () => void;
}) {
  const none = (text: string) => <span className="glodrik-muted">{text}</span>;
  return (
    <Card title="Job" onEdit={onEdit}>
      <Row term="Project">
        {project ? <Link to={`/projects/${project.id}`}>{project.name}</Link> : project === null ? none("not visible to you") : "…"}
      </Row>
      <Row term="Branch">
        {t.branch ? <><span className="glodrik-chip glodrik-mono">{t.branch}</span> <span className="glodrik-muted glodrik-small">its own: every launch syncs it first</span></>
          : project?.kind === "git" ? <><span className="glodrik-mono">{branchLabel(project)}</span> <span className="glodrik-muted glodrik-small">the project's</span></>
            : project ? none("none: a local directory") : none("the project's")}
      </Row>
      <Row term="Playbook"><span className="glodrik-mono">{t.playbook}</span></Row>
      <Row term="Inventory">
        {inventory ? <Link to={`/inventories/${inventory.id}`}>{inventory.name}</Link> : inventory === null ? none("not visible to you") : "…"}
      </Row>
      <Row term="Limit">{t.limit ? <span className="glodrik-mono">{t.limit}</span> : none("all hosts of the inventory")}</Row>
      <Row term="Scope">
        {t.strict_scope ? <>strict <span className="glodrik-muted glodrik-small">only the hosts the plays match and the delegate hosts</span></>
          : <>the inventory <span className="glodrik-muted glodrik-small">and hosts added at run time, connected when first used</span></>}
      </Row>
      <Row term="Delegate hosts">
        {t.delegate_hosts.length
          ? <span className="glodrik-tags">{t.delegate_hosts.map((h) => <span key={h} className="glodrik-tag glodrik-mono">{h}</span>)}</span>
          : none("none")}
      </Row>
      <Row term="Execution environment">
        <Link to={`/environments/${t.execution_environment_id}`} className="glodrik-mono glodrik-break">{t.ee_image}</Link>
      </Row>
      <Row term="Timeout">{t.timeout_seconds ? formatSeconds(t.timeout_seconds) : none("no limit")}</Row>
    </Card>
  );
}

export function TemplatePage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const showTeams = useTeamsShown();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = (TABS as readonly string[]).includes(params.get("tab") ?? "") ? params.get("tab") as TabKey : "details";
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const template = useLoad((s) => api.get<Template>(`/templates/${id}`, s), [id]);
  const t = template.data;
  useBreadcrumb([{ label: t?.name ?? "…" }], t ? { label: "Templates", to: placeUrl(t, showTeams) } : undefined);
  const project = useLoad((s) => (t ? api.get<Project>(`/projects/${t.project_id}`, s).catch(() => null) : Promise.resolve(undefined)),
    [t?.project_id]);
  const inventory = useLoad((s) => (t ? api.get<Named>(`/inventories/${t.inventory_id}`, s).catch(() => null) : Promise.resolve(undefined)),
    [t?.inventory_id]);
  const organizationId = t ? owners.team(t.team_id)?.organization_id : undefined;
  const folders = useLoad((s) => (organizationId ? api.get<Folder[]>(`/folders?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const [dialog, setDialog] = useState<"move" | "delete" | null>(null);
  const [live, setLive] = useState(true);
  const [menu, setMenu] = useState(false);
  const [launchError, setLaunchError] = useState<string | null>(null);
  const auditLink = useAuditLink(t && organizationId ? { id: t.id, name: t.name, organization_id: organizationId } : null);
  const edit = t && can(t, "edit") ? () => navigate(`/templates/${t.id}/edit`) : undefined;
  // While its last job runs, the header follows it.
  const running = !!t?.last_job && !FINISHED.includes(t.last_job.status);
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(template.reload, REFRESH_MS);
    return () => clearInterval(timer);
  }, [running, template.reload]);

  const launcher = useLaunch((_t, message) => setLaunchError(message));
  const launch = () => { if (t) { setLaunchError(null); launcher.launch(t); } };

  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(template.error || launchError) && (
          <Alert variant="danger" isInline title={template.error ?? `Launch failed: ${launchError}`} className="pf-v6-u-my-sm" />
        )}
        {t && (
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="template">{t.name}</KindTitle>
                {t.last_job && <StatusLabel status={t.last_job.status} onClick={() => navigate(`/jobs/${t.last_job!.id}`)} />}
              </Flex>
              {t.description && <p className="glodrik-project-description">{t.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                <Link to={placeUrl(t, showTeams)}>{placeLabel(owners.teamLabel(t.team_id), t.folder_path, showTeams)}</Link>
                {" / "}<span className="glodrik-mono">{t.playbook}</span>
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex gap={{ default: "gapSm" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                {tab === "jobs" && <LiveUpdates active={live} interval={JOBS_LIVE_MS} onToggle={() => setLive((value) => !value)} />}
                {can(t, "run") && <Button icon={<PlayIcon />} onClick={launch}>Launch</Button>}
                {edit && <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>Edit template</Button>}
                {can(t, "edit") && (
                  <Dropdown isOpen={menu} onOpenChange={setMenu} popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle ref={ref} variant="plain" className="glodrik-kebab" aria-label="More actions" isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}><EllipsisVIcon /></MenuToggle>
                    )}>
                    <DropdownList>
                      <DropdownItem onClick={() => { setMenu(false); setDialog("move"); }}>Move template</DropdownItem>
                      <DropdownItem isDanger onClick={() => { setMenu(false); setDialog("delete"); }}>Delete template</DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {t.last_job ? (
                  <>Last launched <Tooltip content={formatTime(t.last_job.created_at)}><span tabIndex={0}>{formatAgo(t.last_job.created_at)}</span></Tooltip>
                    {" · "}<Link to={`/jobs/${t.last_job.id}`}>see the job</Link></>
                ) : "Not launched yet"}
              </div>
            </div>
          </Flex>
        )}
        {t && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Template" className="glodrik-project-tabs">
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />
            {!!organizationId && <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />}
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      {t && (
        <PageSection isFilled>
          {tab === "details" && (
            <>
              <div className="glodrik-card-grid">
                <JobCard t={t} project={project.data} inventory={inventory.data} onEdit={edit} />
                {organizationId && <CredentialsCard t={t} organizationId={organizationId} owners={owners} onEdit={edit} />}
                <SurveyCard t={t} onEdit={edit} />
                <Card title="Extra variables" onEdit={edit}>
                  <Row term="For">every job, winning over the inventory's and the playbook's variables</Row>
                  <Row term="Variables">
                    {Object.keys(t.extra_vars).length ? <VarsView vars={t.extra_vars} /> : <span className="glodrik-muted">None</span>}
                  </Row>
                </Card>
              </div>
              <History title="Recent changes" owner="template" path={`/templates/${t.id}/history`} auditLink={auditLink} />
            </>
          )}
          {tab === "permissions" && organizationId && (
            <>
              <PermissionsView organizationName={owners.organizations.find((o) => o.id === organizationId)?.name}
                scope={{ type: "template", id: t.id, name: t.name, organizationId, canAdmin: can(t, "admin") }} />
              <History title="Recent changes" owner="template" path={`/templates/${t.id}/history?topic=access`}
                auditLink={auditLink} />
            </>
          )}
          {tab === "jobs" && <JobRunsTab scope={{ kind: "template", template: t, project: project.data ?? undefined }} live={live} />}
          {tab === "schedules" && <SchedulesList scope={{ kind: "template", id: t.id }} mayCreate={can(t, "run")}
            history={{ path: `/templates/${t.id}/history`, owner: "template", auditLink }} />}
          {tab === "notifications" && organizationId
            && <NotificationsTab scope={{ type: "template", id: t.id }} organizationId={organizationId} ownerTeam={t.team_id} canEdit={can(t, "edit")}
              history={{ path: `/templates/${t.id}/history`, owner: "template", auditLink }} />}
          {tab === "stats" && <StatsTab scope={{ kind: "template", template: t, project: project.data ?? undefined }} />}
        </PageSection>
      )}
      {launcher.dialog}
      {dialog === "move" && t && (
        <MoveModal what={{ templates: [t] }} folders={folders.data ?? []} owners={owners} onClose={() => setDialog(null)}
          onDone={() => { setDialog(null); template.reload(); }} />
      )}
      {dialog === "delete" && t && (
        <DeleteModal kind="template" name={t.name} path={`/templates/${t.id}`} onClose={() => setDialog(null)}
          onDone={() => navigate(placeUrl(t, showTeams))} />
      )}
    </>
  );
}

/** The template's survey: its pages with their conditions, and the preview of the launch wizard. */
function SurveyCard({ t, onEdit }: { t: Template; onEdit?: () => void }) {
  const [preview, setPreview] = useState(false);
  const pages = t.survey?.pages ?? [];
  return (
    <Card title="Survey" onEdit={onEdit} after={t.survey && (
      <Button variant="secondary" size="sm" onClick={() => setPreview(true)}>Preview the launch</Button>
    )}>
      {!t.survey ? <Row term="Questions"><span className="glodrik-muted">None: jobs start at once</span></Row> : (
        <>
          <Row term="Pages">
            {pages.map((p, i) => (
              <div key={i}>
                {p.title} <span className="glodrik-muted glodrik-small">
                  {p.questions.length} question{p.questions.length === 1 ? "" : "s"}
                </span>
                {p.when && <> <span className="glodrik-muted glodrik-small">if</span> <span className="glodrik-mono glodrik-small">{p.when}</span></>}
              </div>
            ))}
          </Row>
          <Row term="Variables">
            <span className="glodrik-mono">{[...new Set(pages.flatMap((p) => p.questions.map((q) => q.variable)))].join(", ")}</span>
          </Row>
          {preview && <SurveyWizard survey={t.survey} title={t.name} onClose={() => setPreview(false)} />}
        </>
      )}
    </Card>
  );
}
