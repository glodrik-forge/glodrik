// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a remote source, on the project form's
// blueprint: the Galaxy server or git repository and its credential, what to sync with its filters, and the
// project's connection settings (proxy, certificate authorities). A git repository can be a project's instead: the
// project's URL and connection then, set once for both. A git repository's roles take their versions from its
// tags or from a branch's commits.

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
import { createElement, useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, type Credential, can, type Project, type RemoteSource } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CredentialIcon, credentialOption } from "../components/CredentialIcon";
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
import { SECTION_ICONS } from "../components/sectionIcons";
import { useLoad } from "../components/useLoad";
import { CREDENTIAL_ICONS, KIND_ICONS } from "../kindIcons";
import {
  collectionsText,
  gitRolesText,
  parseCollections,
  parseGitRoles,
  REMOTE_KINDS,
} from "../library";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";
import { useZones, ZoneField } from "./HostForm";

export function RemoteSourceFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const src = useLoad(
    (s) => (id ? api.get<RemoteSource>(`/remote-sources/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(src);
  if (failed) return <ErrorPage {...failed} />;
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
/** As the project form takes it: https://, ssh:// or user@host:path. */
const GIT_URL = /^(https?:\/\/|ssh:\/\/|[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:)\S+$/;
type Kind = keyof typeof REMOTE_KINDS;

function RemoteSourceForm({ src, owners }: { src?: RemoteSource; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, src);
  const [kind, setKind] = useState<Kind>(src?.kind ?? "galaxy");
  const git = kind === "git";
  const zones = useZones();
  const [form, setForm] = useState({
    project_id: src?.project_id ?? "",
    git_mode: src?.git_mode ?? "tags",
    git_tag: src?.git_tag ?? "",
    git_branch: src?.git_branch ?? "",
    name: src?.name ?? "",
    description: src?.description ?? "",
    url: src?.url ?? "",
    credential_id: src?.credential_id ?? "",
    proxy_credential_id: src?.proxy_credential_id ?? "",
    ca_credential_id: src?.ca_credential_id ?? "",
    zone_id: src?.zone_id ?? "",
    collections: collectionsText(src?.collections ?? []),
    roles: src?.kind === "git" ? gitRolesText(src.roles) : collectionsText(src?.roles ?? []),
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
  const projects = useLoad(
    (s) =>
      git && organizationId
        ? api.get<Project[]>(`/projects?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [git, organizationId],
  );
  const projectChoices = (projects.data ?? []).filter(
    (p) => p.kind === "git" && (can(p, "use") || p.id === src?.project_id),
  );
  const ofProject = git && Boolean(form.project_id);
  const setNow = [src?.credential_id, src?.proxy_credential_id, src?.ca_credential_id];
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const whyNot = (c: Credential) =>
    setNow.includes(c.id) ? undefined : owners.whyNot(c, ownerTeam(owner));
  const logins = ofKind(git ? "scm" : "galaxy", src?.credential_id);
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

  // A Galaxy credential's server: its token goes nowhere else.
  const ofCredential = !git && Boolean(form.credential_id);
  const url = ofProject || ofCredential ? "" : form.url.trim();
  const urlOk = ofProject || ofCredential || (git ? GIT_URL : /^https?:\/\/\S+$/).test(url);
  const parsed = parseCollections(git ? "" : form.collections);
  const branch = git && form.git_mode === "branch";
  const parsedRoles = git
    ? parseGitRoles(form.roles)
    : (({ collections, bad }) => ({ roles: collections, bad }))(
        parseCollections(form.roles, "role"),
      );
  const roleOk = !git || parsedRoles.roles.length > 0;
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
      roleOk &&
      regexOk &&
      latestOk &&
      ansibleOk &&
      timeoutOk,
  );
  const proxyName = proxies.find((c) => c.id === form.proxy_credential_id)?.name;
  const caName = cas.find((c) => c.id === form.ca_credential_id)?.name;
  const filters = [
    !branch && form.version_regex && `Versions matching ${form.version_regex}`,
    latest && `Latest ${latest}`,
    !git && form.ansible_version.trim() && `ansible-core ${form.ansible_version.trim()}`,
    !branch && flags.prereleases && "Pre-releases",
    !git && !flags.dependencies && "No dependencies",
  ].filter(Boolean) as string[];

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    // A project's repository: its connection, none of the source's own.
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim(),
      url,
      project_id: ofProject ? form.project_id : null,
      credential_id: (!ofProject && form.credential_id) || null,
      proxy_credential_id: (!ofProject && form.proxy_credential_id) || null,
      ca_credential_id: (!ofProject && form.ca_credential_id) || null,
      zone_id: form.zone_id || null,
      collections: parsed.collections,
      roles: parsedRoles.roles,
      version_regex: (!branch && form.version_regex) || null,
      latest_count: latest ? Number(latest) : null,
      ansible_version: (!git && form.ansible_version.trim()) || null,
      timeout_seconds: Number(form.timeout),
      ...flags,
      ...(ofProject ? { skip_tls_verify: false, proxy_direct: false } : {}),
      ...(git
        ? {
            dependencies: false,
            git_mode: form.git_mode,
            git_tag: (!branch && form.git_tag.trim()) || null,
            git_branch: (branch && form.git_branch.trim()) || null,
            ...(branch ? { prereleases: false } : {}),
          }
        : {}),
      ...ownerFields(owner),
    };
    setBusy(true);
    setError(null);
    try {
      if (src) delete body.organization_id;
      const saved = src
        ? await api.patch<RemoteSource>(`/remote-sources/${src.id}`, body)
        : await api.post<RemoteSource>("/remote-sources", { ...body, kind });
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

  const urlGroup = !ofProject && !ofCredential && (
    <FormGroup
      label="URL"
      isRequired
      fieldId="rs-url"
      className="glodrik-form-wide"
      labelHelp={
        <FieldHelp label="URL">
          {git
            ? "The repository: https://, ssh:// or git@host:path."
            : "The Galaxy server as ansible-galaxy takes it: galaxy.ansible.com, an Automation Hub's content URL, or another Glodrik's Library URL."}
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
      {form.url &&
        !urlOk &&
        fieldError(git ? "An https://, ssh:// or git@host:path URL" : "An http(s) URL")}
    </FormGroup>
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
          {(error || creds.error || projects.error) && (
            <Alert variant="danger" isInline title={error ?? creds.error ?? projects.error} />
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
                      project_id: "",
                      credential_id: "",
                      proxy_credential_id: "",
                      ca_credential_id: "",
                    }));
                  }}
                />
              </FormGroup>
              <FormGroup
                label="Type"
                isRequired
                fieldId="rs-kind"
                labelHelp={
                  <FieldHelp label="Type">
                    A Galaxy server's collections and roles, or the roles in a git repository, its
                    tags or a branch's commits the versions.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="rs-kind"
                  value={kind}
                  onChange={(v) => {
                    setKind(v as Kind);
                    setForm((f) => ({ ...f, project_id: "", credential_id: "" }));
                  }}
                  isDisabled={Boolean(src)}
                  options={[
                    {
                      value: "galaxy",
                      label: REMOTE_KINDS.galaxy,
                      icon: <CredentialIcon kind="galaxy" />,
                    },
                    { value: "git", label: REMOTE_KINDS.git, icon: <KIND_ICONS.project /> },
                  ]}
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
              <ZoneField
                id="rs-zone"
                value={form.zone_id}
                onChange={(v) => setForm((f) => ({ ...f, zone_id: v }))}
                zones={zones.data}
                none="Main zone"
                help="The workers that run its syncs, for a server only that zone reaches."
              />
            </div>
          </Section>
          <Section
            title={REMOTE_KINDS[kind]}
            icon={createElement(
              kind === "galaxy" ? CREDENTIAL_ICONS.galaxy : SECTION_ICONS["Source control"],
            )}
          >
            <div className="glodrik-form-grid">
              {git && (
                <FormGroup
                  label="Project"
                  fieldId="rs-project"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Project">
                      A git project whose repository holds the roles: the sync uses its URL,
                      credential and connection settings. None: enter them here.
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="rs-project"
                    value={form.project_id}
                    onChange={set("project_id")}
                    isDisabled={!organizationId}
                    filter={projectChoices.length > 10}
                    options={[
                      { value: "", label: "None: enter the repository" },
                      ...projectChoices.map((p) => ({
                        value: p.id,
                        label: p.name,
                        badge: owners.ownerTag(p),
                        icon: <KIND_ICONS.project />,
                      })),
                    ]}
                  />
                </FormGroup>
              )}
              {git && urlGroup}
              {!ofProject && (
                <FormGroup
                  label="Credential"
                  fieldId="rs-credential"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Credential">
                      {git
                        ? "A source control credential: a user and password or token, or an SSH key. None: a public repository."
                        : "A Galaxy credential: its server, with the token (and, for Automation Hub, its SSO URL). None: anonymous, as galaxy.ansible.com allows, from the URL below."}
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="rs-credential"
                    value={form.credential_id}
                    onChange={set("credential_id")}
                    isDisabled={!organizationId}
                    options={[
                      { value: "", label: git ? "None: a public repository" : "None: anonymous" },
                      ...logins.map((c) =>
                        credentialOption(
                          c,
                          git ? c.name : `${c.name}: ${c.url}`,
                          whyNot(c),
                          owners.ownerTag(c),
                        ),
                      ),
                    ]}
                  />
                </FormGroup>
              )}
              {!git && urlGroup}
              {!ofProject && (
                <div className="glodrik-form-wide glodrik-form-mores">
                  <MoreOptions
                    title="Connection settings"
                    options={[
                      { name: "Proxy", value: proxyName ?? (flags.proxy_direct && "none") },
                      { name: "Certificate authorities", value: caName },
                      { name: "Certificate validation", value: flags.skip_tls_verify && "ignored" },
                    ]}
                  >
                    <div className="glodrik-form-grid">
                      <FormGroup
                        label="Proxy"
                        fieldId="rs-proxy"
                        labelHelp={
                          <FieldHelp label="Proxy">
                            The worker's settings: the proxy its host passes into containers, if
                            any. None: no proxy, even when the host has one.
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
                                `${c.name}: ${c.url}`,
                                whyNot(c),
                                owners.ownerTag(c),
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
                                credentialOption(c, c.name, whyNot(c), owners.ownerTag(c)),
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
              )}
            </div>
          </Section>
          <Section title="What to sync">
            <div className="glodrik-form-grid">
              {git && (
                <>
                  <FormGroup
                    label="Roles"
                    isRequired
                    fieldId="rs-roles"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Roles">
                        One per line, as the Library names them: a role (acme.firewall), found in
                        roles/firewall or at the repository's top, or a namespace alone (acme) for
                        every role in roles/. A directory after the name finds it there instead
                        (acme.firewall extra/fw, acme ansible/roles). The namespaces must be yours
                        or new.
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
                    {parsedRoles.bad &&
                      fieldError(`Not a role or namespace with a directory: ${parsedRoles.bad}`)}
                  </FormGroup>
                  <FormGroup
                    label="Versions"
                    isRequired
                    fieldId="rs-git-mode"
                    labelHelp={
                      <FieldHelp label="Versions">
                        Tags: each tag is a version of every role. A branch: each new commit is one,
                        such as 0.0.0+20261208.143012.a1b2c3d, for repositories without tags.
                      </FieldHelp>
                    }
                  >
                    <MenuSelect
                      id="rs-git-mode"
                      value={form.git_mode}
                      onChange={set("git_mode")}
                      options={[
                        { value: "tags", label: "Tags" },
                        { value: "branch", label: "A branch's commits" },
                      ]}
                    />
                  </FormGroup>
                  {branch ? (
                    <FormGroup
                      label="Branch"
                      fieldId="rs-branch"
                      labelHelp={
                        <FieldHelp label="Branch">
                          Empty: the project's branch, else the repository's default branch.
                        </FieldHelp>
                      }
                    >
                      <TextInput
                        id="rs-branch"
                        value={form.git_branch}
                        onChange={(_e, v) => set("git_branch")(v)}
                        className="glodrik-mono"
                      />
                    </FormGroup>
                  ) : (
                    <FormGroup
                      label="Tag"
                      fieldId="rs-tag"
                      labelHelp={
                        <FieldHelp label="Tag">
                          Only this tag. Empty: every tag the filters let through.
                        </FieldHelp>
                      }
                    >
                      <TextInput
                        id="rs-tag"
                        value={form.git_tag}
                        onChange={(_e, v) => set("git_tag")(v)}
                        className="glodrik-mono"
                      />
                    </FormGroup>
                  )}
                </>
              )}
              {!git && (
                <>
                  <FormGroup
                    label="Collections"
                    fieldId="rs-collections"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Collections">
                        One per line, as in a requirements.yml: a collection with an optional
                        version range (community.general &gt;=8.0,&lt;10), or a namespace alone for
                        all of its collections.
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
                </>
              )}
              <div className="glodrik-form-wide glodrik-form-mores">
                <MoreOptions
                  title="Filters"
                  options={filters.map((name) => ({ name, value: true }))}
                  empty={
                    branch
                      ? "Every version"
                      : git
                        ? "Every stable tag"
                        : "Every stable version and its dependencies"
                  }
                >
                  <div className="glodrik-form-grid">
                    {!branch && (
                      <FormGroup
                        label="Version pattern"
                        fieldId="rs-regex"
                        labelHelp={
                          <FieldHelp label="Version pattern">
                            {git
                              ? "A regular expression the tag must match."
                              : "A regular expression the version must match, besides its line's range."}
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
                    )}
                    <FormGroup
                      label="Latest versions"
                      fieldId="rs-latest"
                      labelHelp={
                        <FieldHelp label="Latest versions">
                          {branch
                            ? "Only the newest this many commits' versions. Empty: all."
                            : git
                              ? "Only the newest this many tags. Empty: all."
                              : "Only the newest this many versions of each collection. Empty: all."}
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
                    {!git && (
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
                    )}
                    <div className="glodrik-form-stack">
                      {!branch && (
                        <HelpCheckbox
                          id="rs-prereleases"
                          label="Pre-releases"
                          isChecked={flags.prereleases}
                          onChange={flag("prereleases")}
                          help={
                            git ? "Tags like v2.0.0-rc.1 too." : "Versions like 2.0.0-rc.1 too."
                          }
                        />
                      )}
                      {!git && (
                        <HelpCheckbox
                          id="rs-dependencies"
                          label="Download dependencies"
                          isChecked={flags.dependencies}
                          onChange={flag("dependencies")}
                          help="What the synced versions require, each in its highest fitting version, unless the Library has a fitting one. Off: only the listed collections, for lists that already name every dependency."
                        />
                      )}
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
