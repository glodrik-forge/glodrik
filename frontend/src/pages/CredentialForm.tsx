// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a credential: a page of its own, on the project form's blueprint (AGENTS.md, "Page frame").
// Secrets are write-only: an empty field keeps what's stored.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  PageSection,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { createElement, useState } from "react";
import { useNavigate, useParams } from "react-router";
import {
  api,
  type ConnectionSettings,
  type Credential,
  type CredentialKind,
  countCertificates,
  type Platform,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CredentialIcon } from "../components/CredentialIcon";
import {
  FieldHelp,
  HelpCheckbox,
  MenuSelect,
  type MoreOption,
  MoreOptions,
  Section,
} from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, useOwner } from "../components/OwnerSelect";
import { SecretInput } from "../components/SecretInput";
import { useLoad } from "../components/useLoad";
import {
  ASKABLE,
  CONNECTION_OPTIONS,
  type ConnectionMenu,
  connectionFields,
  connectionLabel,
  defaultPort,
  isSet,
  KIND_CARD,
  KIND_HELP,
  KIND_OPTIONS,
  machineValid,
  PLATFORM_OPTIONS,
  SECRETS,
  type SecretField,
  secretFields,
  secretLabel,
  secretRequired,
  usernameLabel,
} from "../credentials";
import { GATEWAY_ADDRESS, validPort } from "../gateways";
import { credentialIcon } from "../kindIcons";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

const ENTRA_AUTHORITY = "https://login.microsoftonline.com/";
/** A vault ID, as Ansible's --vault-id label (empty: the default ID). */
const VAULT_ID = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/;
const GUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;
const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]{0,127}$/;
const HTTP_URL = /^https?:\/\/\S+$/;

/** An entry being edited: stored entries are locked (SecretInput) and have no value until unlocked and typed. */
interface EntryDraft {
  key: number;
  name: string;
  file: boolean;
  value: string;
  stored: boolean;
  unlocked?: boolean;
}

export function CredentialFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const credential = useLoad(
    (s) => (id ? api.get<Credential>(`/credentials/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(credential);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !credential.data) {
    return (
      <PageSection>
        {credential.error ? (
          <Alert variant="danger" isInline title={credential.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return (
    <CredentialForm key={credential.data?.id ?? "new"} source={credential.data} owners={owners} />
  );
}

/** source: the credential edited. */
function CredentialForm({ source, owners }: { source?: Credential; owners: Owners }) {
  const credential = source;
  const navigate = useNavigate();
  const [kind, setKind] = useState<CredentialKind>(source?.kind ?? "ssh");
  const [owner, setOwner] = useOwner(owners, source);
  const [name, setName] = useState(source?.name ?? "");
  const [username, setUsername] = useState(source?.username ?? "");
  const [url, setUrl] = useState(source?.url ?? "");
  const [authUrl, setAuthUrl] = useState(source?.auth_url ?? "");
  // entra: the tenant (ID or domain); the API stores the authority URL with it.
  const [tenant, setTenant] = useState(
    source?.kind === "entra" ? ((source.url ?? "").split("/").pop() ?? "") : "",
  );
  const [certificates, setCertificates] = useState(source?.certificates ?? "");
  const [platform, setPlatform] = useState<Platform>(source?.platform ?? "unix");
  const [connection, setConnection] = useState<ConnectionSettings>(source?.connection ?? {});
  const [controllers, setControllers] = useState(
    (source?.connection?.domain_controllers ?? []).join(", "),
  );
  const [port, setPort] = useState(String(source?.connection?.port ?? ""));
  const [entries, setEntries] = useState<EntryDraft[]>(() =>
    (source?.environment ?? []).map((e, i) => ({
      key: i + 1,
      name: e.name,
      file: e.file,
      value: "",
      stored: true,
    })),
  );
  const [secrets, setSecrets] = useState<Partial<Record<SecretField, string>>>({});
  // Machine credentials: secrets each launch enters; they count as set.
  const [asked, setAsked] = useState<Set<SecretField>>(
    () => new Set((source?.ask_at_launch ?? []) as SecretField[]),
  );
  // Stored secrets unlocked for a new value; one left empty is removed on saving.
  const [unlocked, setUnlocked] = useState<Set<SecretField>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = source ? `/credentials/${source.id}` : "/credentials";
  useBreadcrumb(
    credential
      ? [{ label: credential.name, to: back }, { label: "Edit" }]
      : [{ label: "New credential" }],
  );

  const machine = kind === "ssh";
  const isAsked = (f: SecretField) => machine && asked.has(f);
  const has = (f: SecretField) =>
    isAsked(f) || Boolean(secrets[f] || (source && isSet(source, f) && !unlocked.has(f)));
  const u = username.trim();
  const windows = machine && platform === "windows";
  const settings = machine ? connectionFields(platform, connection) : [];
  const shownSecrets = secretFields(kind, platform, connection);
  const dcs = controllers.split(/[,\s]+/).filter(Boolean);
  const dcsOk =
    !settings.includes("domain_controllers") || dcs.every((d) => GATEWAY_ADDRESS.test(d));
  const portOk = !port.trim() || validPort(port);
  const withCertificates =
    kind === "ca" || kind === "smtp" || (windows && settings.includes("cert_validation"));
  const proxyUrlOk = /^https?:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim());
  const smtpUrlOk = /^(smtps|smtp|smtp\+insecure):\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(
    url.trim(),
  );
  const registryUrlOk = /^https:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim());
  const checkmkUrlOk = /^https?:\/\/[^/\s?#@]+(\/[^/\s?#@]+)*\/[A-Za-z0-9_-]+\/?$/.test(url.trim());
  const names = entries.map((e) => e.name.trim());
  const kindValid: Record<CredentialKind, boolean> = {
    ssh: machineValid(platform, connection, u, has) && portOk && dcsOk,
    scm: true,
    proxy: proxyUrlOk,
    ca: certificates.includes("-----BEGIN CERTIFICATE-----"),
    galaxy: HTTP_URL.test(url.trim()) && (!authUrl.trim() || HTTP_URL.test(authUrl.trim())),
    netbox: HTTP_URL.test(url.trim()) && has("password"),
    foreman: HTTP_URL.test(url.trim()) && Boolean(u) && has("password"),
    aws: Boolean(u) && has("password"),
    checkmk: checkmkUrlOk && Boolean(u) && has("password"),
    environment:
      entries.length > 0 &&
      entries.every(
        (e, i) =>
          ENV_NAME.test(names[i]!) &&
          names.indexOf(names[i]!) === i &&
          ((e.stored && !e.unlocked) || e.value),
      ),
    smtp: smtpUrlOk && Boolean(u) === has("password"),
    entra: /^[A-Za-z0-9.-]{1,100}$/.test(tenant.trim()) && GUID.test(u) && has("password"),
    vault: (!u || VAULT_ID.test(u)) && has("password"),
    registry: registryUrlOk && Boolean(u) && has("password"),
  };
  const valid = Boolean(name.trim() && owner && kindValid[kind]);
  const withUsername = [
    "ssh",
    "scm",
    "proxy",
    "foreman",
    "aws",
    "checkmk",
    "smtp",
    "registry",
  ].includes(kind);

  async function upload(files: FileList | null) {
    const texts = await Promise.all([...(files ?? [])].map((f) => f.text()));
    setCertificates(
      (c) => [c.trim(), ...texts.map((x) => x.trim())].filter(Boolean).join("\n") + "\n",
    );
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = { name: name.trim(), ...ownerFields(owner) };
    if (withUsername || kind === "entra" || kind === "vault") body.username = u;
    if (kind === "entra") body.url = ENTRA_AUTHORITY + tenant.trim();
    if (["proxy", "galaxy", "netbox", "foreman", "checkmk", "smtp", "registry"].includes(kind))
      body.url = url.trim();
    if (kind === "smtp") body.certificates = certificates.trim() ? certificates : null;
    if (kind === "ca") body.certificates = certificates;
    if (kind === "galaxy") body.auth_url = authUrl.trim() || null;
    if (kind === "environment") {
      body.environment = entries.map((x) => ({
        name: x.name.trim(),
        file: x.file,
        ...(x.value ? { value: x.value } : {}),
      }));
    }
    if (machine) {
      const all = {
        ...connection,
        port: port.trim() ? Number(port) : null,
        domain_controllers: dcs.length ? dcs : null,
      };
      body.platform = platform;
      body.connection = Object.fromEntries(settings.map((f) => [f, all[f] ?? null]));
      body.certificates = withCertificates && certificates.trim() ? certificates : null;
    }
    for (const f of shownSecrets) {
      if (isAsked(f)) continue; // the API drops a stored one
      if (secrets[f]) body[f] = secrets[f];
      else if (unlocked.has(f)) body[f] = null;
    }
    if (machine) body.ask_at_launch = ASKABLE.filter((f) => isAsked(f) && shownSecrets.includes(f));
    // Stored, but not of the platform or connection chosen now.
    if (source)
      for (const f of Object.keys(SECRETS) as SecretField[])
        if (isSet(source, f) && !shownSecrets.includes(f)) body[f] = null;
    setBusy(true);
    setError(null);
    try {
      let saved: Credential;
      if (credential) {
        delete body.organization_id;
        saved = await api.patch<Credential>(`/credentials/${credential.id}`, body);
      } else {
        saved = await api.post<Credential>("/credentials", {
          ...body,
          kind,
        });
      }
      navigate(`/credentials/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const text = (
    id: string,
    label: string,
    value: string,
    set: (v: string) => void,
    opts: {
      required?: boolean;
      help?: React.ReactNode;
      invalid?: boolean;
      mono?: boolean;
    } = {},
  ) => (
    <FormGroup
      label={label}
      isRequired={opts.required}
      fieldId={id}
      labelHelp={opts.help ? <FieldHelp label={label}>{opts.help}</FieldHelp> : undefined}
    >
      <TextInput
        id={id}
        value={value}
        onChange={(_e, v) => set(v)}
        isRequired={opts.required}
        className={opts.mono === false ? undefined : "glodrik-mono"}
        validated={opts.invalid ? "error" : "default"}
      />
    </FormGroup>
  );

  const menu = (f: ConnectionMenu, label: string, help: React.ReactNode) =>
    settings.includes(f) && (
      <FormGroup
        label={label}
        fieldId={`c-${f}`}
        labelHelp={<FieldHelp label={label}>{help}</FieldHelp>}
      >
        <MenuSelect
          id={`c-${f}`}
          value={connection[f] ?? ""}
          onChange={(v) => setConnection((c) => ({ ...c, [f]: v || null }))}
          options={[...CONNECTION_OPTIONS[f]]}
        />
      </FormGroup>
    );

  const certificatesField = withCertificates && (
    <FormGroup
      label={kind === "ca" ? "Certificates" : "Server certificate authorities"}
      isRequired={kind === "ca"}
      fieldId="c-certificates"
      className="glodrik-form-wide"
      labelHelp={
        <FieldHelp label="Certificates">
          PEM, pasted or added from files.
          {kind === "smtp" && " Only for a server with a private CA."}
          {windows && " Only for hosts with certificates from a private CA."}
        </FieldHelp>
      }
    >
      <TextArea
        id="c-certificates"
        value={certificates}
        onChange={(_e, v) => setCertificates(v)}
        rows={kind === "ca" ? 8 : 3}
        className="glodrik-mono"
        autoComplete="off"
        resizeOrientation="vertical"
      />
      <FormHelperText>
        <HelperText>
          <HelperTextItem>
            {countCertificates(certificates)} certificate
            {countCertificates(certificates) === 1 ? "" : "s"} ·{" "}
            <label className="glodrik-link-label">
              Add files
              <input
                type="file"
                accept=".pem,.crt,.cer,.ca-bundle,text/plain"
                multiple
                hidden
                aria-label="Add certificate files"
                onChange={(e) => void upload(e.target.files)}
              />
            </label>
          </HelperTextItem>
        </HelperText>
      </FormHelperText>
    </FormGroup>
  );
  const ignoreCertificate =
    settings.includes("cert_validation") && connection.cert_validation === false;
  const cas = countCertificates(certificates);
  const connectionOptions = (
    [
      settings.includes("protocol") && {
        name: "Protocol",
        value: connection.protocol && connectionLabel(connection, "protocol"),
      },
      { name: "Port", value: port.trim() },
      settings.includes("shell_type") && {
        name: "Shell",
        value: connection.shell_type && connectionLabel(connection, "shell_type"),
      },
      settings.includes("message_encryption") && {
        name: "Message encryption",
        value: connection.message_encryption && connectionLabel(connection, "message_encryption"),
      },
      settings.includes("cert_validation") && { name: "Certificate authorities", value: cas },
      settings.includes("cert_validation") && {
        name: "Certificate validation",
        value: ignoreCertificate && "ignored",
      },
      settings.includes("domain_controllers") && {
        name: "Domain controllers",
        value: dcs.join(", "),
      },
    ] as (MoreOption | false)[]
  ).filter((o): o is MoreOption => o !== false);

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="credential" icon={{ Icon: credentialIcon(kind), tone: "infra" }}>
            {credential ? "Edit credential" : "New credential"}
          </KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form
          id="credential-form"
          onSubmit={save}
          className="glodrik-form-main glodrik-form-narrow"
        >
          {error && <Alert variant="danger" isInline title={error} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="c-name">
                <TextInput
                  id="c-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!credential}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="c-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) it belongs to; its objects may use it.
                  </FieldHelp>
                }
              >
                <OwnerSelect id="c-owner" owners={owners} value={owner} onChange={setOwner} />
              </FormGroup>
              <FormGroup
                label="Type"
                isRequired
                fieldId="c-kind"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Type">
                    {KIND_HELP[kind]}
                    {source && " The type can't be changed."}
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="c-kind"
                  value={kind}
                  onChange={(v) => setKind(v as CredentialKind)}
                  isDisabled={Boolean(source)}
                  options={KIND_OPTIONS.map((o) => ({
                    ...o,
                    icon: <CredentialIcon kind={o.value} />,
                  }))}
                />
              </FormGroup>
            </div>
          </Section>
          <Section title={KIND_CARD[kind]} icon={createElement(credentialIcon(kind))}>
            <div className="glodrik-form-grid">
              {kind === "proxy" &&
                text("c-url", "Proxy URL", url, setUrl, {
                  required: true,
                  invalid: !!url && !proxyUrlOk,
                  help: "http:// or https://, a host and a port; the login goes below.",
                })}
              {kind === "galaxy" && (
                <>
                  {text("c-url", "Server URL", url, setUrl, { required: true })}
                  {text("c-auth-url", "Auth URL", authUrl, setAuthUrl, {
                    help: "Only for Automation Hub's single sign-on: its token URL.",
                  })}
                </>
              )}
              {kind === "netbox" &&
                text("c-url", "URL", url, setUrl, {
                  required: true,
                  help: "The NetBox server's address, given to the job as NETBOX_API.",
                })}
              {kind === "foreman" && text("c-url", "URL", url, setUrl, { required: true })}
              {kind === "checkmk" &&
                text("c-url", "URL", url, setUrl, {
                  required: true,
                  invalid: !!url && !checkmkUrlOk,
                  help: "The server's address with the site's name: https://, the host, / and the site.",
                })}
              {kind === "registry" &&
                text("c-url", "Registry", url, setUrl, {
                  required: true,
                  invalid: !!url && !registryUrlOk,
                  help: "https:// and the registry's host, as images name it (quay.io, registry.example.com:5000).",
                })}
              {kind === "smtp" &&
                text("c-url", "Server", url, setUrl, {
                  required: true,
                  invalid: !!url && !smtpUrlOk,
                  help: "smtps:// for TLS (port 465), smtp:// for STARTTLS, which the server must offer (port 587), or smtp+insecure:// for a relay next door without TLS (port 25).",
                })}
              {kind === "entra" && (
                <>
                  {text("c-tenant", "Tenant ID", tenant, setTenant, {
                    required: true,
                    help: "The directory (tenant) ID from the app registration's overview, or the tenant's domain (contoso.onmicrosoft.com).",
                  })}
                  {text("c-client", "Client ID", username, setUsername, {
                    required: true,
                    invalid: !!u && !GUID.test(u),
                    help: "The application (client) ID from the app registration's overview.",
                  })}
                </>
              )}
              {kind === "vault" &&
                text("c-vault-id", "Vault ID", username, setUsername, {
                  invalid: !!u && !VAULT_ID.test(u),
                  help: "The label the content was encrypted with (ansible-vault --vault-id prod@…); empty for content without one. A template's vault credentials each have their own.",
                })}
              {withUsername &&
                text("c-username", usernameLabel(kind), username, setUsername, {
                  required:
                    ["registry", "foreman", "aws", "checkmk"].includes(kind) ||
                    (machine && !(windows && has("client_certificate"))),
                  mono: false,
                  help:
                    kind === "scm"
                      ? "For HTTPS. SSH URLs usually name the user (git@…)."
                      : windows
                        ? "A local user, or a domain's as DOMAIN\\user or user@DOMAIN. Not needed for a client certificate."
                        : kind === "proxy" || kind === "smtp"
                          ? `Only if the ${kind === "smtp" ? "server" : "proxy"} needs a login, with the password.`
                          : undefined,
                })}
              {machine && (
                <FormGroup label="Platform" isRequired fieldId="c-platform">
                  <MenuSelect
                    id="c-platform"
                    value={platform}
                    onChange={(v) => setPlatform(v as Platform)}
                    options={PLATFORM_OPTIONS}
                  />
                </FormGroup>
              )}
              {menu(
                "type",
                "Connection",
                <>
                  psrp and winrm are Ansible's two connections over WinRM; psrp is the faster one. A
                  host's or group's variables (ansible_connection) win, as for the other connection
                  settings.
                </>,
              )}
              {menu(
                "auth",
                "Login method",
                "Negotiate uses Kerberos if it can, else NTLM. Kerberos needs the username as user@domain and hosts with their DNS name. Basic and client certificates are for local users; CredSSP also lets tasks reach other servers as this user.",
              )}
              {shownSecrets.map((f) => (
                <SecretGroup
                  key={f}
                  field={f}
                  help={
                    f === "client_certificate"
                      ? "PEM: the certificate and its private key, without a passphrase."
                      : undefined
                  }
                  label={secretLabel(kind, f)}
                  required={
                    !isAsked(f) &&
                    (secretRequired(kind, f) ||
                      (windows &&
                        connection.type !== "ssh" &&
                        !!connection.auth &&
                        f !== "become_password"))
                  }
                  asked={machine && ASKABLE.includes(f) ? asked.has(f) : undefined}
                  onAsk={(on) =>
                    setAsked((c) => {
                      const n = new Set(c);
                      if (on) n.add(f);
                      else n.delete(f);
                      return n;
                    })
                  }
                  value={secrets[f] ?? ""}
                  onChange={(v) => setSecrets((x) => ({ ...x, [f]: v }))}
                  stored={Boolean(source && isSet(source, f))}
                  unlocked={unlocked.has(f)}
                  onUnlock={(on) =>
                    setUnlocked((c) => {
                      const n = new Set(c);
                      if (on) n.add(f);
                      else n.delete(f);
                      return n;
                    })
                  }
                />
              ))}
              {!windows && certificatesField}
              {machine && (
                <div className="glodrik-form-wide glodrik-form-mores">
                  <MoreOptions title="Connection settings" options={connectionOptions}>
                    <div className="glodrik-form-grid">
                      {menu("protocol", "Protocol", "What the hosts' WinRM listener speaks.")}
                      <FormGroup
                        label="Port"
                        fieldId="c-port"
                        labelHelp={
                          <FieldHelp label="Port">
                            For hosts and groups that don't set one. Empty:{" "}
                            {defaultPort(platform, connection)}.
                          </FieldHelp>
                        }
                      >
                        <TextInput
                          id="c-port"
                          type="number"
                          min={1}
                          max={65535}
                          value={port}
                          onChange={(_e, v) => setPort(v)}
                          validated={portOk ? "default" : "error"}
                        />
                      </FormGroup>
                      {menu(
                        "shell_type",
                        "Shell",
                        "The hosts' OpenSSH default shell: cmd, unless their DefaultShell was changed to PowerShell.",
                      )}
                      {menu(
                        "message_encryption",
                        "Message encryption",
                        "Basic can't encrypt over HTTP: it needs Never, and the password is sent readable.",
                      )}
                      {settings.includes("domain_controllers") && (
                        <FormGroup
                          label="Domain controllers"
                          fieldId="c-domain-controllers"
                          className="glodrik-form-wide"
                          labelHelp={
                            <FieldHelp label="Domain controllers">
                              For Kerberos: names or IP addresses, separated by commas. Empty: DNS
                              finds them. Needed for hosts behind a gateway, which then also leads
                              to the domain controllers (port 88).
                            </FieldHelp>
                          }
                        >
                          <TextInput
                            id="c-domain-controllers"
                            value={controllers}
                            onChange={(_e, v) => setControllers(v)}
                            className="glodrik-mono"
                            validated={dcsOk ? "default" : "error"}
                          />
                        </FormGroup>
                      )}
                      {windows && certificatesField}
                      {settings.includes("cert_validation") && (
                        <HelpCheckbox
                          id="c-skip-tls"
                          label="Ignore certificate validation"
                          isChecked={ignoreCertificate}
                          onChange={(_e, on) =>
                            setConnection((c) => ({ ...c, cert_validation: on ? false : null }))
                          }
                          help="Jobs don't check the hosts' certificates, so they can't tell a host from an impostor. Prefer adding their CA."
                        />
                      )}
                    </div>
                  </MoreOptions>
                </div>
              )}
              {kind === "environment" && (
                <FormGroup
                  label="Entries"
                  isRequired
                  fieldId="c-entries"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Entries">
                      A variable goes into the job's or sync's environment; a file is written for
                      it, and the variable holds its path. Values are stored encrypted.
                    </FieldHelp>
                  }
                >
                  <EnvironmentEntries entries={entries} onChange={setEntries} />
                </FormGroup>
              )}
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {credential ? "Save changes" : "Create credential"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}

/** A secret: write-only. A stored one is locked (SecretInput) until unlocked for a new value; an optional one
 * unlocked and left empty is removed on saving. */
function SecretGroup({
  field,
  label,
  required,
  help,
  value,
  onChange,
  stored,
  unlocked,
  onUnlock,
  asked,
  onAsk,
}: {
  field: SecretField;
  label: string;
  required: boolean;
  help?: string;
  value: string;
  onChange: (v: string) => void;
  stored: boolean;
  unlocked: boolean;
  onUnlock: (on: boolean) => void;
  /** Whether each launch enters it instead; undefined: it can't be asked. */
  asked?: boolean;
  onAsk: (on: boolean) => void;
}) {
  const id = `c-${field}`;
  const multiline = field === "ssh_private_key" || field === "client_certificate";
  const askBox = asked !== undefined && (
    <HelpCheckbox
      id={`${id}-ask`}
      label="Prompt on launch"
      isChecked={asked}
      onChange={(_e, on) => onAsk(on)}
      help="Each launch by hand enters it, and the job keeps it only until it ends; a stored value is removed. Schedules, webhooks, host requests and test runs can't enter it, so they can't launch jobs that use this credential."
    />
  );
  if (asked)
    return (
      <FormGroup label={label} fieldId={id}>
        <TextInput id={id} value="" placeholder="Prompt on launch" isDisabled />
        {askBox}
      </FormGroup>
    );
  return (
    <FormGroup
      label={label}
      isRequired={required}
      fieldId={id}
      labelHelp={help ? <FieldHelp label={label}>{help}</FieldHelp> : undefined}
      className={multiline ? "glodrik-form-wide" : undefined}
    >
      <SecretInput
        id={id}
        label={label}
        value={value}
        onChange={onChange}
        stored={stored}
        unlocked={unlocked}
        onUnlock={onUnlock}
        multiline={multiline ? 4 : undefined}
      />
      {askBox}
      {stored && unlocked && !value && !required && (
        <FormHelperText>
          <HelperText>
            <HelperTextItem>Removed when saved.</HelperTextItem>
          </HelperText>
        </FormHelperText>
      )}
    </FormGroup>
  );
}

/** An environment credential's entries. Values are write-only: a stored entry keeps its value unless a new one
 * is typed; renaming it needs a new value. */
function EnvironmentEntries({
  entries,
  onChange,
}: {
  entries: EntryDraft[];
  onChange: (e: EntryDraft[]) => void;
}) {
  const set = (key: number, patch: Partial<EntryDraft>) =>
    onChange(entries.map((e) => (e.key === key ? { ...e, ...patch } : e)));
  const add = () =>
    onChange([
      ...entries,
      {
        key: Math.max(0, ...entries.map((e) => e.key)) + 1,
        name: "",
        file: false,
        value: "",
        stored: false,
      },
    ]);
  return (
    <>
      {entries.length > 0 && (
        <Table aria-label="Entries" variant="compact">
          <Thead>
            <Tr>
              <Th>Variable</Th>
              <Th>Type</Th>
              <Th>Value</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {entries.map((e) => (
              <Tr key={e.key}>
                <Td dataLabel="Variable">
                  <TextInput
                    aria-label="Variable"
                    value={e.name}
                    className="glodrik-mono"
                    maxLength={128}
                    validated={!e.name || ENV_NAME.test(e.name) ? "default" : "error"}
                    onChange={(_ev, v) => set(e.key, { name: v, stored: false })}
                  />
                </Td>
                <Td dataLabel="Type">
                  <MenuSelect
                    id={`c-entry-${e.key}-type`}
                    ariaLabel="Type"
                    value={e.file ? "file" : "variable"}
                    onChange={(v) => set(e.key, { file: v === "file" })}
                    options={[
                      { value: "variable", label: "Variable" },
                      { value: "file", label: "File" },
                    ]}
                  />
                </Td>
                <Td dataLabel="Value">
                  <SecretInput
                    label={e.file ? "File content" : "Value"}
                    value={e.value}
                    onChange={(v) => set(e.key, { value: v })}
                    stored={e.stored}
                    unlocked={Boolean(e.unlocked)}
                    onUnlock={(on) => set(e.key, { unlocked: on })}
                    multiline={e.file ? 2 : undefined}
                  />
                </Td>
                <Td isActionCell>
                  <Button
                    variant="plain"
                    icon={<TrashIcon />}
                    aria-label={`Remove ${e.name || "entry"}`}
                    onClick={() => onChange(entries.filter((x) => x.key !== e.key))}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
      <Button variant="link" isInline icon={<PlusIcon />} onClick={add}>
        Add entry
      </Button>
    </>
  );
}
