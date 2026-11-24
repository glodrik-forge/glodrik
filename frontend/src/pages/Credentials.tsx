import { useState } from "react";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption,
  HelperText, HelperTextItem, Label, LabelGroup, Modal, ModalBody, ModalFooter, ModalHeader, PageSection, TextArea,
  TextInput, Title,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, countCertificates, CREDENTIAL_KINDS, type Credential, type CredentialKind } from "../api";
import { TableFooter, usePaging } from "../components/TableFooter";
import { AccessModal } from "../components/Access";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { ConfirmModal } from "../components/ConfirmModal";
import { useLoad } from "../components/useLoad";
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
};

const HELP: Record<CredentialKind, string> = {
  ssh: "Logs in to hosts; set on hosts and groups.",
  scm: "Fetches git projects: a token or password for HTTPS, or an SSH key.",
  proxy: "An HTTP(S) proxy, with a login if it needs one. Projects choose it.",
  ca: "Certificate authorities for servers with a private CA, added to the EE's. Not secret: everyone who can see the credential sees them.",
  galaxy: "A Galaxy or Automation Hub server for projects' requirements files. Organizations list theirs, in order.",
};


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
  const [certificates, setCertificates] = useState(credential?.certificates ?? "");
  const [secrets, setSecrets] = useState<Partial<Record<SecretField, string>>>({});
  const [clear, setClear] = useState<Set<SecretField>>(new Set());
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const urlValid = /^https?:\/\/[A-Za-z0-9.-]+(:[0-9]{1,5})?\/?$/.test(url.trim());
  const galaxyValid = /^https?:\/\/\S+$/.test(url.trim()) && (!authUrl.trim() || /^https?:\/\/\S+$/.test(authUrl.trim()));
  const valid = name.trim() && owner && (kind === "ssh" ? username.trim() : kind === "proxy" ? urlValid
    : kind === "galaxy" ? galaxyValid
    : kind === "ca" ? certificates.includes("-----BEGIN CERTIFICATE-----") : true);
  const usernameRequired = kind === "ssh";

  async function upload(files: FileList | null) {
    const texts = await Promise.all([...(files ?? [])].map((f) => f.text()));
    setCertificates((c) => [c.trim(), ...texts.map((x) => x.trim())].filter(Boolean).join("\n") + "\n");
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: Record<string, unknown> = { name: name.trim(), ...ownerFields(owner) };
    if (kind !== "ca" && kind !== "galaxy") body.username = username.trim();
    if (kind === "proxy" || kind === "galaxy") body.url = url.trim();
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
          {kind !== "ca" && kind !== "galaxy" && (
          <FormGroup label="Username" isRequired={usernameRequired} fieldId="c-username">
            <TextInput id="c-username" value={username} onChange={(_e, v) => setUsername(v)} maxLength={63}
              isRequired={usernameRequired} />
            {kind === "scm" && (
              <FormHelperText><HelperText><HelperTextItem>For HTTPS. SSH URLs usually name the user (git@…).</HelperTextItem></HelperText></FormHelperText>
            )}
            {kind === "proxy" && (
              <FormHelperText><HelperText><HelperTextItem>Only if the proxy needs a login, with the password.</HelperTextItem></HelperText></FormHelperText>
            )}
          </FormGroup>
          )}
          {FIELDS[kind].map((f) => {
            const stored = credential && isSet(credential, f) && !clear.has(f);
            const help = stored ? "Stored. Leave empty to keep it." : undefined;
            return (
              <FormGroup key={f} label={kind === "galaxy" && f === "password" ? "Token" : SECRETS[f]} fieldId={`c-${f}`}>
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
  const paging = usePaging(creds.data ?? []);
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
            <EmptyStateBody>Machine credentials log in to hosts, source control credentials fetch git projects; proxies and certificate authorities are for projects.</EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Table aria-label="Credentials" variant="compact">
              <Thead><Tr><Th>Name</Th><Th>Type</Th><Th>Owner</Th><Th>Details</Th><Th>Stored</Th><Th screenReaderText="Actions" /></Tr></Thead>
              <Tbody>
                {paging.shown.map((c) => (
                  <Tr key={c.id}>
                    <Td dataLabel="Name">{c.name}</Td>
                    <Td dataLabel="Type">{CREDENTIAL_KINDS[c.kind] ?? c.kind}</Td>
                    <Td dataLabel="Owner">{owners.ownerLabel(c)}</Td>
                    <Td dataLabel="Details" className={c.kind === "proxy" || c.kind === "galaxy" ? "glodrik-mono" : undefined}>
                      {c.kind === "proxy" || c.kind === "galaxy" ? `${c.url}${c.username ? ` (${c.username})` : ""}`
                        : c.kind === "ca" ? `${countCertificates(c.certificates)} certificate(s)` : c.username || "–"}
                    </Td>
                    <Td dataLabel="Stored">
                      <LabelGroup>
                        {FIELDS[c.kind]?.filter((f) => isSet(c, f)).map((f) => (
                          <Label key={f} isCompact>{c.kind === "galaxy" && f === "password" ? "Token" : SECRETS[f]}</Label>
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
