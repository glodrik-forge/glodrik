// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  Checkbox,
  Form,
  FormGroup,
  PageSection,
  TextArea,
  TextInput,
  Tooltip,
} from "@patternfly/react-core";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, type Credential, can, type Job, type Project } from "../api";
import { credentialOption } from "../components/CredentialIcon";
import {
  FieldHelp,
  HelpCheckbox,
  Helper,
  MAX_SECONDS,
  MenuSelect,
  MoreOptions,
  Seconds,
  Section,
} from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { useBreadcrumb } from "../breadcrumb";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

/** Create a git project or edit one: a page of its own (/projects/new, /projects/:id/edit). */
export function ProjectFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const project = useLoad(
    (s) => (id ? api.get<Project>(`/projects/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(project);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !project.data) {
    return (
      <PageSection>
        {project.error ? (
          <Alert variant="danger" isInline title={project.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <ProjectForm key={project.data?.id ?? "new"} project={project.data} owners={owners} />;
}

function ProjectForm({ project, owners }: { project?: Project; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, project);
  const [form, setForm] = useState({
    name: project?.name ?? "",
    description: project?.description ?? "",
    url: project?.url ?? "",
    branch: project?.branch ?? "",
    credential_id: project?.credential_id ?? "",
    proxy_credential_id: project?.proxy_credential_id ?? "",
    ca_credential_id: project?.ca_credential_id ?? "",
  });
  const [flags, setFlags] = useState({
    track_submodules: project?.track_submodules ?? false,
    lfs: project?.lfs ?? false,
    install_requirements: project?.install_requirements ?? true,
    sync_on_push: project?.sync_on_push ?? false,
    update_on_launch: project?.update_on_launch ?? false,
    allow_branch_override: project?.allow_branch_override ?? false,
    skip_tls_verify: project?.skip_tls_verify ?? false,
    proxy_direct: project?.proxy_direct ?? false,
  });
  const [cache, setCache] = useState(String(project?.update_cache_seconds ?? 0));
  const [syncTimeout, setSyncTimeout] = useState(String(project?.sync_timeout_seconds ?? 300));
  // A new project needs a sync before templates can use it.
  const [syncAfter, setSyncAfter] = useState(!project);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const seconds = (v: string) => /^\d+$/.test(v) && Number(v) <= MAX_SECONDS;
  const local = project?.kind === "local";
  const valid =
    !!form.name.trim() &&
    !!owner &&
    (local || (!!form.url.trim() && seconds(cache) && seconds(syncTimeout)));
  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : undefined;
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  // What the user may use, and what's set now; those the owner may not use are greyed out with why.
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const setNow = [project?.credential_id, project?.proxy_credential_id, project?.ca_credential_id];
  const whyNot = (c: Credential) =>
    setNow.includes(c.id) ? undefined : owners.whyNot(c, ownerTeam(owner));
  const scm = ofKind("scm", project?.credential_id);
  const proxies = ofKind("proxy", project?.proxy_credential_id);
  const cas = ofKind("ca", project?.ca_credential_id);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const flag = (field: keyof typeof flags) => (_e: unknown, v: boolean) =>
    setFlags((f) => ({ ...f, [field]: v }));
  const back = project ? `/projects/${project.id}` : "/projects";
  useBreadcrumb(
    project ? [{ label: project.name, to: back }, { label: "Edit" }] : [{ label: "New project" }],
  );

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim(),
      ...ownerFields(owner),
      ...(local
        ? {}
        : {
            url: form.url.trim(),
            branch: form.branch.trim() || null,
            credential_id: form.credential_id || null,
            proxy_credential_id: form.proxy_credential_id || null,
            ca_credential_id: form.ca_credential_id || null,
            ...flags,
            update_cache_seconds: Number(cache),
            sync_timeout_seconds: Number(syncTimeout),
          }),
    };
    setBusy(true);
    setError(null);
    try {
      let saved: Project;
      if (project) {
        delete body.organization_id;
        saved = await api.patch<Project>(`/projects/${project.id}`, body);
      } else {
        saved = await api.post<Project>("/projects", { ...body, kind: "git" });
      }
      if (syncAfter && saved.kind === "git") {
        try {
          await api.post<Job>(`/projects/${saved.id}/sync`, {});
        } catch (err) {
          // Saved all the same; the project page shows the state and offers Sync.
          navigate(`/projects/${saved.id}`, {
            state: {
              notice: `Saved, but the sync didn't start: ${err instanceof Error ? err.message : err}`,
            },
          });
          return;
        }
      }
      navigate(`/projects/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const proxyName = proxies.find((c) => c.id === form.proxy_credential_id)?.name;
  // The proxy: the worker's settings (""), none ("direct") or a proxy credential.
  const proxyChoice = form.proxy_credential_id || (flags.proxy_direct ? "direct" : "");
  const chooseProxy = (v: string) => {
    setForm((f) => ({ ...f, proxy_credential_id: v === "direct" ? "" : v }));
    setFlags((f) => ({ ...f, proxy_direct: v === "direct" }));
  };
  const caName = cas.find((c) => c.id === form.ca_credential_id)?.name;
  const gitOptions = [
    flags.allow_branch_override && "Branch override",
    flags.track_submodules && "Track submodules",
    flags.lfs && "Git LFS",
  ].filter(Boolean);
  const noSecret = project && flags.sync_on_push && project.webhook_secret_count === 0;

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="project">{project ? "Edit project" : "New project"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="project-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || creds.error) && (
            <Alert variant="danger" isInline title={error ?? creds.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="p-name">
                <TextInput
                  id="p-name"
                  value={form.name}
                  onChange={set("name")}
                  isRequired
                  maxLength={127}
                  autoFocus={!project}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="p-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) it belongs to; credentials come from its
                    organization.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="p-owner"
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
              <FormGroup label="Description" fieldId="p-description" className="glodrik-form-wide">
                <TextArea
                  id="p-description"
                  value={form.description}
                  onChange={set("description")}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>

          <Section title="Source control">
            {local ? (
              <div className="glodrik-form-grid">
                <FormGroup label="Source type" fieldId="p-kind">
                  <MenuSelect
                    id="p-kind"
                    value="local"
                    isDisabled
                    options={[{ value: "local", label: "Local directory" }]}
                    onChange={() => {}}
                  />
                </FormGroup>
                <FormGroup label="Path on the worker" fieldId="p-path">
                  <TextInput
                    id="p-path"
                    value={project?.path ?? ""}
                    isDisabled
                    className="glodrik-mono"
                  />
                </FormGroup>
              </div>
            ) : (
              <div className="glodrik-form-grid glodrik-form-grid-source">
                <FormGroup label="Source type" fieldId="p-kind">
                  <MenuSelect
                    id="p-kind"
                    value="git"
                    isDisabled
                    options={[{ value: "git", label: "Git" }]}
                    onChange={() => {}}
                  />
                </FormGroup>
                <FormGroup label="Source credential" fieldId="p-cred">
                  <div className="glodrik-form-with-button">
                    <MenuSelect
                      id="p-cred"
                      value={form.credential_id}
                      onChange={(v) => set("credential_id")(null, v)}
                      options={[
                        { value: "", label: "None (public repository)" },
                        ...scm.map((c) =>
                          credentialOption(c, `${c.name} (${owners.ownerLabel(c)})`, whyNot(c)),
                        ),
                      ]}
                    />
                    <Tooltip content="Credentials, in a new tab">
                      <Button
                        variant="secondary"
                        component="a"
                        href="/credentials"
                        target="_blank"
                        rel="noopener noreferrer"
                        aria-label="Open credentials in a new tab"
                        icon={<ExternalLinkAltIcon />}
                      />
                    </Tooltip>
                  </div>
                </FormGroup>
                <FormGroup
                  label="Repository URL"
                  isRequired
                  fieldId="p-url"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Repository URL">
                      An HTTPS or SSH URL: https://, ssh:// or git@host:path.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="p-url"
                    value={form.url}
                    onChange={set("url")}
                    isRequired
                    className="glodrik-mono"
                  />
                </FormGroup>
                <FormGroup
                  label="Branch / tag / commit"
                  fieldId="p-branch"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Branch / tag / commit">
                      What a sync checks out. Empty: the repository's default branch.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="p-branch"
                    value={form.branch}
                    onChange={set("branch")}
                    className="glodrik-mono"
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
                        fieldId="p-proxy"
                        labelHelp={
                          <FieldHelp label="Proxy">
                            For HTTP(S); SSH connects directly. The worker's settings: the proxy its
                            host passes into containers, if any. None: no proxy, even when the host
                            has one.
                          </FieldHelp>
                        }
                      >
                        <MenuSelect
                          id="p-proxy"
                          value={proxyChoice}
                          onChange={chooseProxy}
                          options={[
                            { value: "", label: "The worker's settings" },
                            { value: "direct", label: "None: git connects directly" },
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
                          fieldId="p-cas"
                          labelHelp={
                            <FieldHelp label="Certificate authorities">
                              For git servers with a private CA; added to the management EE's.
                            </FieldHelp>
                          }
                        >
                          <MenuSelect
                            id="p-cas"
                            value={form.ca_credential_id}
                            onChange={(v) => set("ca_credential_id")(null, v)}
                            options={[
                              { value: "", label: "None: the management EE's" },
                              ...cas.map((c) =>
                                credentialOption(
                                  c,
                                  `${c.name} (${owners.ownerLabel(c)})`,
                                  whyNot(c),
                                ),
                              ),
                            ]}
                          />
                        </FormGroup>
                        <HelpCheckbox
                          id="p-skip-tls"
                          label="Ignore certificate validation"
                          isChecked={flags.skip_tls_verify}
                          onChange={flag("skip_tls_verify")}
                          help={
                            <>
                              git doesn't check the HTTPS server's certificate, so it can't tell the
                              server from an impostor. Prefer adding the server's CA under
                              Certificate authorities.
                            </>
                          }
                        />
                      </div>
                    </div>
                  </MoreOptions>
                  <MoreOptions
                    title="Advanced Git options"
                    set={gitOptions.length > 0}
                    summary={
                      gitOptions.length
                        ? `On: ${gitOptions.join(" · ")}`
                        : "Branch override · Submodules · Git LFS"
                    }
                  >
                    <div
                      className="glodrik-form-checks glodrik-form-checks-row"
                      role="group"
                      aria-label="Repository options"
                    >
                      <HelpCheckbox
                        id="p-branch-override"
                        label="Allow branch override"
                        isChecked={flags.allow_branch_override}
                        onChange={flag("allow_branch_override")}
                        help="Templates may name their own branch, tag or commit; their launches sync it first."
                      />
                      <HelpCheckbox
                        id="p-track"
                        label="Track submodules"
                        isChecked={flags.track_submodules}
                        onChange={flag("track_submodules")}
                        help="Follow their branch instead of the pinned commit."
                      />
                      <HelpCheckbox
                        id="p-lfs"
                        label="Git LFS"
                        isChecked={flags.lfs}
                        onChange={flag("lfs")}
                        help="Fetch LFS files; the management EE has git-lfs."
                      />
                    </div>
                  </MoreOptions>
                </div>
              </div>
            )}
          </Section>

          {!local && (
            <Section title="Sync behavior">
              <div className="glodrik-form-sync">
                <div className="glodrik-form-checks" role="group" aria-label="Sync options">
                  <HelpCheckbox
                    id="p-on-launch"
                    label="Update on launch"
                    isChecked={flags.update_on_launch}
                    onChange={flag("update_on_launch")}
                    help="Sync before a launch unless a sync within the cache timeout has the branch."
                  />
                  <HelpCheckbox
                    id="p-requirements"
                    label="Install requirements"
                    isChecked={flags.install_requirements}
                    onChange={flag("install_requirements")}
                    help="Install collections and roles from requirements.yml with each sync."
                  />
                  <HelpCheckbox
                    id="p-push"
                    label="Sync on push"
                    isChecked={flags.sync_on_push}
                    onChange={flag("sync_on_push")}
                    help="A push to the branch syncs it, through a webhook of GitHub, GitLab, Gitea or Forgejo; its secrets are on the Permissions tab."
                  />
                  {noSecret && (
                    <Helper variant="warning">
                      No webhook secret yet: pushes are refused until one is made on the Permissions
                      tab.
                    </Helper>
                  )}
                </div>
                <div className="glodrik-form-sync-side">
                  {flags.update_on_launch && (
                    <FormGroup
                      label="Cache timeout"
                      fieldId="p-cache"
                      labelHelp={
                        <FieldHelp label="Cache timeout">
                          A launch reuses a sync of its branch younger than this.
                        </FieldHelp>
                      }
                    >
                      <Seconds
                        id="p-cache"
                        value={cache}
                        onChange={setCache}
                        valid={seconds(cache)}
                      />
                      <Helper>0: always sync.</Helper>
                    </FormGroup>
                  )}
                  <FormGroup
                    label="Sync timeout"
                    fieldId="p-timeout"
                    labelHelp={<FieldHelp label="Sync timeout">A longer sync fails.</FieldHelp>}
                  >
                    <Seconds
                      id="p-timeout"
                      value={syncTimeout}
                      onChange={setSyncTimeout}
                      valid={seconds(syncTimeout)}
                    />
                    <Helper>0: no time limit.</Helper>
                  </FormGroup>
                </div>
              </div>
            </Section>
          )}
          <div className="glodrik-form-actions">
            {!local && (
              <Checkbox
                id="p-sync-after"
                label={project ? "Sync after saving" : "Sync after creating"}
                isChecked={syncAfter}
                onChange={(_e, v) => setSyncAfter(v)}
                className="glodrik-form-actions-start"
              />
            )}
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {project ? "Save changes" : "Create project"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
