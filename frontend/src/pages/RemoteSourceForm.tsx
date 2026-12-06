// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a remote source (docs: design/library.md#remote-sources-and-syncing), on the project form's
// blueprint: the server and its credential, what to sync with its filters, and the project's connection settings
// (proxy, certificate authorities).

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
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, type Credential, can, type RemoteSource } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { credentialOption } from "../components/CredentialIcon";
import {
  FieldHelp,
  HelpCheckbox,
  MenuSelect,
  MoreOptions,
  Seconds,
  Section,
} from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { collectionsText, parseCollections } from "../library";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";

export function RemoteSourceFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const src = useLoad(
    (s) => (id ? api.get<RemoteSource>(`/remote-sources/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  if (id && !src.data) {
    return (
      <PageSection>
        {src.error ? (
          <Alert variant="danger" isInline title={src.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <RemoteSourceForm key={src.data?.id ?? "new"} src={src.data} owners={owners} />;
}

const ANSIBLE_VERSION = /^\d+\.\d+(\.\d+)?$/;

function RemoteSourceForm({ src, owners }: { src?: RemoteSource; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, src);
  const [form, setForm] = useState({
    name: src?.name ?? "",
    description: src?.description ?? "",
    url: src?.url ?? "",
    credential_id: src?.credential_id ?? "",
    proxy_credential_id: src?.proxy_credential_id ?? "",
    ca_credential_id: src?.ca_credential_id ?? "",
    collections: collectionsText(src?.collections ?? []),
    roles: collectionsText(src?.roles ?? []),
    version_regex: src?.version_regex ?? "",
    latest_count: src?.latest_count ? String(src.latest_count) : "",
    ansible_version: src?.ansible_version ?? "",
    timeout: String(src?.timeout_seconds ?? 3600),
  });
  const [flags, setFlags] = useState({
    skip_tls_verify: src?.skip_tls_verify ?? false,
    proxy_direct: src?.proxy_direct ?? false,
    prereleases: src?.prereleases ?? false,
    dependencies: src?.dependencies ?? true,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = src ? `/library/remote-sources/${src.id}` : "/library/remote-sources";
  useBreadcrumb(
    src ? [{ label: src.name, to: back }, { label: "Edit" }] : [{ label: "New remote source" }],
  );
  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : src?.organization_id;
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const setNow = [src?.credential_id, src?.proxy_credential_id, src?.ca_credential_id];
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const whyNot = (c: Credential) =>
    setNow.includes(c.id) ? undefined : owners.whyNot(c, ownerTeam(owner));
  const galaxies = ofKind("galaxy", src?.credential_id);
  const proxies = ofKind("proxy", src?.proxy_credential_id);
  const cas = ofKind("ca", src?.ca_credential_id);
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));
  const flag = (k: keyof typeof flags) => (_e: unknown, v: boolean) =>
    setFlags((f) => ({ ...f, [k]: v }));
  const proxyChoice = form.proxy_credential_id || (flags.proxy_direct ? "direct" : "");
  const chooseProxy = (v: string) => {
    setForm((f) => ({ ...f, proxy_credential_id: v === "direct" ? "" : v }));
    setFlags((f) => ({ ...f, proxy_direct: v === "direct" }));
  };

  const url = form.url.trim();
  const urlOk = /^https?:\/\/\S+$/.test(url);
  const parsed = parseCollections(form.collections);
  const parsedRoles = parseCollections(form.roles, "role");
  let regexOk = true;
  try {
    if (form.version_regex) new RegExp(form.version_regex);
  } catch {
    regexOk = false;
  }
  const latest = form.latest_count.trim();
  const latestOk = !latest || (/^\d+$/.test(latest) && +latest >= 1 && +latest <= 1000);
  const ansibleOk =
    !form.ansible_version.trim() || ANSIBLE_VERSION.test(form.ansible_version.trim());
  const timeoutOk = /^\d+$/.test(form.timeout) && +form.timeout <= 86400;
  const valid = Boolean(
    form.name.trim() &&
      owner &&
      urlOk &&
      !parsed.bad &&
      !parsedRoles.bad &&
      regexOk &&
      latestOk &&
      ansibleOk &&
      timeoutOk,
  );
  const proxyName = proxies.find((c) => c.id === form.proxy_credential_id)?.name;
  const caName = cas.find((c) => c.id === form.ca_credential_id)?.name;
  const filters = [
    form.version_regex && `Versions matching ${form.version_regex}`,
    latest && `Latest ${latest}`,
    form.ansible_version.trim() && `ansible-core ${form.ansible_version.trim()}`,
    flags.prereleases && "Pre-releases",
    !flags.dependencies && "No dependencies",
  ].filter(Boolean) as string[];

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim(),
      url,
      credential_id: form.credential_id || null,
      proxy_credential_id: form.proxy_credential_id || null,
      ca_credential_id: form.ca_credential_id || null,
      collections: parsed.collections,
      roles: parsedRoles.collections,
      version_regex: form.version_regex || null,
      latest_count: latest ? Number(latest) : null,
      ansible_version: form.ansible_version.trim() || null,
      timeout_seconds: Number(form.timeout),
      ...flags,
      ...ownerFields(owner),
    };
    setBusy(true);
    setError(null);
    try {
      if (src) delete body.organization_id;
      const saved = src
        ? await api.patch<RemoteSource>(`/remote-sources/${src.id}`, body)
        : await api.post<RemoteSource>("/remote-sources", body);
      navigate(`/library/remote-sources/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const fieldError = (text: string) => (
    <FormHelperText>
      <HelperText>
        <HelperTextItem variant="error">{text}</HelperTextItem>
      </HelperText>
    </FormHelperText>
  );

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="remote_source">
            {src ? "Edit remote source" : "New remote source"}
          </KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form
          id="remote-source-form"
          onSubmit={save}
          className="glodrik-form-main glodrik-form-narrow"
        >
          {(error || creds.error) && (
            <Alert variant="danger" isInline title={error ?? creds.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="rs-name">
                <TextInput
                  id="rs-name"
                  value={form.name}
                  onChange={(_e, v) => set("name")(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!src}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="rs-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    Its editors change the source; synced namespaces belong to it too.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="rs-owner"
                  owners={owners}
                  value={owner}
                  onChange={(v) => {
                    setOwner(v);
                    setForm((f) => ({
                      ...f,
                      credential_id: "",
                      proxy_credential_id: "",
                      ca_credential_id: "",
                    }));
                  }}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="rs-description" className="glodrik-form-wide">
                <TextArea
                  id="rs-description"
                  value={form.description}
                  onChange={(_e, v) => set("description")(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>
          <Section title="Server">
            <div className="glodrik-form-grid">
              <FormGroup
                label="URL"
                isRequired
                fieldId="rs-url"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="URL">
                    The Galaxy server as ansible-galaxy takes it: galaxy.ansible.com, an Automation
                    Hub's content URL, or another Glodrik's Library URL.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="rs-url"
                  value={form.url}
                  onChange={(_e, v) => set("url")(v)}
                  isRequired
                  className="glodrik-mono"
                  validated={form.url && !urlOk ? "error" : "default"}
                />
                {form.url && !urlOk && fieldError("An http(s) URL")}
              </FormGroup>
              <FormGroup
                label="Credential"
                fieldId="rs-credential"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Credential">
                    A Galaxy credential with the server's token (and, for Automation Hub, its SSO
                    URL). None: anonymous, as galaxy.ansible.com allows.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="rs-credential"
                  value={form.credential_id}
                  onChange={set("credential_id")}
                  isDisabled={!organizationId}
                  options={[
                    { value: "", label: "None: anonymous" },
                    ...galaxies.map((c) =>
                      credentialOption(c, `${c.name} (${owners.ownerLabel(c)})`, whyNot(c)),
                    ),
                  ]}
                />
              </FormGroup>
              <div className="glodrik-form-wide glodrik-form-mores">
                <MoreOptions
                  title="Connection settings"
                  set={!!(proxyChoice || form.ca_credential_id || flags.skip_tls_verify)}
                  summary={[
                    proxyName
                      ? `Proxy: ${proxyName}`
                      : flags.proxy_direct
                        ? "Proxy: none"
                        : "Proxy",
                    caName ? `Certificate authorities: ${caName}` : "Certificate authorities",
                    flags.skip_tls_verify
                      ? "Certificate validation: ignored"
                      : "Certificate validation",
                  ].join(" · ")}
                >
                  <div className="glodrik-form-grid">
                    <FormGroup
                      label="Proxy"
                      fieldId="rs-proxy"
                      labelHelp={
                        <FieldHelp label="Proxy">
                          The worker's settings: the proxy its host passes into containers, if any.
                          None: no proxy, even when the host has one.
                        </FieldHelp>
                      }
                    >
                      <MenuSelect
                        id="rs-proxy"
                        value={proxyChoice}
                        onChange={chooseProxy}
                        options={[
                          { value: "", label: "The worker's settings" },
                          { value: "direct", label: "None: connect directly" },
                          ...proxies.map((c) =>
                            credentialOption(
                              c,
                              `${c.name}: ${c.url} (${owners.ownerLabel(c)})`,
                              whyNot(c),
                            ),
                          ),
                        ]}
                      />
                    </FormGroup>
                    <div className="glodrik-form-stack">
                      <FormGroup
                        label="Certificate authorities"
                        fieldId="rs-cas"
                        labelHelp={
                          <FieldHelp label="Certificate authorities">
                            For servers with a private CA; added to the management EE's.
                          </FieldHelp>
                        }
                      >
                        <MenuSelect
                          id="rs-cas"
                          value={form.ca_credential_id}
                          onChange={set("ca_credential_id")}
                          options={[
                            { value: "", label: "None: the management EE's" },
                            ...cas.map((c) =>
                              credentialOption(c, `${c.name} (${owners.ownerLabel(c)})`, whyNot(c)),
                            ),
                          ]}
                        />
                      </FormGroup>
                      <HelpCheckbox
                        id="rs-skip-tls"
                        label="Ignore certificate validation"
                        isChecked={flags.skip_tls_verify}
                        onChange={flag("skip_tls_verify")}
                        help={
                          <>
                            The sync doesn't check the server's certificate, so it can't tell the
                            server from an impostor. Prefer adding its CA under Certificate
                            authorities.
                          </>
                        }
                      />
                    </div>
                  </div>
                </MoreOptions>
              </div>
            </div>
          </Section>
          <Section title="What to sync">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Collections"
                fieldId="rs-collections"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Collections">
                    One per line, as in a requirements.yml: a collection with an optional version
                    range (community.general &gt;=8.0,&lt;10), or a namespace alone for all of its
                    collections.
                  </FieldHelp>
                }
              >
                <TextArea
                  id="rs-collections"
                  value={form.collections}
                  onChange={(_e, v) => set("collections")(v)}
                  resizeOrientation="vertical"
                  rows={5}
                  className="glodrik-mono"
                  validated={parsed.bad ? "error" : "default"}
                />
                {parsed.bad &&
                  fieldError(`Not a collection or namespace with a range: ${parsed.bad}`)}
              </FormGroup>
              <FormGroup
                label="Roles"
                fieldId="rs-roles"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Roles">
                    One per line: a standalone role with an optional exact version
                    (geerlingguy.docker 7.4.1). Without a version, every version the filters let
                    through.
                  </FieldHelp>
                }
              >
                <TextArea
                  id="rs-roles"
                  value={form.roles}
                  onChange={(_e, v) => set("roles")(v)}
                  resizeOrientation="vertical"
                  rows={3}
                  className="glodrik-mono"
                  validated={parsedRoles.bad ? "error" : "default"}
                />
                {parsedRoles.bad && fieldError(`Not a role with a version: ${parsedRoles.bad}`)}
              </FormGroup>
              <div className="glodrik-form-wide glodrik-form-mores">
                <MoreOptions
                  title="Filters"
                  set={filters.length > 0}
                  summary={
                    filters.length
                      ? filters.join(" · ")
                      : "Every stable version and its dependencies"
                  }
                >
                  <div className="glodrik-form-grid">
                    <FormGroup
                      label="Version pattern"
                      fieldId="rs-regex"
                      labelHelp={
                        <FieldHelp label="Version pattern">
                          A regular expression the version must match, besides its line's range.
                        </FieldHelp>
                      }
                    >
                      <TextInput
                        id="rs-regex"
                        value={form.version_regex}
                        onChange={(_e, v) => set("version_regex")(v)}
                        className="glodrik-mono"
                        validated={regexOk ? "default" : "error"}
                      />
                      {!regexOk && fieldError("Not a regular expression")}
                    </FormGroup>
                    <FormGroup
                      label="Latest versions"
                      fieldId="rs-latest"
                      labelHelp={
                        <FieldHelp label="Latest versions">
                          Only the newest this many versions of each collection. Empty: all.
                        </FieldHelp>
                      }
                    >
                      <Seconds
                        id="rs-latest"
                        value={form.latest_count}
                        onChange={set("latest_count")}
                        valid={latestOk}
                        unit="versions"
                        min={1}
                        max={1000}
                      />
                    </FormGroup>
                    <FormGroup
                      label="ansible-core"
                      fieldId="rs-ansible"
                      labelHelp={
                        <FieldHelp label="ansible-core">
                          Only versions whose requires_ansible allows this ansible-core version.
                          Empty: any.
                        </FieldHelp>
                      }
                    >
                      <TextInput
                        id="rs-ansible"
                        value={form.ansible_version}
                        onChange={(_e, v) => set("ansible_version")(v)}
                        className="glodrik-mono"
                        validated={ansibleOk ? "default" : "error"}
                      />
                      {!ansibleOk && fieldError("A version like 2.18 or 2.18.1")}
                    </FormGroup>
                    <div className="glodrik-form-stack">
                      <HelpCheckbox
                        id="rs-prereleases"
                        label="Pre-releases"
                        isChecked={flags.prereleases}
                        onChange={flag("prereleases")}
                        help="Versions like 2.0.0-rc.1 too."
                      />
                      <HelpCheckbox
                        id="rs-dependencies"
                        label="Download dependencies"
                        isChecked={flags.dependencies}
                        onChange={flag("dependencies")}
                        help="What the synced versions require, each in its highest fitting version, unless the Library has a fitting one. Off: only the listed collections, for lists that already name every dependency."
                      />
                    </div>
                  </div>
                </MoreOptions>
              </div>
              <FormGroup
                label="Timeout"
                fieldId="rs-timeout"
                labelHelp={
                  <FieldHelp label="Timeout">
                    A sync running longer is stopped; 0: no limit.
                  </FieldHelp>
                }
              >
                <Seconds
                  id="rs-timeout"
                  value={form.timeout}
                  onChange={set("timeout")}
                  valid={timeoutOk}
                />
              </FormGroup>
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {src ? "Save changes" : "Create remote source"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
