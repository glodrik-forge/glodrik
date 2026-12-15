// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A remote source's page (docs: design/library.md#remote-sources-and-syncing): the server or git repository and its
// connection, what it syncs with its filters, the last sync with its counts, and Recent changes; its schedules and
// notifiers on tabs. Its syncs are jobs; Sync now starts one and the job's page shows it. A source has its owner's
// permissions, no grants of its own.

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
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import { api, type Credential, can, type Job, type Project, type RemoteSource } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { NotificationsTab } from "../components/NotificationsCard";
import { CanceledNote, SyncProgress, SyncStatus } from "../components/ProjectStatus";
import { SchedulesList } from "../components/SchedulesList";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { gitRoleWhere, gitVersionsText, remoteSourceState, syncResultText } from "../library";
import { useOwners } from "../owners";
import { DeleteRemoteSourceModal, RemoteSyncTime, syncing, syncNow } from "./RemoteSources";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

function CredentialRow({ id, empty }: { id: string | null; empty: string }) {
  const cred = useLoad(
    (s) =>
      id ? api.get<Credential>(`/credentials/${id}`, s).catch(() => null) : Promise.resolve(null),
    [id],
  );
  if (!id) return none(empty);
  return cred.data ? <CredentialLink c={cred.data} /> : none("One you can't see");
}

const TABS = ["details", "schedules", "notifications"] as const;
type TabKey = (typeof TABS)[number];

/** A git source's project: a link, or a note when the user can't see it. */
function ProjectRow({ id }: { id: string }) {
  const project = useLoad((s) => api.get<Project>(`/projects/${id}`, s).catch(() => null), [id]);
  if (!project.data) return none(project.data === undefined ? "…" : "One you can't see");
  return (
    <KindLink kind="project" to={`/projects/${id}`}>
      {project.data.name}
    </KindLink>
  );
}

export function RemoteSourcePage() {
  const { id = "" } = useParams();
  const owners = useOwners();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const loaded = useLoad((s) => api.get<RemoteSource>(`/remote-sources/${id}`, s), [id]);
  const r = loaded.data;
  useBreadcrumb([{ label: r?.name ?? "…" }]);
  const auditLink = useAuditLink(r);
  const job = useLoad(
    (s) =>
      r?.sync_job_id
        ? api.get<Job>(`/jobs/${r.sync_job_id}`, s).catch(() => null)
        : Promise.resolve(null),
    [r?.sync_job_id, r?.sync_status],
  );
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [live, setLive] = useState(true);
  const busy = r ? syncing(r) : false;
  const state = r ? remoteSourceState(r) : "never";
  const interval = busy ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  useLiveRefresh(Boolean(r) && live, interval, loaded.reload);
  const edit =
    r && can(r, "edit") ? () => navigate(`/library/remote-sources/${r.id}/edit`) : undefined;

  async function sync() {
    if (!r) return;
    setError(null);
    try {
      const j = await syncNow(r);
      navigate(`/jobs/${j.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const result = job.data?.library_result;
  const git = r?.kind === "git";
  const filters = r
    ? [
        r.version_regex && `Versions matching ${r.version_regex}`,
        r.latest_count && `The latest ${r.latest_count} of each`,
        r.ansible_version && `requires_ansible fits ansible-core ${r.ansible_version}`,
        r.prereleases && "Pre-releases too",
      ].filter(Boolean)
    : [];

  const failed = failedLoad(loaded);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(loaded.error || error) && (
          <Alert
            variant="danger"
            isInline
            title={loaded.error ?? error}
            className="pf-v6-u-my-sm"
          />
        )}
        {r && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="remote_source">{r.name}</KindTitle>
                {r.sync_job_id ? (
                  <Link to={`/jobs/${r.sync_job_id}`} className="glodrik-project-status-link">
                    <SyncStatus state={state} />
                  </Link>
                ) : (
                  <SyncStatus state={state} />
                )}
              </Flex>
              {r.description && <p className="glodrik-project-description">{r.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(r)}
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                <LiveUpdates
                  active={live}
                  interval={interval}
                  onToggle={() => setLive((v) => !v)}
                />
                {can(r, "use") && (
                  <Button
                    variant="secondary"
                    icon={<SyncIcon />}
                    onClick={() => void sync()}
                    isDisabled={busy || !(r.collections.length || r.roles.length)}
                  >
                    Sync now
                  </Button>
                )}
                {edit && (
                  <Button icon={<PencilAltIcon />} onClick={edit}>
                    Edit remote source
                  </Button>
                )}
                {edit && (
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
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete remote source
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {r.synced_at ? (
                  <>
                    Last synced <RemoteSyncTime at={r.synced_at} />
                  </>
                ) : (
                  "Not synced yet"
                )}
              </div>
              {state === "syncing" && <SyncProgress p={r} />}
              <CanceledNote p={r} />
            </div>
          </Flex>
        )}
        {r && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Remote source"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />
            <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {r && tab === "schedules" && (
          <SchedulesList
            scope={{ kind: "remote_source", id: r.id }}
            mayCreate={can(r, "use")}
            history={{
              path: `/remote-sources/${r.id}/history`,
              owner: "remote_source",
              auditLink,
            }}
          />
        )}
        {r && tab === "notifications" && (
          <NotificationsTab
            scope={{ type: "remote_source", id: r.id }}
            organizationId={r.organization_id}
            ownerTeam={r.team_id}
            canEdit={can(r, "edit")}
            history={{
              path: `/remote-sources/${r.id}/history`,
              owner: "remote_source",
              auditLink,
            }}
          />
        )}
        {r && tab === "details" && (
          <div className="glodrik-project-details">
            {r.sync_status === "failed" || r.sync_status === "error" ? (
              <Alert variant="danger" isInline title="The last sync failed">
                {r.sync_error}
              </Alert>
            ) : null}
            <div className="glodrik-card-grid glodrik-card-grid-even">
              <div className="glodrik-card-column">
                <Card title={git ? "Git repository" : "Server"} onEdit={edit}>
                  {r.project_id ? (
                    <Row term="Project">
                      <ProjectRow id={r.project_id} />
                    </Row>
                  ) : (
                    <Row term="URL">
                      <span className="glodrik-mono glodrik-break">{r.server_url}</span>
                    </Row>
                  )}
                  {!r.project_id && (
                    <Row term="Credential">
                      <CredentialRow
                        id={r.credential_id}
                        empty={git ? "None: a public repository" : "None: anonymous"}
                      />
                    </Row>
                  )}
                  {r.project_id ? (
                    <Row term="Connection">The project's</Row>
                  ) : (
                    <>
                      <Row term="Proxy">
                        {r.proxy_direct ? (
                          "None: connects directly"
                        ) : (
                          <CredentialRow id={r.proxy_credential_id} empty="The worker's settings" />
                        )}
                      </Row>
                      <Row term="Certificate authorities">
                        <CredentialRow id={r.ca_credential_id} empty="The management EE's" />
                      </Row>
                      <Row term="Certificate validation">
                        <SettingStatus enabled={!r.skip_tls_verify}>
                          {r.skip_tls_verify ? "Ignored" : "Checked"}
                        </SettingStatus>
                      </Row>
                    </>
                  )}
                  <Row term="Timeout">
                    {r.timeout_seconds ? `${r.timeout_seconds} seconds` : "No limit"}
                  </Row>
                </Card>
                <Card title="Last sync">
                  <Row term="Job">
                    {r.sync_job_id ? (
                      <KindLink kind="job" to={`/jobs/${r.sync_job_id}`}>
                        {job.data?.finished_at
                          ? formatTime(job.data.finished_at)
                          : `Job ${r.sync_job_id.slice(0, 8)}`}
                      </KindLink>
                    ) : (
                      none("Never synced")
                    )}
                  </Row>
                  <Row term="Versions">{result ? syncResultText(result) : none()}</Row>
                </Card>
              </div>
              <div className="glodrik-card-column">
                <Card
                  title="What to sync"
                  onEdit={edit}
                  after={
                    <>
                      {r.collections.length > 0 && (
                        <Table aria-label="Collections" variant="compact">
                          <Thead>
                            <Tr>
                              <Th>Collection or namespace</Th>
                              <Th>Versions</Th>
                            </Tr>
                          </Thead>
                          <Tbody>
                            {r.collections.map((c) => (
                              <Tr key={c.name}>
                                <Td dataLabel="Collection or namespace" className="glodrik-mono">
                                  {c.name}
                                </Td>
                                <Td dataLabel="Versions" className="glodrik-mono">
                                  {c.version ??
                                    (c.name.includes(".") ? "All" : "All, of every collection")}
                                </Td>
                              </Tr>
                            ))}
                          </Tbody>
                        </Table>
                      )}
                      {r.roles.length > 0 && git && (
                        <Table aria-label="Roles" variant="compact">
                          <Thead>
                            <Tr>
                              <Th>Role or namespace</Th>
                              <Th>Directory</Th>
                            </Tr>
                          </Thead>
                          <Tbody>
                            {r.roles.map((c) => (
                              <Tr key={c.name}>
                                <Td dataLabel="Role or namespace" className="glodrik-mono">
                                  {c.name}
                                </Td>
                                <Td dataLabel="Directory" className="glodrik-mono">
                                  {gitRoleWhere(c)}
                                </Td>
                              </Tr>
                            ))}
                          </Tbody>
                        </Table>
                      )}
                      {r.roles.length > 0 && !git && (
                        <Table aria-label="Roles" variant="compact">
                          <Thead>
                            <Tr>
                              <Th>Role</Th>
                              <Th>Versions</Th>
                            </Tr>
                          </Thead>
                          <Tbody>
                            {r.roles.map((c) => (
                              <Tr key={c.name}>
                                <Td dataLabel="Role" className="glodrik-mono">
                                  {c.name}
                                </Td>
                                <Td dataLabel="Versions" className="glodrik-mono">
                                  {c.version ?? "All"}
                                </Td>
                              </Tr>
                            ))}
                          </Tbody>
                        </Table>
                      )}
                    </>
                  }
                >
                  {git && <Row term="Versions">{gitVersionsText(r)}</Row>}
                  <Row term="Filters">
                    {filters.length
                      ? filters.join(" · ")
                      : git && r.git_mode === "branch"
                        ? "Every version"
                        : git
                          ? "Every stable tag"
                          : "Every stable version"}
                  </Row>
                  {!git && (
                    <Row term="Download dependencies">
                      <SettingStatus enabled={r.dependencies} />
                    </Row>
                  )}
                  {!r.collections.length && !r.roles.length && (
                    <Row term="Collections and roles">{none("None yet")}</Row>
                  )}
                </Card>
              </div>
            </div>
            <History
              title="Recent changes"
              owner="remote_source"
              path={`/remote-sources/${r.id}/history`}
              auditLink={auditLink}
            />
          </div>
        )}
      </PageSection>
      {deleting && r && (
        <DeleteRemoteSourceModal
          source={r}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/library/remote-sources")}
        />
      )}
    </>
  );
}
