// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// An execution environment's page, laid out as the credential's: its settings as the form sets them, what the
// latest inspection found, which workers have the image, where it's used, its collections and recent changes; the
// jobs and syncs that ran in it; its permissions (docs: design/execution-environments.md).

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Flex,
  MenuToggle,
  PageSection,
  SearchInput,
  Tab,
  Tabs,
  TabTitleText,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type EnvironmentUsage,
  type EnvironmentWorker,
  type ExecutionEnvironment,
  PULL_POLICIES,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { CopyModal } from "../components/CopyModal";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { EnvironmentStateBadge } from "../components/EnvironmentState";
import { formatAgo, formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { PermissionsView } from "../components/Permissions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { environmentUseLink, inspecting, PULL_HELP, registryOf, USE_LABELS } from "../environments";
import { useOwners } from "../owners";
import { DeleteEnvironmentModal } from "./Environments";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

const TABS = ["details", "jobs", "permissions"] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

export function EnvironmentPage() {
  const { id = "" } = useParams();
  const owners = useOwners();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const env = useLoad(
    (s) => api.get<ExecutionEnvironment>(`/execution-environments/${id}`, s),
    [id],
  );
  const workers = useLoad(
    (s) => api.get<EnvironmentWorker[]>(`/execution-environments/${id}/workers`, s),
    [id],
  );
  const usage = useLoad(
    (s) => api.get<EnvironmentUsage>(`/execution-environments/${id}/usage`, s),
    [id],
  );
  const e = env.data;
  useBreadcrumb([{ label: e?.name ?? "…" }]);
  const auditLink = useAuditLink(e);
  const registry = useLoad(
    (s) =>
      e?.registry_credential_id
        ? api.get<Credential>(`/credentials/${e.registry_credential_id}`, s).catch(() => null)
        : Promise.resolve(null),
    [e?.registry_credential_id],
  );
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [copying, setCopying] = useState(false);
  const [live, setLive] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const busy = e ? inspecting(e) : false;
  const interval = busy ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  // Live on Details, where the toggle is (Jobs has its own); on Permissions only while an inspection runs, for the header.
  useLiveRefresh(
    Boolean(e) && (tab === "details" ? live : tab === "permissions" && busy),
    interval,
    () => {
      env.reload();
      if (tab === "details") {
        workers.reload();
        usage.reload();
      }
    },
  );

  async function inspect() {
    setError(null);
    try {
      await api.post(`/execution-environments/${id}/inspect`, {});
      env.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const ins = e?.inspection;
  const edit = e && can(e, "edit") ? () => navigate(`/environments/${e.id}/edit`) : undefined;

  const failed = failedLoad(env);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(env.error || error) && (
          <Alert variant="danger" isInline title={env.error ?? error} className="pf-v6-u-my-sm" />
        )}
        {e && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="execution_environment">{e.name}</KindTitle>
                <EnvironmentStateBadge ee={e} />
              </Flex>
              {e.description && <p className="glodrik-project-description">{e.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(e)}
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {tab !== "permissions" && (
                  <LiveUpdates
                    active={live}
                    interval={tab === "jobs" ? JOBS_LIVE_MS : interval}
                    onToggle={() => setLive((v) => !v)}
                  />
                )}
                {can(e, "use") && (
                  <Button icon={<SyncIcon />} onClick={() => void inspect()} isDisabled={busy}>
                    Inspect
                  </Button>
                )}
                {edit && (
                  <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                    Edit environment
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
                        onClick={() => {
                          setMenu(false);
                          setCopying(true);
                        }}
                      >
                        Copy environment
                      </DropdownItem>
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete environment
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {e.inspected_at ? (
                  <>
                    Inspected{" "}
                    <Tooltip content={formatTime(e.inspected_at)}>
                      <span tabIndex={0}>{formatAgo(e.inspected_at)}</span>
                    </Tooltip>
                    {e.inspection_worker && <> on {e.inspection_worker}</>}
                  </>
                ) : busy ? (
                  "A worker inspects it at its next heartbeat"
                ) : (
                  "Not inspected yet"
                )}
              </div>
            </div>
          </Flex>
        )}
        {e && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Execution environment"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <ChartTone tone="infra">
        <PageSection isFilled>
          {e && tab === "details" && (
            <div className="glodrik-project-details">
              {e.inspection_status === "failed" && (
                <Alert variant="danger" isInline title="The last inspection failed">
                  {e.inspection_error}
                </Alert>
              )}
              {e.inspection_status !== "failed" && e.missing.length > 0 && (
                <Alert
                  variant="danger"
                  isInline
                  title={`Jobs can't run in it: it lacks ${e.missing.join(", ")}`}
                >
                  Playbook jobs need ansible-core, ansible-runner and ssh.
                </Alert>
              )}
              <div className="glodrik-card-grid glodrik-card-grid-even">
                <div className="glodrik-card-column">
                  <Card title="Image" onEdit={edit}>
                    <Row term="Image">
                      <span className="glodrik-mono glodrik-break">{e.image}</span>
                    </Row>
                    <Row term="Pull">
                      {PULL_POLICIES[e.pull]}: {PULL_HELP[e.pull]}
                    </Row>
                    <Row term="Registry credential">
                      {e.registry_credential_id ? (
                        registry.data ? (
                          <CredentialLink c={registry.data} />
                        ) : (
                          none("One you can't see")
                        )
                      ) : (
                        none(`None: a public image from ${registryOf(e.image)}`)
                      )}
                    </Row>
                  </Card>
                  <UsedBy usage={usage.data} error={usage.error} />
                </div>
                <div className="glodrik-card-column">
                  <Card title="Inspection">
                    <Row term="ansible-core">{ins?.ansible_core ?? none()}</Row>
                    <Row term="Python">{ins?.python ?? none()}</Row>
                    <Row term="ansible-runner">{ins?.ansible_runner ?? none()}</Row>
                    <Row term="System">{ins?.os ?? none()}</Row>
                    <Row term="Tools">
                      {ins ? (
                        <span className="glodrik-tags">
                          {Object.entries(ins.tools).map(([tool, there]) => (
                            <SettingStatus key={tool} enabled={there}>
                              {tool}
                            </SettingStatus>
                          ))}
                        </span>
                      ) : (
                        none()
                      )}
                    </Row>
                    <Row term="Digest">
                      {ins?.digest ? (
                        <span className="glodrik-mono glodrik-break">{ins.digest}</span>
                      ) : (
                        none()
                      )}
                    </Row>
                  </Card>
                  <Workers ee={e} workers={workers.data} />
                </div>
              </div>
              {ins && ins.collections.length > 0 && <Collections collections={ins.collections} />}
              <History
                title="Recent changes"
                owner="execution_environment"
                path={`/execution-environments/${e.id}/history`}
                auditLink={auditLink}
              />
            </div>
          )}
          {e && tab === "jobs" && (
            <JobRunsTab scope={{ kind: "environment", environment: e }} live={live} />
          )}
          {e && tab === "permissions" && (
            <>
              <PermissionsView
                organizationName={
                  owners.organizations.find((o) => o.id === e.organization_id)?.name
                }
                scope={{
                  type: "execution_environment",
                  id: e.id,
                  name: e.name,
                  organizationId: e.organization_id,
                  ownerTeam: e.team_id,
                  canAdmin: can(e, "admin"),
                }}
              />
              <History
                title="Recent changes"
                owner="execution_environment"
                path={`/execution-environments/${e.id}/history?topic=access`}
                auditLink={auditLink}
              />
            </>
          )}
        </PageSection>
      </ChartTone>
      {copying && e && (
        <CopyModal kind="execution_environment" item={e} onClose={() => setCopying(false)} />
      )}
      {deleting && e && (
        <DeleteEnvironmentModal
          ee={e}
          usage={usage.data}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/environments")}
        />
      )}
    </>
  );
}

/** The workers that run playbooks, and whether each has the image (which digest, if another than the inspected). */
function Workers({ ee, workers }: { ee: ExecutionEnvironment; workers?: EnvironmentWorker[] }) {
  const have = workers?.filter((w) => w.has_image).length ?? 0;
  const inspected = ee.inspection?.digest;
  const { sorted, th } = useSort(
    workers ?? [],
    {
      name: (w) => w.name,
      image: (w) => (w.has_image ? 0 : 1),
      digest: (w) => w.digest,
    },
    { key: "name", dir: "asc" },
  );
  return (
    <Card
      title="Workers"
      subtitle={workers ? `${have} of ${workers.length} running playbooks have it` : undefined}
      after={
        workers &&
        workers.length > 0 && (
          <Table aria-label="Workers" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("name")}>Worker</Th>
                <Th sort={th("image")}>Image</Th>
                <Th sort={th("digest")}>Digest</Th>
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((w) => (
                <Tr key={w.name}>
                  <Td dataLabel="Worker">
                    {w.name}
                    {w.state !== "online" && <span className="glodrik-muted"> ({w.state})</span>}
                  </Td>
                  <Td dataLabel="Image">
                    <SettingStatus enabled={w.has_image}>
                      {w.has_image
                        ? "Has it"
                        : ee.pull === "never"
                          ? "Missing"
                          : "Pulled when needed"}
                    </SettingStatus>
                  </Td>
                  <Td dataLabel="Digest" className="glodrik-mono">
                    {w.digest
                      ? `${w.digest.slice(0, 19)}…${inspected && w.digest !== inspected ? " (not the inspected one)" : ""}`
                      : none()}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )
      }
    >
      {workers && !workers.length ? (
        <Row term="Workers">{none("None runs playbooks")}</Row>
      ) : undefined}
    </Card>
  );
}

/** The templates and inventory sources that run in it, and whose default it is; those the user can't see are counted. */
function UsedBy({ usage, error }: { usage?: EnvironmentUsage; error: string | null }) {
  const uses = usage?.uses ?? [];
  const { sorted, th } = useSort(uses, {
    where: (u) => u.name,
    kind: (u) => u.kind,
  });
  return (
    <>
      <Card
        title="Used by"
        subtitle={usage?.hidden ? `and ${usage.hidden} you can't see` : undefined}
        after={
          uses.length > 0 && (
            <Table aria-label="Used by" variant="compact">
              <Thead>
                <Tr>
                  <Th sort={th("where")}>Where</Th>
                  <Th sort={th("kind")}>Kind</Th>
                </Tr>
              </Thead>
              <Tbody>
                {sorted.map((u) => (
                  <Tr key={`${u.kind}:${u.id}`}>
                    <Td dataLabel="Where">
                      <KindLink
                        kind={u.kind === "inventory_source" ? "inventory" : u.kind}
                        to={environmentUseLink(u)}
                      >
                        {u.name}
                      </KindLink>
                    </Td>
                    <Td dataLabel="Kind">{USE_LABELS[u.kind]}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {usage && !uses.length ? (
          <Row term="Places">{none(usage.hidden ? "None you can see" : "Nothing uses it yet")}</Row>
        ) : undefined}
      </Card>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
    </>
  );
}

/** The collections in the image, as the inspection found them, with a search. */
function Collections({ collections }: { collections: { name: string; version: string | null }[] }) {
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  const shown = useMemo(
    () => collections.filter((c) => !q || c.name.toLowerCase().includes(q)),
    [collections, q],
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (c) => c.name,
      version: (c) => c.version,
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, q);
  return (
    <div>
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a collection"
                placeholder="Find a collection…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Collections" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Collection</Th>
              <Th sort={th("version")}>Version</Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((c) => (
              <Tr key={c.name}>
                <Td dataLabel="Collection" className="glodrik-mono">
                  {c.name}
                </Td>
                <Td dataLabel="Version">{c.version ?? none()}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
      <TableFooter {...paging.footer} />
    </div>
  );
}
