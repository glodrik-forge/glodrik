// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a notifier: a page of its own, on the project form's blueprint (AGENTS.md, "Page frame";
// docs: design/notifications.md). A webhook URL is write-only: an empty field keeps the stored one.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  PageSection,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import { createElement, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import { api, type Credential, can, type Notifier, usableBy } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { credentialOption } from "../components/CredentialIcon";
import { FieldHelp, HelpCheckbox, Helper, MenuSelect, Section } from "../components/FormCard";
import { TIME_ZONE, ZONES } from "../components/format";
import { KindTitle } from "../components/KindTitle";
import { NotifierIcon } from "../components/NotificationsCard";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { SecretInput } from "../components/SecretInput";
import { useLoad } from "../components/useLoad";
import { KIND_TONES, notifierIcon } from "../kindIcons";
import {
  EMAIL,
  KIND_HELP,
  KIND_OPTIONS,
  parseRecipients,
  SLACK_WEBHOOK,
  TEAMS_WEBHOOK,
} from "../notifications";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function NotifierFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const notifier = useLoad(
    (s) => (id ? api.get<Notifier>(`/notifiers/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(notifier);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !notifier.data) {
    return (
      <PageSection>
        {notifier.error ? (
          <Alert variant="danger" isInline title={notifier.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <NotifierForm key={notifier.data?.id ?? "new"} notifier={notifier.data} owners={owners} />;
}

function NotifierForm({ notifier, owners }: { notifier?: Notifier; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, notifier);
  const [name, setName] = useState(notifier?.name ?? "");
  const [description, setDescription] = useState(notifier?.description ?? "");
  const [kind, setKind] = useState<Notifier["kind"]>(notifier?.kind ?? "email");
  const [credentialId, setCredentialId] = useState(notifier?.credential_id ?? "");
  const [webhook, setWebhook] = useState("");
  const [webhookUnlocked, setWebhookUnlocked] = useState(false);
  const [sender, setSender] = useState(notifier?.sender ?? "");
  const [recipients, setRecipients] = useState((notifier?.recipients ?? []).join("\n"));
  const [launcher, setLauncher] = useState(notifier?.notify_launcher ?? false);
  const [timezone, setTimezone] = useState(notifier?.timezone ?? TIME_ZONE);
  const [output, setOutput] = useState(notifier?.include_output ?? true);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = notifier ? `/notifications/${notifier.id}` : "/notifications";
  useBreadcrumb(
    notifier
      ? [{ label: notifier.name, to: back }, { label: "Edit" }]
      : [{ label: "New notifier" }],
  );

  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : notifier?.organization_id;
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const usable = (k: string) =>
    (creds.data ?? []).filter(
      (c) =>
        c.kind === k &&
        ((can(c, "use") && usableBy(c, ownerTeam(owner))) || c.id === notifier?.credential_id),
    );
  const smtp = usable("smtp");
  const entra = usable("entra");
  const list = parseRecipients(recipients);
  const pattern = kind === "slack" ? SLACK_WEBHOOK : TEAMS_WEBHOOK;
  const webhookBad = Boolean(webhook.trim()) && !pattern.test(webhook.trim());
  const webhookOk = webhook.trim()
    ? !webhookBad
    : Boolean(notifier?.has_webhook_url) && !webhookUnlocked;
  const senderBad = Boolean(sender.trim()) && !EMAIL.test(sender.trim());
  const valid = Boolean(
    name.trim() &&
      owner &&
      (kind !== "email"
        ? webhookOk
        : credentialId &&
          EMAIL.test(sender.trim()) &&
          list !== null &&
          (list.length > 0 || launcher)),
  );

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: name.trim(),
      description: description.trim(),
      timezone,
      include_output: output,
      ...ownerFields(owner),
      ...(kind !== "email"
        ? {
            ...(kind === "teams" ? { credential_id: credentialId || null } : {}),
            ...(webhook.trim() ? { webhook_url: webhook.trim() } : {}),
          }
        : {
            credential_id: credentialId,
            sender: sender.trim(),
            recipients: list,
            notify_launcher: launcher,
          }),
    };
    setBusy(true);
    setError(null);
    try {
      let saved: Notifier;
      if (notifier) {
        delete body.organization_id;
        saved = await api.patch<Notifier>(`/notifiers/${notifier.id}`, body);
      } else {
        saved = await api.post<Notifier>("/notifiers", { ...body, kind });
      }
      navigate(`/notifications/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const webhookField = (label: string, help: React.ReactNode) => (
    <FormGroup
      label={label}
      isRequired
      fieldId="n-webhook"
      className="glodrik-form-wide"
      labelHelp={
        <FieldHelp label={label}>{help} It's secret: anyone with it can post there.</FieldHelp>
      }
    >
      <SecretInput
        id="n-webhook"
        label={label}
        value={webhook}
        onChange={setWebhook}
        mono
        validated={webhookBad ? "error" : "default"}
        stored={Boolean(notifier?.has_webhook_url)}
        unlocked={webhookUnlocked}
        onUnlock={setWebhookUnlocked}
      />
      {webhookBad ? (
        <Helper variant="error">
          Not a {kind === "slack" ? "Slack incoming webhook" : "Workflows webhook"} URL.
        </Helper>
      ) : (
        notifier?.has_webhook_url &&
        !webhookUnlocked &&
        notifier.webhook_host && <Helper>To {notifier.webhook_host}</Helper>
      )}
    </FormGroup>
  );

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="notifier" icon={{ Icon: notifierIcon(kind), tone: KIND_TONES.notifier }}>
            {notifier ? "Edit notifier" : "New notifier"}
          </KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="notifier-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || creds.error) && (
            <Alert variant="danger" isInline title={error ?? creds.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="n-name">
                <TextInput
                  id="n-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!notifier}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="n-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    Who may change it; those with use on it attach it to what they may edit.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="n-owner"
                  owners={owners}
                  value={owner}
                  onChange={(v) => {
                    setOwner(v);
                    setCredentialId("");
                  }}
                />
              </FormGroup>
              <FormGroup
                label="Type"
                isRequired
                fieldId="n-kind"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Type">
                    {KIND_HELP[kind]}
                    {notifier && " The type can't be changed later."}
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="n-kind"
                  value={kind}
                  isDisabled={Boolean(notifier)}
                  onChange={(v) => {
                    setKind(v as Notifier["kind"]);
                    setCredentialId("");
                    setWebhook("");
                  }}
                  options={KIND_OPTIONS.map((o) => ({
                    ...o,
                    icon: <NotifierIcon kind={o.value} />,
                  }))}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="n-description" className="glodrik-form-wide">
                <TextArea
                  id="n-description"
                  value={description}
                  onChange={(_e, v) => setDescription(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>
          <Section
            title={kind === "email" ? "Mail" : kind === "teams" ? "Teams channel" : "Slack channel"}
            icon={createElement(notifierIcon(kind))}
          >
            <div className="glodrik-form-grid">
              {kind === "slack" &&
                webhookField(
                  "Incoming webhook URL",
                  "From the Slack app's Incoming Webhooks page, one per channel.",
                )}
              {kind === "teams" && (
                <>
                  {webhookField(
                    "Workflows webhook URL",
                    'From the channel\'s workflow "When a Teams webhook request is received".',
                  )}
                  <FormGroup
                    label="Microsoft Entra app"
                    fieldId="n-entra"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Microsoft Entra app">
                        For a workflow that only accepts users of your tenant: Glodrik sends this
                        app's token. A credential of type Microsoft Entra app.
                      </FieldHelp>
                    }
                  >
                    <MenuSelect
                      id="n-entra"
                      value={credentialId}
                      onChange={setCredentialId}
                      options={[
                        { value: "", label: "None" },
                        ...entra.map((c) => credentialOption(c)),
                      ]}
                    />
                  </FormGroup>
                </>
              )}
              {kind === "email" && (
                <>
                  <FormGroup
                    label="Mail server"
                    isRequired
                    fieldId="n-credential"
                    labelHelp={
                      <FieldHelp label="Mail server">
                        A credential of type mail server (SMTP).
                      </FieldHelp>
                    }
                  >
                    <MenuSelect
                      id="n-credential"
                      value={credentialId}
                      onChange={setCredentialId}
                      isDisabled={!smtp.length}
                      placeholder={
                        !organizationId
                          ? "Choose the owner first"
                          : smtp.length
                            ? "Choose a mail server"
                            : "No mail server credential yet"
                      }
                      options={smtp.map((c) => credentialOption(c, `${c.name} (${c.url})`))}
                    />
                    {organizationId && creds.data && !smtp.length && (
                      <Helper>
                        Add one under <Link to="/credentials/new">Credentials</Link>.
                      </Helper>
                    )}
                  </FormGroup>
                  <FormGroup label="Sender" isRequired fieldId="n-sender">
                    <TextInput
                      id="n-sender"
                      value={sender}
                      onChange={(_e, v) => setSender(v)}
                      isRequired
                      validated={senderBad ? "error" : "default"}
                    />
                    {senderBad && <Helper variant="error">Not an e-mail address.</Helper>}
                  </FormGroup>
                  <FormGroup
                    label="Recipients"
                    fieldId="n-recipients"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Recipients">
                        One per line, or separated by commas.
                      </FieldHelp>
                    }
                  >
                    <TextArea
                      id="n-recipients"
                      value={recipients}
                      onChange={(_e, v) => setRecipients(v)}
                      rows={3}
                      className="glodrik-mono"
                      resizeOrientation="vertical"
                      validated={list === null ? "error" : "default"}
                    />
                    {list === null && (
                      <Helper variant="error">One of them isn't an e-mail address.</Helper>
                    )}
                  </FormGroup>
                  <div className="glodrik-form-wide">
                    <HelpCheckbox
                      id="n-launcher"
                      label="Also whoever launched the job"
                      isChecked={launcher}
                      onChange={(_e, on) => setLauncher(on)}
                      help="To the e-mail address of their user; for a schedule's runs, its owner. Users without one get nothing."
                    />
                  </div>
                </>
              )}
            </div>
          </Section>
          <Section title="Message">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Time zone"
                fieldId="n-timezone"
                labelHelp={
                  <FieldHelp label="Time zone">
                    For the times in its {kind === "email" ? "mails" : "messages"}.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="n-timezone"
                  value={timezone}
                  onChange={setTimezone}
                  filter
                  options={[...new Set([timezone, "UTC", ...ZONES])].map((z) => ({
                    value: z,
                    label: z,
                  }))}
                />
              </FormGroup>
              <div className="glodrik-form-wide">
                <HelpCheckbox
                  id="n-output"
                  label="Include task output"
                  isChecked={output}
                  onChange={(_e, on) => setOutput(on)}
                  help={`Failed tasks' messages, error output and return codes, as the job's output shows them (secrets masked, no_log tasks hidden). Off: only the task, its hosts and where it is.${kind !== "email" ? " Everyone in the channel sees them." : ""}`}
                />
              </div>
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {notifier ? "Save changes" : "Create notifier"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
