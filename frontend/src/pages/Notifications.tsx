// The Notifications page (docs: design/notifications.md): the organization's notifiers, where each is attached,
// and what it sent. Notifiers are owned like credentials; they're attached on the places they report on
// (NotificationsTab). ?notifier= opens one.
import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import {
  Alert, Button, Checkbox, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormSelect, FormSelectOption, Modal,
  ModalBody, ModalFooter, ModalHeader, PageSection, SearchInput, TextArea, TextInput, Title, ToggleGroup, ToggleGroupItem,
  Toolbar, ToolbarContent, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import BellIcon from "@patternfly/react-icons/dist/esm/icons/bell-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { api, can, usableBy, type Credential, type Job, type MailPreview, type Notification, type Notifier, type Subscription } from "../api";
import { AdaptiveCardView } from "../components/AdaptiveCardView";
import { SlackMessageView } from "../components/SlackMessageView";
import { ConfirmModal } from "../components/ConfirmModal";
import { EVENT_LABELS, NOTIFIER_LABELS, NotifierIcon } from "../components/NotificationsCard";
import { Helper, MenuSelect } from "../components/FormCard";
import { CredentialLink, credentialOption } from "../components/CredentialIcon";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import PaperPlaneIcon from "@patternfly/react-icons/dist/esm/icons/paper-plane-icon";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { formatAgo, formatTime, TIME_ZONE, ZONES } from "../components/format";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useInTeam, useOwners, type Owners } from "../owners";

const EMAIL = /^[^@\s<>"',;]+@[^@\s<>"',;]+\.[^@\s<>"',;]+$/;
const SLACK_WEBHOOK = /^https:\/\/hooks\.slack(-gov)?\.com\/services\/\S+$/;
const WEBHOOK = /^https:\/\/[^\s/]+\.(logic\.azure\.com|powerplatform\.com|logic\.azure\.us|powerautomate\.us)(:\d+)?\/\S+$/i;
const SCOPE_WORDS: Record<string, string> = {
  organization: "Organization", team: "Team", folder: "Folder", template: "Template", project: "Project syncs", inventory: "Inventory syncs",
};

/** "a@x.com, b@y.com\nc@z.com" → addresses; null if one isn't an address. */
export function parseRecipients(text: string): string[] | null {
  const parts = text.split(/[\s,;]+/).filter(Boolean);
  return parts.every((p) => EMAIL.test(p)) ? [...new Set(parts)] : null;
}

function scopeLink(x: Subscription): string | null {
  return x.scope_type === "template" ? `/templates/${x.scope_id}` : x.scope_type === "project" ? `/projects/${x.scope_id}`
    : x.scope_type === "inventory" ? `/inventories/${x.scope_id}?tab=sources` : x.scope_type === "folder" ? `/templates?folder=${x.scope_id}`
      : x.scope_type === "team" ? `/templates?team=${x.scope_id}` : "/organization";
}

function NotifierModal({ notifier, owners, organizationId, onClose, onDone }: {
  notifier?: Notifier; owners: Owners; organizationId: string; onClose: () => void; onDone: () => void;
}) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s), [organizationId]);
  const [name, setName] = useState(notifier?.name ?? "");
  const [description, setDescription] = useState(notifier?.description ?? "");
  const [owner, setOwner] = useOwner(owners, notifier);
  const [kind, setKind] = useState<Notifier["kind"]>(notifier?.kind ?? "email");
  const [credentialId, setCredentialId] = useState(notifier?.credential_id ?? "");
  const [webhook, setWebhook] = useState("");
  const [sender, setSender] = useState(notifier?.sender ?? "");
  const [recipients, setRecipients] = useState((notifier?.recipients ?? []).join("\n"));
  const [launcher, setLauncher] = useState(notifier?.notify_launcher ?? false);
  const [timezone, setTimezone] = useState(notifier?.timezone ?? TIME_ZONE);
  const [output, setOutput] = useState(notifier?.include_output ?? true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const smtp = (creds.data ?? []).filter((c) => c.kind === "smtp" && ((can(c, "use") && usableBy(c, ownerTeam(owner))) || c.id === notifier?.credential_id));
  const entra = (creds.data ?? []).filter((c) => c.kind === "entra" && ((can(c, "use") && usableBy(c, ownerTeam(owner))) || c.id === notifier?.credential_id));
  const list = parseRecipients(recipients);
  const pattern = kind === "slack" ? SLACK_WEBHOOK : WEBHOOK;
  const webhookOk = webhook.trim() ? pattern.test(webhook.trim()) : !!notifier?.has_webhook_url;
  const valid = !!name.trim() && !!owner && (kind !== "email" ? webhookOk
    : !!credentialId && EMAIL.test(sender.trim()) && list !== null && (list.length > 0 || launcher));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = { name: name.trim(), description: description.trim(), timezone, include_output: output,
      ...ownerFields(owner),
      ...(kind !== "email"
        ? { ...(kind === "teams" ? { credential_id: credentialId || null } : {}), ...(webhook.trim() ? { webhook_url: webhook.trim() } : {}) }
        : { credential_id: credentialId, sender: sender.trim(), recipients: list, notify_launcher: launcher }) };
    setBusy(true);
    setError(null);
    try {
      if (notifier) {
        delete body.organization_id;
        await api.patch(`/notifiers/${notifier.id}`, body);
      } else {
        await api.post("/notifiers", { ...body, kind });
      }
      onDone();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="notifier-title">
      <ModalHeader title={notifier ? `Edit ${notifier.name}` : "New notifier"} labelId="notifier-title"
        description={kind === "teams" ? "A message to a Teams channel, through a Workflows webhook."
          : kind === "slack" ? "A message to a Slack channel, through a Slack app's incoming webhook." : "E-mail through a mail server credential."} />
      <ModalBody>
        <Form id="notifier-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Name" isRequired fieldId="n-name">
            <TextInput id="n-name" value={name} onChange={(_e, v) => setName(v)} isRequired maxLength={127} autoFocus />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="n-owner">
            <OwnerSelect id="n-owner" owners={owners} value={owner} onChange={setOwner} />
            <Helper>Who may change it; those with use on it attach it to what they may edit.</Helper>
          </FormGroup>
          {!notifier && (
            <FormGroup label="Sends" fieldId="n-kind">
              <ToggleGroup aria-label="Sends">
                <ToggleGroupItem text="E-mail" buttonId="n-kind-email" isSelected={kind === "email"}
                  onChange={() => { setKind("email"); setCredentialId(""); }} />
                <ToggleGroupItem text="Microsoft Teams" buttonId="n-kind-teams" isSelected={kind === "teams"}
                  onChange={() => { setKind("teams"); setCredentialId(""); }} />
                <ToggleGroupItem text="Slack" buttonId="n-kind-slack" isSelected={kind === "slack"}
                  onChange={() => { setKind("slack"); setCredentialId(""); }} />
              </ToggleGroup>
            </FormGroup>
          )}
          {kind === "slack" && (
            <FormGroup label="Incoming webhook URL" isRequired={!notifier?.has_webhook_url} fieldId="n-webhook">
              <TextInput id="n-webhook" type="password" value={webhook} onChange={(_e, v) => setWebhook(v)} autoComplete="off"
                className="glodrik-mono" placeholder={notifier?.has_webhook_url ? "••••••••" : "https://hooks.slack.com/services/…"}
                validated={webhook.trim() && !SLACK_WEBHOOK.test(webhook.trim()) ? "error" : "default"} />
              <Helper>
                {notifier?.has_webhook_url ? <>Stored ({notifier.webhook_host}); enter a new one to replace it. </> : null}
                From the Slack app's Incoming Webhooks page, one per channel. It's secret: anyone with it can post there.
              </Helper>
            </FormGroup>
          )}
          {kind === "teams" && (
            <>
              <FormGroup label="Workflows webhook URL" isRequired={!notifier?.has_webhook_url} fieldId="n-webhook">
                <TextInput id="n-webhook" type="password" value={webhook} onChange={(_e, v) => setWebhook(v)} autoComplete="off"
                  className="glodrik-mono" placeholder={notifier?.has_webhook_url ? "••••••••" : "https://….logic.azure.com/workflows/…"}
                  validated={webhook.trim() && !WEBHOOK.test(webhook.trim()) ? "error" : "default"} />
                <Helper>
                  {notifier?.has_webhook_url ? <>Stored ({notifier.webhook_host}); enter a new one to replace it. </> : null}
                  From the channel's workflow "When a Teams webhook request is received". It's secret: anyone with it can post there.
                </Helper>
              </FormGroup>
              <FormGroup label="Microsoft Entra app" fieldId="n-entra">
                <MenuSelect id="n-entra" value={credentialId} onChange={setCredentialId}
                  options={[{ value: "", label: "None: the workflow accepts anyone with the URL" }, ...entra.map((c) => credentialOption(c))]} />
                <Helper>For a workflow that only accepts users of your tenant: Glodrik sends this app's token. A credential of type Microsoft Entra app.</Helper>
              </FormGroup>
            </>
          )}
          {kind === "email" && (<>
          <FormGroup label="Mail server" isRequired fieldId="n-credential">
            <MenuSelect id="n-credential" value={credentialId} onChange={setCredentialId} isDisabled={!smtp.length}
              placeholder={smtp.length ? "Choose a mail server" : "No mail server credentials yet"}
              options={smtp.map((c) => credentialOption(c, `${c.name} (${c.url})`))} />
            <Helper>A credential of type mail server (SMTP){smtp.length ? "" : <>: add one under <Link to="/credentials">Credentials</Link></>}.</Helper>
          </FormGroup>
          <FormGroup label="Sender" isRequired fieldId="n-sender">
            <TextInput id="n-sender" value={sender} onChange={(_e, v) => setSender(v)} isRequired placeholder="glodrik@example.com"
              validated={sender.trim() && !EMAIL.test(sender.trim()) ? "error" : "default"} />
          </FormGroup>
          <FormGroup label="Recipients" fieldId="n-recipients">
            <TextArea id="n-recipients" value={recipients} onChange={(_e, v) => setRecipients(v)} rows={3} className="glodrik-mono"
              placeholder="linux-ops@example.com" validated={list === null ? "error" : "default"} />
            <Helper>{list === null ? "One of them isn't an e-mail address." : "One per line, or separated by commas."}</Helper>
          </FormGroup>
          <Checkbox id="n-launcher" label="Also whoever launched the job" isChecked={launcher} onChange={(_e, on) => setLauncher(on)}
            description="To the e-mail address of their user; for a schedule's runs, its owner. Users without one get nothing." />
          </>)}
          <FormGroup label="Time zone" fieldId="n-timezone">
            <FormSelect id="n-timezone" value={timezone} onChange={(_e, v) => setTimezone(v)}>
              {[...new Set([timezone, "UTC", ...ZONES])].map((z) => <FormSelectOption key={z} value={z} label={z} />)}
            </FormSelect>
            <Helper>For the times in its {kind !== "email" ? "messages" : "mails"}.</Helper>
          </FormGroup>
          <Checkbox id="n-output" label="Include task output" isChecked={output} onChange={(_e, on) => setOutput(on)}
            description={`Failed tasks' messages, error output and return codes, as the job's output shows them (secrets masked, no_log tasks hidden). Off: only the task, its hosts and where it is.${kind !== "email" ? " Everyone in the channel sees them." : ""}`} />
          <FormGroup label="Description" fieldId="n-description">
            <TextInput id="n-description" value={description} onChange={(_e, v) => setDescription(v)} maxLength={500} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="notifier-form" isLoading={busy} isDisabled={busy || !valid}>{notifier ? "Save" : "Create"}</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

/** The notifier's mail about a recent job (or its test mail), as it would be sent; nothing is sent. */
function PreviewModal({ notifier, organizationId, onClose }: { notifier: Notifier; organizationId: string; onClose: () => void }) {
  const jobs = useLoad((s) => api.get<Job[]>(`/jobs?organization=${organizationId}`, s), [organizationId]);
  const finished = (jobs.data ?? []).filter((j) => ["successful", "failed", "error"].includes(j.status)).slice(0, 30);
  const [jobId, setJobId] = useState<string | null>(null);
  const chosen = jobId ?? finished.find((j) => j.status !== "successful")?.id ?? finished[0]?.id ?? "";
  const [view, setView] = useState<"html" | "text">("html");
  const mail = useLoad((s) => (jobs.data ? api.get<MailPreview>(`/notifiers/${notifier.id}/preview${chosen ? `?job_id=${chosen}` : ""}`, s)
    : Promise.resolve(null)), [notifier.id, chosen, !!jobs.data]);
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="preview-title">
      <ModalHeader title={`Preview of ${notifier.name}'s ${notifier.kind !== "email" ? "messages" : "mails"}`} labelId="preview-title"
        description={notifier.kind !== "email" ? `The message as it would be posted about a recent job, roughly as ${notifier.kind === "teams" ? "Teams" : "Slack"} shows it; nothing is sent.`
          : "As it would be sent about a recent job; nothing is sent."} />
      <ModalBody>
        <Flex gap={{ default: "gapMd" }} alignItems={{ default: "alignItemsCenter" }} className="pf-v6-u-mb-md">
          <FormSelect id="preview-job" aria-label="Mail about" value={chosen} onChange={(_e, v) => setJobId(v)} style={{ maxWidth: "28rem" }}>
            <FormSelectOption value="" label="The test mail" />
            {finished.map((j) => <FormSelectOption key={j.id} value={j.id} label={`#${j.number} ${j.template_name}: ${j.status}`} />)}
          </FormSelect>
          {notifier.kind === "email" && <ToggleGroup aria-label="Show the mail as" isCompact>
            <ToggleGroupItem text="HTML" buttonId="preview-html" isSelected={view === "html"} onChange={() => setView("html")} />
            <ToggleGroupItem text="Plain text" buttonId="preview-text" isSelected={view === "text"} onChange={() => setView("text")} />
          </ToggleGroup>}
        </Flex>
        {(mail.error || jobs.error) && <Alert variant="danger" isInline isPlain title={mail.error ?? jobs.error} />}
        {mail.data && (
          <>
            {!mail.data.links && (
              <Alert variant="warning" isInline isPlain className="pf-v6-u-mb-sm"
                title="No links to the job: the API's GLODRIK_URL isn't set. Set it to the address users open Glodrik at." />
            )}
            {notifier.kind === "email" && <p className="pf-v6-u-mb-sm"><span className="glodrik-muted">Subject:</span> {mail.data.subject}</p>}
            {mail.data.card ? <AdaptiveCardView card={mail.data.card} />
              : mail.data.slack ? <SlackMessageView message={mail.data.slack} />
              : view === "html"
                ? <iframe title="Mail preview" srcDoc={mail.data.html} sandbox="" className="glodrik-mail-preview" />
                : <pre className="glodrik-mail-preview glodrik-mono">{mail.data.text}</pre>}
          </>
        )}
      </ModalBody>
      <ModalFooter><Button variant="secondary" onClick={onClose}>Close</Button></ModalFooter>
    </Modal>
  );
}

// Badges with their icons, as a job's (StatusLabel): waiting to be sent is grey with a clock, not "running".
const STATUS_LOOK: Record<Notification["status"], { tone: string; icon: React.ReactNode }> = {
  sent: { tone: "success", icon: <CheckCircleIcon /> },
  failed: { tone: "danger", icon: <ExclamationCircleIcon /> },
  pending: { tone: "neutral", icon: <OutlinedClockIcon /> },
};

function NotifierDetails({ notifier, onPreview, onClose }: { notifier: Notifier; onPreview: () => void; onClose: () => void }) {
  const subs = useLoad((s) => api.get<Subscription[]>(`/notification-subscriptions?notifier=${notifier.id}`, s), [notifier.id]);
  const sent = useLoad((s) => api.get<Notification[]>(`/notifiers/${notifier.id}/notifications?limit=20`, s), [notifier.id]);
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="notifier-details">
      <ModalHeader title={notifier.name} labelId="notifier-details"
        description={notifier.kind === "teams" ? `To a Teams channel, through the workflow at ${notifier.webhook_host}`
          : notifier.kind === "slack" ? `To a Slack channel, through an incoming webhook of ${notifier.webhook_host}`
          : `From ${notifier.sender} to ${[...notifier.recipients, ...(notifier.notify_launcher ? ["whoever launched the job"] : [])].join(", ") || "nobody"}`} />
      <ModalBody>
        <Title headingLevel="h3" size="md">Attached to</Title>
        {subs.data && !subs.data.length ? <p className="glodrik-muted">Nothing yet: attach it on a template, folder, project or inventory, or the organization.</p> : (
          <Table aria-label="Attached to" variant="compact">
            <Thead><Tr><Th>Place</Th><Th>Events</Th></Tr></Thead>
            <Tbody>
              {(subs.data ?? []).map((x) => (
                <Tr key={x.id}>
                  <Td dataLabel="Place"><span className="glodrik-muted glodrik-small">{SCOPE_WORDS[x.scope_type]}</span>{" "}
                    {scopeLink(x) ? <Link to={scopeLink(x)!}>{x.scope_name}</Link> : x.scope_name}</Td>
                  <Td dataLabel="Events">{x.events.map((e) => EVENT_LABELS[e]).join(", ")}</Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
        <Title headingLevel="h3" size="md" className="pf-v6-u-mt-lg">Recently</Title>
        {sent.data && !sent.data.length ? <p className="glodrik-muted">Nothing sent yet. Send a test from the list.</p> : (
          <Table aria-label="Recent notifications" variant="compact">
            <Thead><Tr><Th>When</Th><Th>Subject</Th><Th>To</Th><Th>Result</Th></Tr></Thead>
            <Tbody>
              {(sent.data ?? []).map((n) => (
                <Tr key={n.id}>
                  <Td dataLabel="When" modifier="nowrap">
                    <Tooltip content={formatTime(n.created_at)}><span tabIndex={0}>{formatAgo(n.created_at)}</span></Tooltip>
                  </Td>
                  <Td dataLabel="Subject">
                    {n.job_id ? <Link to={`/jobs/${n.job_id}`}>{n.subject ?? n.event}</Link> : n.subject ?? (n.event === "test" ? "Test" : n.event)}
                  </Td>
                  <Td dataLabel="To" className="glodrik-small">{n.recipients.join(", ") || "–"}</Td>
                  <Td dataLabel="Result">
                    <span className={`glodrik-badge glodrik-badge-compact glodrik-badge-${STATUS_LOOK[n.status].tone}`}>{STATUS_LOOK[n.status].icon}{n.status}</span>
                    {n.last_error && <div className="glodrik-danger-text glodrik-small">{n.attempts > 1 ? `${n.attempts} attempts: ` : ""}{n.last_error}</div>}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </ModalBody>
      <ModalFooter>
        <Button variant="secondary" onClick={onPreview}>{notifier.kind !== "email" ? "Preview the message" : "Preview the mail"}</Button>
        <Button variant="link" onClick={onClose}>Close</Button>
      </ModalFooter>
    </Modal>
  );
}

export function NotificationsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const [params, setParams] = useSearchParams();
  const notifiers = useInTeam(useLoad((s) => (org ? api.get<Notifier[]>(`/notifiers?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]), owners);
  const creds = useLoad((s) => (org ? api.get<Credential[]>(`/credentials?organization=${org.id}`, s) : Promise.resolve([])), [org?.id]);
  const [search, setSearch] = useState("");
  const [editing, setEditing] = useState<Notifier | "new" | null>(null);
  const [deleting, setDeleting] = useState<Notifier | null>(null);
  const [previewing, setPreviewing] = useState<Notifier | null>(null);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const all = notifiers.data ?? [];
  const q = search.trim().toLowerCase();
  const shown = all.filter((n) => !q || [n.name, n.description, n.sender, ...n.recipients].some((v) => v.toLowerCase().includes(q)));
  const paging = usePaging(shown, search);
  const rows = paging.shown;
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const open = all.find((n) => n.id === params.get("notifier"));
  const show = (n: Notifier | null) => setParams(n ? { notifier: n.id } : {}, { replace: true });
  const server = (id: string) => creds.data?.find((c) => c.id === id);

  async function test(n: Notifier) {
    setResult(null);
    try {
      const out = await api.post<Notification>(`/notifiers/${n.id}/test`, {});
      setResult(out.status === "sent" ? { ok: true, text: `${n.name}: a test went to ${out.recipients.join(", ")}.` }
        : { ok: false, text: `${n.name}: ${out.last_error ?? "not sent"}` });
    } catch (e) {
      setResult({ ok: false, text: `${n.name}: ${e instanceof Error ? e.message : String(e)}` });
    }
  }

  useListKeys({
    table: "table.glodrik-notifiers", search: "input[aria-label='Find a notifier']", onNew: mayCreate ? () => setEditing("new") : undefined,
    actions: {
      t: (i) => { const n = rows[i]; if (n && can(n, "edit")) void test(n); },
      e: (i) => { const n = rows[i]; if (n && can(n, "edit")) setEditing(n); },
    },
    help: [{ keys: ["t"], label: "Send a test" }, { keys: ["e"], label: "Edit the notifier" }, ...(mayCreate ? [{ keys: ["n"], label: "New notifier" }] : [])],
  });

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}>
          <div>
            <Title headingLevel="h1">Notifications</Title>
            <p className="glodrik-muted">Who hears about jobs and syncs: attach a notifier on a template, folder, project, inventory or the organization.</p>
          </div>
          {mayCreate && <Button icon={<PlusIcon />} onClick={() => setEditing("new")}>New notifier</Button>}
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {notifiers.error && <Alert variant="danger" isInline title={notifiers.error} className="pf-v6-u-mb-md" />}
        {result && <Alert variant={result.ok ? "success" : "danger"} isInline title={result.text} className="pf-v6-u-mb-md"
          actionClose={<Button variant="plain" aria-label="Close" onClick={() => setResult(null)}>×</Button>} />}
        {notifiers.data && !all.length ? (
          <EmptyState titleText="No notifiers yet" headingLevel="h2" icon={BellIcon}>
            <EmptyStateBody>A notifier mails a list of people, or posts to a Microsoft Teams or Slack channel, when the jobs it's attached to start, succeed, fail, or a scheduled run doesn't start.</EmptyStateBody>
            {mayCreate && <Button onClick={() => setEditing("new")}>New notifier</Button>}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Find a notifier" placeholder="Find a notifier…" value={search}
                    onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Notifiers" className="glodrik-notifiers" variant="compact">
              <Thead><Tr><Th>Notifier</Th><Th>Sends through</Th><Th>To</Th><Th>Owner</Th><Th screenReaderText="Actions" /></Tr></Thead>
              <Tbody>
                {rows.map((n) => (
                  <Tr key={n.id} isClickable onRowClick={(e) => { if (!(e?.target as HTMLElement).closest("a,button")) show(n); }}>
                    <Td dataLabel="Notifier">
                      <Button variant="link" isInline className="glodrik-strong" onClick={() => show(n)}>{n.name}</Button>
                      {n.description && <div className="glodrik-muted glodrik-small glodrik-ellipsis">{n.description}</div>}
                    </Td>
                    {n.kind === "slack" ? (
                      <>
                        <Td dataLabel="Sends through">Slack<div className="glodrik-muted glodrik-small">incoming webhook</div></Td>
                        <Td dataLabel="To" className="glodrik-small">the webhook's channel<div className="glodrik-muted glodrik-mono">{n.webhook_host}</div></Td>
                      </>
                    ) : n.kind === "teams" ? (
                      <>
                        <Td dataLabel="Sends through">Microsoft Teams
                          <div className="glodrik-muted glodrik-small">{n.credential_id ? <>with {(() => { const c = server(n.credential_id); return c ? <CredentialLink c={c} /> : "an Entra app"; })()}</> : "Workflows webhook"}</div></Td>
                        <Td dataLabel="To" className="glodrik-small">the workflow's channel<div className="glodrik-muted glodrik-mono">{n.webhook_host}</div></Td>
                      </>
                    ) : (
                      <>
                        <Td dataLabel="Sends through">{(() => { const c = server(n.credential_id ?? ""); return c ? <CredentialLink c={c} /> : <span className="glodrik-muted">not visible to you</span>; })()}
                          <div className="glodrik-muted glodrik-small">from {n.sender}</div></Td>
                        <Td dataLabel="To" className="glodrik-small">
                          {[...n.recipients, ...(n.notify_launcher ? ["whoever launched it"] : [])].join(", ")}
                        </Td>
                      </>
                    )}
                    <Td dataLabel="Owner" modifier="nowrap">{owners.ownerLabel(n)}</Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions name={n.name}
                        main={can(n, "edit") && { label: "Send a test", icon: <PaperPlaneIcon />, onClick: () => void test(n) }}
                        edit={can(n, "edit") && (() => setEditing(n))} remove={can(n, "edit") && (() => setDeleting(n))}
                        more={[{ label: n.kind !== "email" ? "Preview the message" : "Preview the mail", onClick: () => setPreviewing(n) }]}>
                        <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                      </RowActions>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {editing && org && (
        <NotifierModal notifier={editing === "new" ? undefined : editing} owners={owners} organizationId={org.id}
          onClose={() => setEditing(null)} onDone={notifiers.reload} />
      )}
      {open && <NotifierDetails notifier={open} onPreview={() => { show(null); setPreviewing(open); }} onClose={() => show(null)} />}
      {previewing && org && <PreviewModal notifier={previewing} organizationId={org.id} onClose={() => setPreviewing(null)} />}
      {deleting && (
        <ConfirmModal title="Delete notifier?" confirm="Delete notifier" icon={<TrashIcon />}
          action={() => api.delete(`/notifiers/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); notifiers.reload(); }}>
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Notifier">
            <li>
              <NotifierIcon kind={deleting.kind} />
              <span className="glodrik-strong glodrik-break">{deleting.name}</span>
              <span className="glodrik-dialog-chip glodrik-chip">{NOTIFIER_LABELS[deleting.kind]}</span>
            </li>
          </ul>
          <p>It's removed wherever it's attached; nothing more is sent through it.</p>
        </ConfirmModal>
      )}
    </>
  );
}
