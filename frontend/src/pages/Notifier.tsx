// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A notifier's page, laid out as the credential's: its settings as the form sets them (a webhook URL only as set),
// where it's attached, its recent changes; and what it sent (docs: design/notifications.md).

import {
  Alert,
  Button,
  Divider,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  EmptyStateBody,
  Flex,
  MenuToggle,
  Modal,
  ModalBody,
  ModalHeader,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
  ToggleGroup,
  ToggleGroupItem,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  Tooltip,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PaperPlaneIcon from "@patternfly/react-icons/dist/esm/icons/paper-plane-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type Job,
  type MailPreview,
  type Notification,
  type Notifier,
  type Subscription,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { AdaptiveCardView } from "../components/AdaptiveCardView";
import { CopyModal } from "../components/CopyModal";
import { CredentialLink } from "../components/CredentialIcon";
import { DeliveryBadge } from "../components/DeliveryBadge";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { FilterSelect } from "../components/FilterSelect";
import { MenuSelect } from "../components/FormCard";
import { formatAgo, formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { EVENT_LABELS, NOTIFIER_LABELS } from "../components/NotificationsCard";
import { SlackMessageView } from "../components/SlackMessageView";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { type IconKind, KIND_TONES, notifierIcon } from "../kindIcons";
import { audience, DELIVERIES, DELIVERY_LABELS, SCOPE_WORDS, scopeLink } from "../notifications";
import { useOwners } from "../owners";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { DeleteNotifierModal } from "./Notifications";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

const TABS = ["details", "jobs", "deliveries"] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;
const DELIVERY_OPTIONS = DELIVERIES.map((value) => ({ value, label: DELIVERY_LABELS[value] }));

export function NotifierPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const notifier = useLoad((s) => api.get<Notifier>(`/notifiers/${id}`, s), [id]);
  const subs = useLoad(
    (s) => api.get<Subscription[]>(`/notification-subscriptions?notifier=${id}`, s),
    [id],
  );
  const sent = useLoad(
    (s) => api.get<Notification[]>(`/notifiers/${id}/notifications?limit=200`, s),
    [id],
  );
  const n = notifier.data;
  const credential = useLoad(
    (s) =>
      n?.credential_id
        ? api.get<Credential>(`/credentials/${n.credential_id}`, s).catch(() => null)
        : Promise.resolve(null),
    [n?.credential_id],
  );
  useBreadcrumb([{ label: n?.name ?? "…" }]);
  const auditLink = useAuditLink(n);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [copying, setCopying] = useState(false);
  const [previewing, setPreviewing] = useState(false);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const [live, setLive] = useState(true);
  const edit = n && can(n, "edit") ? () => navigate(`/notifications/${n.id}/edit`) : undefined;

  async function test() {
    if (!n) return;
    setResult(null);
    try {
      const out = await api.post<Notification>(`/notifiers/${n.id}/test`, {});
      setResult(
        out.status === "sent"
          ? {
              ok: true,
              text: `A test went ${out.recipients.length ? `to ${out.recipients.join(", ")}` : "out"}.`,
            }
          : { ok: false, text: out.last_error ?? "Not sent" },
      );
    } catch (e) {
      setResult({ ok: false, text: e instanceof Error ? e.message : String(e) });
    }
    sent.reload();
  }

  const failed = failedLoad(notifier);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {n && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <KindTitle
                kind="notifier"
                icon={{ Icon: notifierIcon(n.kind), tone: KIND_TONES.notifier }}
              >
                {n.name}
              </KindTitle>
              {n.description && <p className="glodrik-project-description">{n.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(n)}
              </div>
            </div>
            <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
              {tab === "jobs" && (
                <LiveUpdates
                  active={live}
                  interval={JOBS_LIVE_MS}
                  onToggle={() => setLive((v) => !v)}
                />
              )}
              {edit && (
                <Button icon={<PaperPlaneIcon />} onClick={() => void test()}>
                  Send a test
                </Button>
              )}
              {edit && (
                <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>
                  Edit notifier
                </Button>
              )}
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
                      setPreviewing(true);
                    }}
                  >
                    {n.kind === "email" ? "Preview the mail" : "Preview the message"}
                  </DropdownItem>
                  {edit && (
                    <DropdownItem
                      onClick={() => {
                        setMenu(false);
                        setCopying(true);
                      }}
                    >
                      Copy notifier
                    </DropdownItem>
                  )}
                  {edit && <Divider component="li" />}
                  {edit && (
                    <DropdownItem
                      isDanger
                      onClick={() => {
                        setMenu(false);
                        setDeleting(true);
                      }}
                    >
                      Delete notifier
                    </DropdownItem>
                  )}
                </DropdownList>
              </Dropdown>
            </Flex>
          </Flex>
        )}
        {n && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Notifier"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="deliveries" title={<TabTitleText>Deliveries</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <ChartTone tone="infra">
        <PageSection isFilled>
          <div className="glodrik-project-details">
            {notifier.error && <Alert variant="danger" isInline title={notifier.error} />}
            {result && (
              <Alert
                variant={result.ok ? "success" : "danger"}
                isInline
                title={result.text}
                actionClose={
                  <Button variant="plain" aria-label="Close" onClick={() => setResult(null)}>
                    ×
                  </Button>
                }
              />
            )}
            {n && tab === "details" && (
              <>
                <div className="glodrik-card-grid glodrik-card-grid-even">
                  <div className="glodrik-card-column">
                    <Card
                      title={
                        n.kind === "email"
                          ? "Mail"
                          : n.kind === "teams"
                            ? "Teams channel"
                            : "Slack channel"
                      }
                      onEdit={edit}
                    >
                      <Row term="Type">{NOTIFIER_LABELS[n.kind]}</Row>
                      {n.kind === "email" ? (
                        <>
                          <Row term="Mail server">
                            {credential.data ? (
                              <CredentialLink c={credential.data} />
                            ) : (
                              none("One you can't see")
                            )}
                          </Row>
                          <Row term="Sender">{n.sender}</Row>
                          <Row term="Recipients">
                            {n.recipients.length ? (
                              <span className="glodrik-break">{n.recipients.join(", ")}</span>
                            ) : (
                              none("None")
                            )}
                          </Row>
                          <Row term="Also whoever launched the job">
                            <SettingStatus enabled={n.notify_launcher} />
                          </Row>
                        </>
                      ) : (
                        <>
                          <Row
                            term={
                              n.kind === "slack" ? "Incoming webhook URL" : "Workflows webhook URL"
                            }
                          >
                            <SettingStatus enabled={n.has_webhook_url}>
                              {n.has_webhook_url ? `Set (${n.webhook_host})` : "Not set"}
                            </SettingStatus>
                          </Row>
                          {n.kind === "teams" && (
                            <Row term="Microsoft Entra app">
                              {n.credential_id ? (
                                credential.data ? (
                                  <CredentialLink c={credential.data} />
                                ) : (
                                  none("One you can't see")
                                )
                              ) : (
                                none("None")
                              )}
                            </Row>
                          )}
                          <Row term="To">{audience(n)}</Row>
                        </>
                      )}
                    </Card>
                    <Card title="Message" onEdit={edit}>
                      <Row term="Time zone">{n.timezone}</Row>
                      <Row term="Include task output">
                        <SettingStatus enabled={n.include_output} />
                      </Row>
                    </Card>
                  </div>
                  <Attached subs={subs.data} error={subs.error} />
                </div>
                <History
                  title="Recent changes"
                  owner="notifier"
                  path={`/notifiers/${n.id}/history`}
                  auditLink={auditLink}
                />
              </>
            )}
            {n && tab === "jobs" && (
              <JobRunsTab scope={{ kind: "notifier", notifier: n }} live={live} />
            )}
            {n && tab === "deliveries" && <Deliveries sent={sent.data} error={sent.error} />}
          </div>
        </PageSection>
      </ChartTone>
      {copying && n && <CopyModal kind="notifier" item={n} onClose={() => setCopying(false)} />}
      {deleting && n && (
        <DeleteNotifierModal
          notifier={n}
          attached={subs.data?.length}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/notifications")}
        />
      )}
      {previewing && n && <PreviewModal notifier={n} onClose={() => setPreviewing(false)} />}
    </>
  );
}

/** The places it's attached to (those the user sees), each opening its Notifications tab, and for which events. */
function Attached({ subs, error }: { subs?: Subscription[]; error: string | null }) {
  const list = subs ?? [];
  const { sorted, th } = useSort(list, {
    place: (x) => x.scope_name,
    events: (x) => x.events.map((e) => EVENT_LABELS[e]).join(", "),
  });
  return (
    <>
      <Card
        title="Attached to"
        after={
          list.length > 0 && (
            <Table aria-label="Attached to" variant="compact">
              <Thead>
                <Tr>
                  <Th sort={th("place")}>Place</Th>
                  <Th sort={th("events")}>Events</Th>
                </Tr>
              </Thead>
              <Tbody>
                {sorted.map((x) => (
                  <Tr key={x.id}>
                    <Td dataLabel="Place">
                      {["template", "project", "inventory"].includes(x.scope_type) ? (
                        <KindLink kind={x.scope_type as IconKind} to={scopeLink(x)}>
                          {x.scope_name}
                        </KindLink>
                      ) : (
                        <>
                          <span className="glodrik-muted">{SCOPE_WORDS[x.scope_type]}</span>{" "}
                          <Link to={scopeLink(x)}>{x.scope_name}</Link>
                        </>
                      )}
                    </Td>
                    <Td dataLabel="Events">{x.events.map((e) => EVENT_LABELS[e]).join(", ")}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {subs && !list.length ? (
          <Row term="Places">
            {none(
              "Nothing yet: attach it on a template, folder, project, inventory or the organization",
            )}
          </Row>
        ) : undefined}
      </Card>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
    </>
  );
}

/** What it sent (its latest 200 notifications), newest first, with a Status filter. */
function Deliveries({ sent, error }: { sent?: Notification[]; error: string | null }) {
  const [statuses, setStatuses] = useState<string[]>([]);
  const all = useMemo(() => sent ?? [], [sent]);
  const shown = all.filter((x) => !statuses.length || statuses.includes(x.status));
  const { sorted, th } = useSort(shown, {
    when: (x) => -new Date(x.created_at).getTime(),
    about: (x) => x.subject ?? x.event,
    to: (x) => x.recipients.join(", "),
    status: (x) => x.status,
  });
  const paging = usePaging(sorted, statuses.join());
  return (
    <div>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={() => setStatuses([])}>
          <ToolbarContent>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Status"
                options={DELIVERY_OPTIONS.map((o) => ({
                  ...o,
                  label: `${o.label} (${all.filter((x) => x.status === o.value).length})`,
                }))}
                chosen={statuses}
                onChange={setStatuses}
              />
            </ToolbarGroup>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Deliveries" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("when")}>When</Th>
              <Th sort={th("about")}>About</Th>
              <Th sort={th("to")}>To</Th>
              <Th sort={th("status")}>Status</Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((x) => (
              <Tr key={x.id}>
                <Td dataLabel="When" modifier="nowrap">
                  <Tooltip content={formatTime(x.created_at)}>
                    <span tabIndex={0}>{formatAgo(x.created_at)}</span>
                  </Tooltip>
                </Td>
                <Td dataLabel="About">
                  {x.job_id ? (
                    <Link to={`/jobs/${x.job_id}`}>
                      {x.subject ?? EVENT_LABELS[x.event as keyof typeof EVENT_LABELS]}
                    </Link>
                  ) : (
                    (x.subject ?? (x.event === "test" ? "Test" : x.event))
                  )}
                  {x.detail && <div className="glodrik-muted">{x.detail}</div>}
                </Td>
                <Td dataLabel="To" className="glodrik-break">
                  {x.recipients.join(", ") || none()}
                </Td>
                <Td dataLabel="Status">
                  <DeliveryBadge status={x.status} />
                  {x.last_error && (
                    <div className="glodrik-danger-text">
                      {x.attempts > 1 ? `${x.attempts} attempts: ` : ""}
                      {x.last_error}
                    </div>
                  )}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {sent && !shown.length && (
          <EmptyState
            titleText={all.length ? "No delivery matches" : "Nothing sent yet"}
            headingLevel="h2"
            variant="sm"
          >
            {all.length > 0 && (
              <EmptyStateBody>
                <Button variant="link" isInline onClick={() => setStatuses([])}>
                  Clear the filters
                </Button>
              </EmptyStateBody>
            )}
          </EmptyState>
        )}
      </div>
      {all.length > 0 && <TableFooter {...paging.footer} />}
    </div>
  );
}

/** The notifier's mail or message about a recent job (or its test), as it would be sent; nothing is sent. */
function PreviewModal({ notifier, onClose }: { notifier: Notifier; onClose: () => void }) {
  const jobs = useLoad(
    (s) => api.get<Job[]>(`/jobs?organization=${notifier.organization_id}`, s),
    [notifier.organization_id],
  );
  const finished = (jobs.data ?? [])
    .filter((j) => ["successful", "failed", "error"].includes(j.status))
    .slice(0, 30);
  const [jobId, setJobId] = useState<string | null>(null);
  const chosen =
    jobId ?? finished.find((j) => j.status !== "successful")?.id ?? finished[0]?.id ?? "";
  const [view, setView] = useState<"html" | "text">("html");
  const mail = useLoad(
    (s) =>
      jobs.data
        ? api.get<MailPreview>(
            `/notifiers/${notifier.id}/preview${chosen ? `?job_id=${chosen}` : ""}`,
            s,
          )
        : Promise.resolve(null),
    [notifier.id, chosen, !!jobs.data],
  );
  const email = notifier.kind === "email";
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="preview-title">
      <ModalHeader
        title={email ? "Preview the mail" : "Preview the message"}
        labelId="preview-title"
        description={
          email
            ? "As it would be sent about a recent job; nothing is sent."
            : `As it would be posted about a recent job, roughly as ${notifier.kind === "teams" ? "Teams" : "Slack"} shows it; nothing is sent.`
        }
      />
      <ModalBody>
        <Flex
          gap={{ default: "gapMd" }}
          alignItems={{ default: "alignItemsCenter" }}
          className="pf-v6-u-mb-md"
        >
          <div className="glodrik-narrow-field">
            <MenuSelect
              id="preview-job"
              ariaLabel="About"
              value={chosen}
              onChange={setJobId}
              options={[
                { value: "", label: "The test" },
                ...finished.map((j) => ({
                  value: j.id,
                  label: `#${j.number} ${j.template_name}: ${j.status}`,
                })),
              ]}
            />
          </div>
          {email && (
            <ToggleGroup aria-label="Show the mail as" isCompact>
              <ToggleGroupItem
                text="HTML"
                buttonId="preview-html"
                isSelected={view === "html"}
                onChange={() => setView("html")}
              />
              <ToggleGroupItem
                text="Plain text"
                buttonId="preview-text"
                isSelected={view === "text"}
                onChange={() => setView("text")}
              />
            </ToggleGroup>
          )}
        </Flex>
        {(mail.error || jobs.error) && (
          <Alert variant="danger" isInline isPlain title={mail.error ?? jobs.error} />
        )}
        {mail.data && (
          <>
            {!mail.data.links && (
              <Alert
                variant="warning"
                isInline
                isPlain
                className="pf-v6-u-mb-sm"
                title="No links to the job: the backend's GLODRIK_URL isn't set. Set it to the address users open Glodrik at."
              />
            )}
            {email && (
              <p className="pf-v6-u-mb-sm">
                <span className="glodrik-muted">Subject:</span> {mail.data.subject}
              </p>
            )}
            {mail.data.card ? (
              <AdaptiveCardView card={mail.data.card} />
            ) : mail.data.slack ? (
              <SlackMessageView message={mail.data.slack} />
            ) : view === "html" ? (
              <iframe
                title="Mail preview"
                srcDoc={mail.data.html}
                sandbox=""
                className="glodrik-mail-preview"
              />
            ) : (
              <pre className="glodrik-mail-preview glodrik-mono">{mail.data.text}</pre>
            )}
          </>
        )}
      </ModalBody>
    </Modal>
  );
}
