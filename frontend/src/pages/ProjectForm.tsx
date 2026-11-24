import { useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Button, Checkbox, Form, FormGroup, FormSelect, FormSelectOption,
  InputGroup, InputGroupItem, InputGroupText, PageSection, Popover, TextArea, TextInput, Title, Tooltip,
} from "@patternfly/react-core";
import ArrowLeftIcon from "@patternfly/react-icons/dist/esm/icons/arrow-left-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { api, can, shortCommit, type Credential, type Job, type Project, type Template } from "../api";
import { Helper, Section } from "../components/FormCard";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { ProjectStatus } from "../components/ProjectStatus";
import { formatAgo, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";
import { branchLabel } from "../projects";
import "./project-form.css";

const MAX_SECONDS = 86400;

/** Seconds, with the unit after the field. */
function Seconds({ id, value, onChange, valid, disabled }: {
  id: string; value: string; onChange: (v: string) => void; valid: boolean; disabled?: boolean;
}) {
  return (
    <InputGroup className="glodrik-input-unit">
      <InputGroupItem isFill>
        <TextInput id={id} type="number" min={0} max={MAX_SECONDS} value={value} isDisabled={disabled}
          validated={valid ? "default" : "error"} onChange={(_e, v) => onChange(v)} />
      </InputGroupItem>
      <InputGroupText>seconds</InputGroupText>
    </InputGroup>
  );
}

/** The project as it is now, beside the form: status, last sync and the templates using it. */
function CurrentProject({ p }: { p: Project }) {
  const templates = useLoad((s) => api.get<Template[]>(`/templates?project=${p.id}`, s), [p.id]);
  const list = templates.data ?? [];
  return (
    <section className="glodrik-panel glodrik-form-card" aria-label="Current project">
      <header className="glodrik-form-card-head">
        <Title headingLevel="h2" size="xl">Current project</Title>
        <ProjectStatus p={p} badge />
      </header>
      <dl className="glodrik-form-facts">
        {p.kind === "git" && (
          <>
            <dt>Last successful sync</dt>
            <dd>{p.synced_at ? <Tooltip content={formatTime(p.synced_at)}><span tabIndex={0}>{formatAgo(p.synced_at)}</span></Tooltip> : "never"}</dd>
            <dt>Branch</dt><dd className="glodrik-mono">{branchLabel(p)}</dd>
            <dt>Revision</dt><dd className="glodrik-mono">{p.revision ? shortCommit(p.revision).slice(0, 8) : "–"}</dd>
          </>
        )}
        <dt>Linked templates</dt>
        <dd>
          {templates.data ? list.length : "…"}
          {list.length > 0 && (
            <Popover aria-label="Templates using this project" headerContent="Templates using this project"
              bodyContent={(
                <ul className="glodrik-form-templates">
                  {list.map((t) => <li key={t.id}><Link to={`/templates?q=${encodeURIComponent(t.name)}`}>{t.name}</Link>
                    <span className="glodrik-muted"> · {t.playbook}</span></li>)}
                </ul>
              )}>
              <Button variant="link" isInline>View templates</Button>
            </Popover>
          )}
        </dd>
      </dl>
      <p className="glodrik-muted glodrik-form-note">
        Saved changes apply to future syncs and launches. Existing job runs keep what they ran.
      </p>
    </section>
  );
}

/** Create a git project or edit one: a page of its own (/projects/new, /projects/:id/edit). */
export function ProjectFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const project = useLoad((s) => (id ? api.get<Project>(`/projects/${id}`, s) : Promise.resolve(undefined)), [id]);
  if (id && !project.data) {
    return (
      <PageSection>
        {project.error ? <Alert variant="danger" isInline title={project.error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  return <ProjectForm key={project.data?.id ?? "new"} project={project.data} owners={owners} />;
}

function ProjectForm({ project, owners }: { project?: Project; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useState(project ? ownerValue(project) : "");
  const [form, setForm] = useState({
    name: project?.name ?? "", description: project?.description ?? "", url: project?.url ?? "",
    branch: project?.branch ?? "",
    credential_id: project?.credential_id ?? "",
    proxy_credential_id: project?.proxy_credential_id ?? "", ca_credential_id: project?.ca_credential_id ?? "",
  });
  const [flags, setFlags] = useState({
    track_submodules: project?.track_submodules ?? false, lfs: project?.lfs ?? false,
    install_requirements: project?.install_requirements ?? true, sync_on_push: project?.sync_on_push ?? false,
    update_on_launch: project?.update_on_launch ?? false, allow_branch_override: project?.allow_branch_override ?? false,
  });
  const [cache, setCache] = useState(String(project?.update_cache_seconds ?? 0));
  const [syncTimeout, setSyncTimeout] = useState(String(project?.sync_timeout_seconds ?? 300));
  // A new project needs a sync before templates can use it.
  const [syncAfter, setSyncAfter] = useState(!project);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const seconds = (v: string) => /^\d+$/.test(v) && Number(v) <= MAX_SECONDS;
  const local = project?.kind === "local";
  const valid = !!form.name.trim() && !!owner && (local || (!!form.url.trim() && seconds(cache) && seconds(syncTimeout)));
  const organizationId = owner ? (owner.startsWith("org:") ? owner.slice(4)
    : owners.team(owner.slice(5))?.organization_id) : undefined;
  const creds = useLoad((s) => (organizationId ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const scm = ofKind("scm", project?.credential_id);
  const proxies = ofKind("proxy", project?.proxy_credential_id);
  const cas = ofKind("ca", project?.ca_credential_id);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const flag = (field: keyof typeof flags) => (_e: unknown, v: boolean) => setFlags((f) => ({ ...f, [field]: v }));
  const back = project ? `/projects/${project.id}` : "/projects";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), description: form.description.trim(), ...ownerFields(owner),
      ...(local ? {} : {
        url: form.url.trim(), branch: form.branch.trim() || null, credential_id: form.credential_id || null,
        proxy_credential_id: form.proxy_credential_id || null, ca_credential_id: form.ca_credential_id || null,
        ...flags, update_cache_seconds: Number(cache), sync_timeout_seconds: Number(syncTimeout),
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
          navigate(`/projects/${saved.id}`, { state: { notice: `Saved, but the sync didn't start: ${err instanceof Error ? err.message : err}` } });
          return;
        }
      }
      navigate(`/projects/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <Link to={back} className="glodrik-back"><ArrowLeftIcon /> {project ? project.name : "Projects"}</Link>
        <Title headingLevel="h1">{project ? "Edit project" : "New project"}</Title>
        <p className="glodrik-muted">
          {project ? "Update the repository settings and how the project syncs."
            : "A git repository with playbooks, roles and collections, for templates to run."}
        </p>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="project-form" onSubmit={save} className="glodrik-form-layout">
          <div className="glodrik-form-main">
            {(error || creds.error) && <Alert variant="danger" isInline title={error ?? creds.error} />}
            <Section title="General" aside={<>Required fields are marked <span className="glodrik-required">*</span></>}>
              <div className="glodrik-form-grid">
                <FormGroup label="Name" isRequired fieldId="p-name">
                  <TextInput id="p-name" value={form.name} onChange={set("name")} isRequired maxLength={63} autoFocus={!project} />
                  <Helper>A recognizable name for the project.</Helper>
                </FormGroup>
                <FormGroup label="Owner" isRequired fieldId="p-owner">
                  <OwnerSelect id="p-owner" owners={owners} value={owner} onChange={(v) => {
                    setOwner(v);
                    setForm((f) => ({ ...f, credential_id: "", proxy_credential_id: "", ca_credential_id: "" }));
                  }} />
                  <Helper>The team (or the whole organization) it belongs to; credentials come from its organization.</Helper>
                </FormGroup>
                <FormGroup label="Description" fieldId="p-description" className="glodrik-form-wide">
                  <TextArea id="p-description" value={form.description} onChange={set("description")} maxLength={500}
                    resizeOrientation="vertical" rows={2} placeholder="What it automates" />
                </FormGroup>
              </div>
            </Section>

            <Section title="Source control">
              {local ? (
                <div className="glodrik-form-grid">
                  <FormGroup label="Source type" fieldId="p-kind">
                    <FormSelect id="p-kind" value="local" isDisabled><FormSelectOption value="local" label="Local directory" /></FormSelect>
                  </FormGroup>
                  <FormGroup label="Path on the worker" fieldId="p-path">
                    <TextInput id="p-path" value={project?.path ?? ""} isDisabled className="glodrik-mono" />
                  </FormGroup>
                </div>
              ) : (
                <div className="glodrik-form-grid glodrik-form-grid-source">
                  <FormGroup label="Source type" fieldId="p-kind">
                    <FormSelect id="p-kind" value="git" isDisabled><FormSelectOption value="git" label="Git" /></FormSelect>
                  </FormGroup>
                  <FormGroup label="Source credential" fieldId="p-cred">
                    <div className="glodrik-form-with-button">
                      <FormSelect id="p-cred" value={form.credential_id} onChange={set("credential_id")}>
                        <FormSelectOption value="" label="None (public repository)" />
                        {scm.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                      </FormSelect>
                      <Tooltip content="Credentials, in a new tab">
                        <Button variant="secondary" component="a" href="/credentials" target="_blank" rel="noopener noreferrer"
                          aria-label="Open credentials in a new tab" icon={<ExternalLinkAltIcon />} />
                      </Tooltip>
                    </div>
                  </FormGroup>
                  <FormGroup label="Repository URL" isRequired fieldId="p-url" className="glodrik-form-wide">
                    <TextInput id="p-url" value={form.url} onChange={set("url")} isRequired className="glodrik-mono"
                      placeholder="https://git.example.com/infra/ansible.git" />
                    <Helper>An HTTPS or SSH URL: https://, ssh:// or git@host:path.</Helper>
                  </FormGroup>
                  <FormGroup label="Branch / tag / commit" fieldId="p-branch">
                    <TextInput id="p-branch" value={form.branch} onChange={set("branch")} className="glodrik-mono" />
                    <Helper>Empty: the repository's default branch.</Helper>
                  </FormGroup>
                  <FormGroup label="Proxy" fieldId="p-proxy">
                    <FormSelect id="p-proxy" value={form.proxy_credential_id} onChange={set("proxy_credential_id")}>
                      <FormSelectOption value="" label="None: git connects directly" />
                      {proxies.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name}: ${c.url} (${owners.ownerLabel(c)})`} />)}
                    </FormSelect>
                    <Helper>For HTTP(S); SSH connects directly.</Helper>
                  </FormGroup>
                  <FormGroup label="Certificate authorities" fieldId="p-cas" className="glodrik-form-wide">
                    <FormSelect id="p-cas" value={form.ca_credential_id} onChange={set("ca_credential_id")}>
                      <FormSelectOption value="" label="None: the sync EE's" />
                      {cas.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                    </FormSelect>
                    <Helper>For git servers with a private CA; added to the sync EE's.</Helper>
                  </FormGroup>
                  <div className="glodrik-form-wide glodrik-form-checks glodrik-form-checks-row" role="group" aria-label="Repository options">
                    <Checkbox id="p-branch-override" label="Allow branch override" isChecked={flags.allow_branch_override}
                      description="Templates may name their own branch, tag or commit; their launches sync it first."
                      onChange={flag("allow_branch_override")} />
                    <Checkbox id="p-track" label="Track submodules" isChecked={flags.track_submodules}
                      description="Follow their branch instead of the pinned commit."
                      onChange={flag("track_submodules")} />
                    <Checkbox id="p-lfs" label="Git LFS" isChecked={flags.lfs}
                      description="Fetch LFS files; the sync EE needs git-lfs."
                      onChange={flag("lfs")} />
                  </div>
                </div>
              )}
            </Section>

            {!local && (
              <Section title="Sync behavior">
                <div className="glodrik-form-sync">
                  <div className="glodrik-form-checks" role="group" aria-label="Sync options">
                    <Checkbox id="p-on-launch" label="Update on launch" isChecked={flags.update_on_launch}
                      description="Sync before a launch unless a sync within the cache timeout has the branch."
                      onChange={flag("update_on_launch")} />
                    <Checkbox id="p-requirements" label="Install requirements" isChecked={flags.install_requirements}
                      description="Install collections and roles from requirements.yml with each sync."
                      onChange={flag("install_requirements")} />
                    <Checkbox id="p-push" label="Sync on push" isChecked={flags.sync_on_push}
                      description={<>A push to the branch syncs it, through a webhook of GitHub, GitLab, Gitea or Forgejo; its
                        secrets are on the Permissions tab
                        {project && flags.sync_on_push && project.webhook_secret_count === 0
                          ? <strong>: there is none yet, so pushes are refused until one is made.</strong> : "."}</>}
                      onChange={flag("sync_on_push")} />
                  </div>
                  <div className="glodrik-form-sync-side">
                    <FormGroup label="Cache timeout" fieldId="p-cache">
                      <Seconds id="p-cache" value={cache} onChange={setCache} valid={seconds(cache)} disabled={!flags.update_on_launch} />
                      <Helper>{flags.update_on_launch ? "A launch reuses a younger sync of its branch. 0: always sync."
                        : "With update on launch."}</Helper>
                    </FormGroup>
                    <FormGroup label="Timeout" fieldId="p-timeout">
                      <Seconds id="p-timeout" value={syncTimeout} onChange={setSyncTimeout} valid={seconds(syncTimeout)} />
                      <Helper>A longer sync fails. 0 disables the time limit.</Helper>
                    </FormGroup>
                    <Checkbox id="p-sync-after" label="Sync after saving" isChecked={syncAfter}
                      onChange={(_e, v) => setSyncAfter(v)} />
                  </div>
                </div>
              </Section>
            )}
          </div>

          <aside className="glodrik-form-side">
            {project ? <CurrentProject p={project} /> : (
              <section className="glodrik-panel glodrik-form-card" aria-label="After creating">
                <Title headingLevel="h2" size="xl">After creating</Title>
                <p className="glodrik-form-note">
                  Templates can use the project once a sync succeeded: it fetches the repository, finds the playbooks
                  and installs the requirements. Keep "Sync after saving" on to start it right away.
                </p>
              </section>
            )}
            {project && !local && (
              <section className="glodrik-panel glodrik-form-card" aria-label="Before you save">
                <Title headingLevel="h2" size="xl">Before you save</Title>
                <p className="glodrik-form-note">
                  Changing the repository or branch may change which playbooks are available after the next sync.
                </p>
              </section>
            )}
          </aside>
        </Form>
      </PageSection>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="project-form" isLoading={busy} isDisabled={busy || !valid}>
          {project ? "Save changes" : "Create project"}
        </Button>
      </div>
    </>
  );
}
