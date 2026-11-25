import { useMemo, useState } from "react";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption,
  HelperText, HelperTextItem, Label, LabelGroup, Modal, ModalBody, ModalFooter, ModalHeader, PageSection, SearchInput,
  TextArea, TextInput, Title, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { api, can, countCertificates, CREDENTIAL_KINDS, type Credential, type CredentialKind } from "../api";
import { TableFooter, usePaging } from "../components/TableFooter";
import { AccessModal } from "../components/Access";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { ConfirmModal } from "../components/ConfirmModal";
import { useLoad } from "../components/useLoad";
import { useUrlSearch } from "../components/useUrlSearch";
import { useOrg } from "../org";
import { useOwners, type Owners } from "../owners";

const SECRETS = {
  ssh_private_key: "SSH private key",
  password: "Password",
  become_password: "Become password",
  ssh_key_passphrase: "Key passphrase",
} as const;
type SecretField = keyof typeof SECRETS;

const FIELDS: Record<CredentialKind, SecretField[]> = {
  ssh: ["ssh_private_key", "password", "become_password"],
  scm: ["ssh_private_key", "ssh_key_passphrase", "password"],
  proxy: ["password"],
  ca: [],
  galaxy: ["password"],
  netbox: ["password"],
  environment: [],
  smtp: ["password"],
  entra: ["password"],
  vault: ["password"],
  registry: ["password"],
};

const HELP: Record<CredentialKind, string> = {
  ssh: "Logs in to hosts; set on hosts and groups.",
  scm: "Fetches git projects: a token or password for HTTPS, or an SSH key.",
  proxy: "An HTTP(S) proxy, with a login if it needs one. Projects choose it.",
  ca: "Certificate authorities for servers with a private CA, added to the EE's. Not secret: everyone who can see the credential sees them.",
  galaxy: "A Galaxy or Automation Hub server for projects' requirements files. Organizations list theirs, in order.",
  netbox: "A NetBox server for inventory sources, given to the sync as NETBOX_API and NETBOX_TOKEN.",
  environment: "Variables and files for an inventory source's plugin, such as cloud keys or a kubeconfig.",
  smtp: "A mail server notifications are sent through, with a login if it needs one.",
  entra: "An app registered in Microsoft Entra ID: Teams notifiers send its token to Workflows that only accept your tenant.",
  vault: "An Ansible Vault password for templates and test runs. What it decrypts in the project is masked in the jobs' output.",
  registry: "A container registry's login: workers pull execution environments' images with it.",
};

/** Kinds whose password is a token. */
const TOKEN_KINDS: CredentialKind[] = ["galaxy", "netbox"];
const secretLabel = (kind: CredentialKind, f: SecretField) =>
  kind === "entra" && f === "password" ? "Client secret" : kind === "vault" && f === "password" ? "Vault password" : kind === "registry" && f === "password" ? "Password or token" : TOKEN_KINDS.includes(kind) && f === "password" ? "Token" : SECRETS[f];
const ENTRA_AUTHORITY = "https://login.microsoftonline.com/";
/** A vault ID, as Ansible's --vault-id label (empty: the default ID). */
const VAULT_ID = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/;
const GUID = /^[0-9a-fA-F]{8}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{4}-[0-9a-fA-F]{12}$/;

const ENV_NAME = /^[A-Za-z_][A-Za-z0-9_]{0,127}$/;

/** An entry being edited: stored entries have no value until a new one is typed. */
interface EntryDraft { key: number; name: string; file: boolean; value: string; stored: boolean }

/** An environment credential's entries. Values are write-only: a stored entry keeps its value unless a new one
 * is typed; renaming it needs a new value. */
function EnvironmentEntries({ entries, onChange }: { entries: EntryDraft[]; onChange: (e: EntryDraft[]) => void }) {
  const set = (key: number, patch: Partial<EntryDraft>) =>
    onChange(entries.map((e) => (e.key === key ? { ...e, ...patch } : e)));
  const add = () => onChange([...entries, { key: Math.max(0, ...entries.map((e) => e.key)) + 1, name: "", file: false,
    value: "", stored: false }]);
  return (
    <>
      {entries.length > 0 && (
        <Table aria-label="Entries" variant="compact">
          <Thead><Tr><Th>Variable</Th><Th>Type</Th><Th>Value</Th><Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {entries.map((e) => (
              <Tr key={e.key}>
                <Td dataLabel="Variable">
                  <TextInput aria-label="Variable" value={e.name} className="glodrik-mono" maxLength={128}
                    validated={!e.name || ENV_NAME.test(e.name) ? "default" : "error"}
                    onChange={(_ev, v) => set(e.key, { name: v, stored: false })} />
                </Td>
                <Td dataLabel="Type">
                  <FormSelect aria-label="Type" value={e.file ? "file" : "variable"}
                    onChange={(_ev, v) => set(e.key, { file: v === "file" })}>
                    <FormSelectOption value="variable" label="Variable" />
                    <FormSelectOption value="file" label="File" />
                  </FormSelect>
                </Td>
                <Td dataLabel="Value">
                  {e.file ? (
                    <TextArea aria-label="File content" value={e.value} rows={2} className="glodrik-mono"
                      autoComplete="off" placeholder={e.stored ? "••••••••" : "file content"}
                      onChange={(_ev, v) => set(e.key, { value: v })} />
                  ) : (
                    <TextInput aria-label="Value" type="password" value={e.value} autoComplete="new-password"
                      placeholder={e.stored ? "••••••••" : undefined} onChange={(_ev, v) => set(e.key, { value: v })} />
                  )}
                </Td>
                <Td isActionCell>
                  <Button variant="link" isInline isDanger onClick={() => onChange(entries.filter((x) => x.key !== e.key))}>
                    Remove
                  </Button>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
      <Button variant="link" isInline icon={<PlusIcon />} onClick={add}>Add entry</Button>
    </>
  );
}


function isSet(c: Credential, f: SecretField): boolean {
  return { ssh_private_key: c.has_ssh_private_key, password: c.has_password, become_password: c.has_become_password,
    ssh_key_passphrase: c.has_ssh_key_passphrase }[f];
}

/** Create or edit a credential. Secrets are write-only: empty fields keep what's stored. */
function CredentialModal({ credential, owners, onClose, onDone }: {
  credential?: Credential; owners: Owners; onClose: () => void; onDone: () => void;
}) {
  const [kind, setKind] = useState<CredentialKind>(credential?.kind ?? "ssh");
  const [owner, setOwner] = useState(credential ? ownerValue(credential) : "");
  const [name, setName] = useState(credential?.name ?? "");
  const [username, setUsername] = useState(credential?.username ?? "");
  const [url, setUrl] = useState(credential?.url ?? "");
  const [authUrl, setAuthUrl] = useState(credential?.auth_url ?? "");
  // entra: the tenant (ID or domain); the API stores the authority URL with it.
  const [tenant, setTenant] = useState(credential?.kind === "entra" ? (credential.url ?? "").split("/").pop() ?? "" : "");
  const [certificates, setCertificates] = useState(credential?.certificates ?? "");
  const [entries, setEntries] = useState<EntryDraft[]>(() => (credential?.environment ?? []).map((e, i) => (
    { key: i + 1, name: e.name, file: e.file, value: "", stored: true })));
  const [secrets, setSecrets] = useState<Partial<Record<SecretField, string>>>({});
  const [clear, setClear] = useState<Set<SecretField>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const urlValid = /^https?:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim());
  const galaxyValid = /^https?:\/\/\S+$/.test(url.trim()) && (!authUrl.trim() || /^https?:\/\/\S+$/.test(authUrl.trim()));
  const names = entries.map((e) => e.name.trim());
  const entriesValid = entries.length > 0 && entries.every((e, i) => ENV_NAME.test(names[i])
    && names.indexOf(names[i]) === i && (e.stored || e.value));
  const netboxValid = /^https?:\/\/\S+$/.test(url.trim()) && Boolean(secrets.password || credential?.has_password);
  const smtpValid = /^(smtps|smtp|smtp\+insecure):\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim())
    && Boolean(username.trim()) === Boolean(secrets.password || (credential?.has_password && !clear.has("password")));
  const registryValid = /^https:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim()) && Boolean(username.trim())
    && Boolean(secrets.password || (credential?.has_password && !clear.has("password")));
  const vaultValid = (!username.trim() || VAULT_ID.test(username.trim()))
    && Boolean(secrets.password || (credential?.has_password && !clear.has("password")));
  const entraValid = /^[A-Za-z0-9.-]{1,100}$/.test(tenant.trim()) && GUID.test(username.trim())
    && Boolean(secrets.password || (credential?.has_password && !clear.has("password")));
  const valid = name.trim() && owner && (kind === "entra" ? entraValid : kind === "smtp" ? smtpValid : kind === "ssh" ? username.trim() : kind === "proxy" ? urlValid
    : kind === "galaxy" ? galaxyValid : kind === "netbox" ? netboxValid : kind === "environment" ? entriesValid
    : kind === "vault" ? vaultValid : kind === "registry" ? registryValid
    : kind === "ca" ? certificates.includes("-----BEGIN CERTIFICATE-----") : true);
  const usernameRequired = kind === "ssh" || kind === "registry";

  async function upload(files: FileList | null) {
    const texts = await Promise.all([...(files ?? [])].map((f) => f.text()));
    setCertificates((c) => [c.trim(), ...texts.map((x) => x.trim())].filter(Boolean).join("\n") + "\n");
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: Record<string, unknown> = { name: name.trim(), ...ownerFields(owner) };
    if (kind === "ssh" || kind === "scm" || kind === "proxy" || kind === "smtp" || kind === "entra" || kind === "vault"
      || kind === "registry") {
      body.username = username.trim();
    }
    if (kind === "entra") body.url = ENTRA_AUTHORITY + tenant.trim();
    if (kind === "proxy" || kind === "galaxy" || kind === "netbox" || kind === "smtp" || kind === "registry") body.url = url.trim();
    if (kind === "smtp") body.certificates = certificates.trim() ? certificates : null;
    if (kind === "environment") {
      body.environment = entries.map((e) => ({ name: e.name.trim(), file: e.file,
        ...(e.value ? { value: e.value } : {}) }));
    }
    if (kind === "galaxy") body.auth_url = authUrl.trim() || null;
    if (kind === "ca") body.certificates = certificates;
    for (const f of FIELDS[kind]) {
      if (secrets[f]) body[f] = secrets[f];
      else if (clear.has(f)) body[f] = null;
    }
    setBusy(true);
    setError(null);
    try {
      if (credential) {
        if (body.organization_id) delete body.organization_id;
        await api.patch(`/credentials/${credential.id}`, body);
      } else {
        await api.post("/credentials", { ...body, kind });
      }
      onDone();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="cred-title">
      <ModalHeader title={credential ? `Edit ${credential.name}` : "New credential"} labelId="cred-title" />
      <ModalBody>
        <Form id="cred-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Type" isRequired fieldId="c-kind">
            <FormSelect id="c-kind" value={kind} onChange={(_e, v) => setKind(v as CredentialKind)}
              isDisabled={Boolean(credential)}>
              {Object.entries(CREDENTIAL_KINDS).map(([k, label]) => <FormSelectOption key={k} value={k} label={label} />)}
            </FormSelect>
            <FormHelperText><HelperText><HelperTextItem>
              {HELP[kind]}
            </HelperTextItem></HelperText></FormHelperText>
          </FormGroup>
          <FormGroup label="Name" isRequired fieldId="c-name">
            <TextInput id="c-name" value={name} onChange={(_e, v) => setName(v)} isRequired maxLength={63} autoFocus />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="c-owner">
            <OwnerSelect id="c-owner" owners={owners} value={owner} onChange={setOwner} />
          </FormGroup>
          {kind === "proxy" && (
            <FormGroup label="Proxy URL" isRequired fieldId="c-url">
              <TextInput id="c-url" value={url} onChange={(_e, v) => setUrl(v)} isRequired className="glodrik-mono"
                placeholder="http://proxy.example.com:3128" validated={!url || urlValid ? "default" : "error"} />
              <FormHelperText><HelperText><HelperTextItem>http:// or https://, a host and a port; the login goes below.</HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          {kind === "galaxy" && (
            <>
              <FormGroup label="Server URL" isRequired fieldId="c-galaxy-url">
                <TextInput id="c-galaxy-url" value={url} onChange={(_e, v) => setUrl(v)} isRequired className="glodrik-mono"
                  placeholder="https://console.redhat.com/api/automation-hub/content/published/" />
              </FormGroup>
              <FormGroup label="Auth URL" fieldId="c-auth-url">
                <TextInput id="c-auth-url" value={authUrl} onChange={(_e, v) => setAuthUrl(v)} className="glodrik-mono"
                  placeholder="only for Automation Hub's SSO" />
              </FormGroup>
            </>
          )}
          {kind === "ca" && (
            <FormGroup label="Certificates" isRequired fieldId="c-certificates">
              <TextArea id="c-certificates" value={certificates} onChange={(_e, v) => setCertificates(v)} rows={8}
                className="glodrik-mono" placeholder="-----BEGIN CERTIFICATE-----" autoComplete="off" />
              <FormHelperText><HelperText><HelperTextItem>
                PEM; paste them or{" "}
                <label className="glodrik-link-label">
                  add files
                  <input type="file" accept=".pem,.crt,.cer,.ca-bundle,text/plain" multiple hidden
                    aria-label="Add certificate files" onChange={(e) => void upload(e.target.files)} />
                </label>
                . {countCertificates(certificates)} certificate(s).
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          {kind === "entra" && (
            <>
              <FormGroup label="Tenant ID" isRequired fieldId="c-tenant">
                <TextInput id="c-tenant" value={tenant} onChange={(_e, v) => setTenant(v)} isRequired className="glodrik-mono"
                  placeholder="00000000-0000-0000-0000-000000000000" />
                <FormHelperText><HelperText><HelperTextItem>
                  The directory (tenant) ID from the app registration's overview, or the tenant's domain (contoso.onmicrosoft.com).
                </HelperTextItem></HelperText></FormHelperText>
              </FormGroup>
              <FormGroup label="Client ID" isRequired fieldId="c-client">
                <TextInput id="c-client" value={username} onChange={(_e, v) => setUsername(v)} isRequired className="glodrik-mono"
                  placeholder="00000000-0000-0000-0000-000000000000" validated={username.trim() && !GUID.test(username.trim()) ? "error" : "default"} />
                <FormHelperText><HelperText><HelperTextItem>The application (client) ID from the app registration's overview.</HelperTextItem></HelperText></FormHelperText>
              </FormGroup>
            </>
          )}
          {kind === "smtp" && (
            <>
              <FormGroup label="Server" isRequired fieldId="c-smtp-url">
                <TextInput id="c-smtp-url" value={url} onChange={(_e, v) => setUrl(v)} isRequired className="glodrik-mono"
                  placeholder="smtp://mail.example.com:587" />
                <FormHelperText><HelperText><HelperTextItem>
                  smtps:// for TLS (port 465), smtp:// for STARTTLS, which the server must offer (port 587), or
                  smtp+insecure:// for a relay next door without TLS (port 25).
                </HelperTextItem></HelperText></FormHelperText>
              </FormGroup>
              <FormGroup label="Server certificate authorities" fieldId="c-smtp-ca">
                <TextArea id="c-smtp-ca" value={certificates} onChange={(_e, v) => setCertificates(v)} rows={3}
                  className="glodrik-mono" placeholder="-----BEGIN CERTIFICATE----- (only for a private CA)" autoComplete="off" />
              </FormGroup>
            </>
          )}
          {kind === "netbox" && (
            <FormGroup label="URL" isRequired fieldId="c-netbox-url">
              <TextInput id="c-netbox-url" value={url} onChange={(_e, v) => setUrl(v)} isRequired className="glodrik-mono"
                placeholder="https://netbox.example.com" />
            </FormGroup>
          )}
          {kind === "registry" && (
            <FormGroup label="Registry" isRequired fieldId="c-registry-url">
              <TextInput id="c-registry-url" value={url} onChange={(_e, v) => setUrl(v)} isRequired className="glodrik-mono"
                placeholder="https://quay.io" />
              <FormHelperText><HelperText><HelperTextItem>
                https:// and the registry's host, as images name it (quay.io, registry.example.com:5000).
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          {kind === "vault" && (
            <FormGroup label="Vault ID" fieldId="c-vault-id">
              <TextInput id="c-vault-id" value={username} onChange={(_e, v) => setUsername(v)} maxLength={63}
                className="glodrik-mono" placeholder="default"
                validated={username.trim() && !VAULT_ID.test(username.trim()) ? "error" : "default"} />
              <FormHelperText><HelperText><HelperTextItem>
                The label the content was encrypted with (ansible-vault --vault-id prod@…); empty for content
                without one. A template's vault credentials each have their own.
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          {kind === "environment" && (
            <FormGroup label="Entries" isRequired fieldId="c-entries">
              <EnvironmentEntries entries={entries} onChange={setEntries} />
              <FormHelperText><HelperText><HelperTextItem>
                A variable goes into the sync's environment; a file is written for the sync, and the variable holds
                its path. Values are stored encrypted: leave a stored one empty to keep it.
              </HelperTextItem></HelperText></FormHelperText>
            </FormGroup>
          )}
          {(kind === "ssh" || kind === "scm" || kind === "proxy" || kind === "smtp" || kind === "registry") && (
          <FormGroup label="Username" isRequired={usernameRequired} fieldId="c-username">
            <TextInput id="c-username" value={username} onChange={(_e, v) => setUsername(v)} maxLength={63}
              isRequired={usernameRequired} />
            {kind === "scm" && (
              <FormHelperText><HelperText><HelperTextItem>For HTTPS. SSH URLs usually name the user (git@…).</HelperTextItem></HelperText></FormHelperText>
            )}
            {(kind === "proxy" || kind === "smtp") && (
              <FormHelperText><HelperText><HelperTextItem>Only if the {kind === "smtp" ? "server" : "proxy"} needs a login, with the password.</HelperTextItem></HelperText></FormHelperText>
            )}
          </FormGroup>
          )}
          {FIELDS[kind].map((f) => {
            const stored = credential && isSet(credential, f) && !clear.has(f);
            const help = stored ? "Stored. Leave empty to keep it." : undefined;
            return (
              <FormGroup key={f} label={secretLabel(kind, f)} isRequired={kind === "netbox" || kind === "entra" || kind === "vault" || kind === "registry"} fieldId={`c-${f}`}>
                {f === "ssh_private_key" ? (
                  <TextArea id={`c-${f}`} value={secrets[f] ?? ""} rows={4} className="glodrik-mono" autoComplete="off"
                    placeholder={stored ? "••••••••" : "-----BEGIN OPENSSH PRIVATE KEY-----"}
                    onChange={(_e, v) => setSecrets((s) => ({ ...s, [f]: v }))} />
                ) : (
                  <TextInput id={`c-${f}`} type="password" value={secrets[f] ?? ""} autoComplete="new-password"
                    placeholder={stored ? "••••••••" : undefined}
                    onChange={(_e, v) => setSecrets((s) => ({ ...s, [f]: v }))} />
                )}
                {(help || (credential && isSet(credential, f))) && (
                  <FormHelperText><HelperText><HelperTextItem>
                    {help ?? "Will be removed."}{" "}
                    <Button variant="link" isInline onClick={() => setClear((c) => {
                      const n = new Set(c);
                      if (n.has(f)) n.delete(f); else n.add(f);
                      return n;
                    })}>{clear.has(f) ? "Keep" : "Remove"}</Button>
                  </HelperTextItem></HelperText></FormHelperText>
                )}
              </FormGroup>
            );
          })}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="cred-form" isLoading={busy} isDisabled={busy || !valid}>
          {credential ? "Save" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function CredentialsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const creds = useLoad((s) => (org ? api.get<Credential[]>(`/credentials?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const [search, setSearch] = useUrlSearch();
  const shown = useMemo(() => {
    const q = search.trim().toLowerCase();
    return (creds.data ?? []).filter((c) => !q || [c.name, c.username, c.url, CREDENTIAL_KINDS[c.kind]]
      .some((v) => v?.toLowerCase().includes(q)));
  }, [creds.data, search]);
  const paging = usePaging(shown, search);
  const [editing, setEditing] = useState<Credential | "new" | null>(null);
  const [access, setAccess] = useState<Credential | null>(null);
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));

  const [deleting, setDeleting] = useState<Credential | null>(null);

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">Credentials</Title>
          {mayCreate && <Button onClick={() => setEditing("new")}>New credential</Button>}
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {creds.error && <Alert variant="danger" isInline title={creds.error} />}
        {creds.data && !creds.data.length ? (
          <EmptyState titleText="No credentials yet" headingLevel="h2">
            <EmptyStateBody>Machine credentials log in to hosts, source control credentials fetch git projects; proxies and certificate authorities are for projects; NetBox and environment credentials for inventory sources; Ansible Vault passwords for templates.</EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar>
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput aria-label="Find a credential" placeholder="Find by name, user, URL or type" value={search}
                    onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
                </ToolbarItem>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Credentials" variant="compact">
              <Thead><Tr><Th>Name</Th><Th>Type</Th><Th>Owner</Th><Th>Details</Th><Th>Stored</Th><Th screenReaderText="Actions" /></Tr></Thead>
              <Tbody>
                {paging.shown.map((c) => (
                  <Tr key={c.id}>
                    <Td dataLabel="Name">{c.name}</Td>
                    <Td dataLabel="Type">{CREDENTIAL_KINDS[c.kind] ?? c.kind}</Td>
                    <Td dataLabel="Owner">{owners.ownerLabel(c)}</Td>
                    <Td dataLabel="Details" className={c.url ? "glodrik-mono" : undefined}>
                      {c.url ? `${c.url}${c.username ? ` (${c.username})` : ""}`
                        : c.kind === "ca" ? `${countCertificates(c.certificates)} certificate(s)`
                        : c.kind === "environment" ? `${c.environment?.length ?? 0} entr${c.environment?.length === 1 ? "y" : "ies"}`
                        : c.kind === "vault" ? `Vault ID ${c.username || "default"}`
                        : c.username || "–"}
                    </Td>
                    <Td dataLabel="Stored">
                      <LabelGroup>
                        {FIELDS[c.kind]?.filter((f) => isSet(c, f)).map((f) => (
                          <Label key={f} isCompact>{secretLabel(c.kind, f)}</Label>
                        ))}
                        {c.environment?.map((e) => (
                          <Label key={e.name} isCompact className="glodrik-mono">{e.name}</Label>
                        ))}
                      </LabelGroup>
                    </Td>
                    <Td dataLabel="Actions" isActionCell>
                      <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                        {can(c, "edit") && <Button variant="link" isInline onClick={() => setEditing(c)}>Edit</Button>}
                        <Button variant="link" isInline onClick={() => setAccess(c)}>Access</Button>
                        {can(c, "edit") && <Button variant="link" isInline isDanger onClick={() => setDeleting(c)}>Delete</Button>}
                      </Flex>
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            {creds.data && !shown.length && (
              <EmptyState titleText="No credential matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  <Button variant="link" isInline onClick={() => setSearch("")}>Clear the search</Button>
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {!!creds.data?.length && <TableFooter {...paging.footer} noun={["credential", "credentials"]} />}
      </PageSection>
      {editing && (
        <CredentialModal credential={editing === "new" ? undefined : editing} owners={owners}
          onClose={() => setEditing(null)} onDone={creds.reload} />
      )}
      {deleting && (
        <ConfirmModal title={`Delete credential ${deleting.name}?`} confirm="Delete credential"
          action={() => api.delete(`/credentials/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); creds.reload(); }}>
          Its secrets are deleted with it. While hosts, groups or projects still use it, it can't be deleted.
        </ConfirmModal>
      )}
      {access && (
        <AccessModal onClose={() => setAccess(null)}
          scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
            ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
          scope={{ type: "credential", id: access.id, name: access.name, organizationId: access.organization_id,
            canAdmin: can(access, "admin") }} />
      )}
    </>
  );
}
