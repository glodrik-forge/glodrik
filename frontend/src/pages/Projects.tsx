import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, Checkbox, DescriptionList, DescriptionListDescription, DescriptionListGroup,
  DescriptionListTerm, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, FormSelect,
  FormSelectOption, HelperText, HelperTextItem, List, ListItem, Modal, ModalBody, ModalFooter, ModalHeader,
  Badge, PageSection, SearchInput, Tab, Tabs, TabTitleText, TextInput, Title,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import {
  api, can, countCertificates, FINISHED, shortCommit, type Credential, type Job, type Project, type ProjectContent,
} from "../api";
import { AccessModal } from "../components/Access";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { StatusLabel } from "../components/StatusLabel";
import { formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners, type Owners } from "../owners";

function Helper({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** Create or edit a git project. */
function ProjectModal({ project, owners, onClose, onDone }: {
  project?: Project; owners: Owners; onClose: () => void; onDone: (p: Project) => void;
}) {
  const [owner, setOwner] = useState(project ? ownerValue(project) : "");
  const [form, setForm] = useState({
    name: project?.name ?? "", description: project?.description ?? "", url: project?.url ?? "",
    branch: project?.branch ?? "",
    credential_id: project?.credential_id ?? "",
    proxy_credential_id: project?.proxy_credential_id ?? "", ca_credential_id: project?.ca_credential_id ?? "",
  });
  const [git, setGit] = useState({
    track_submodules: project?.track_submodules ?? false, lfs: project?.lfs ?? false,
    install_requirements: project?.install_requirements ?? true,
  });
  const [onLaunch, setOnLaunch] = useState({
    update_on_launch: project?.update_on_launch ?? false,
    update_cache_seconds: String(project?.update_cache_seconds ?? 0),
    allow_branch_override: project?.allow_branch_override ?? false,
  });
  const [syncTimeout, setSyncTimeout] = useState(String(project?.sync_timeout_seconds ?? 300));
  const timeoutValid = /^\d+$/.test(syncTimeout) && Number(syncTimeout) <= 86400;
  const cacheSeconds = Number(onLaunch.update_cache_seconds);
  const cacheValid = /^\d+$/.test(onLaunch.update_cache_seconds) && cacheSeconds <= 86400;
  const organizationId = owner ? (owner.startsWith("org:") ? owner.slice(4)
    : owners.team(owner.slice(5))?.organization_id) : undefined;
  const creds = useLoad((s) => (organizationId ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const local = project?.kind === "local";
  const valid = form.name.trim() && (local || (form.url.trim() && cacheValid && timeoutValid)) && owner;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), description: form.description.trim(), ...ownerFields(owner),
      ...(local ? {} : {
        url: form.url.trim(), branch: form.branch.trim() || null, credential_id: form.credential_id || null,
        update_on_launch: onLaunch.update_on_launch, update_cache_seconds: cacheSeconds,
        allow_branch_override: onLaunch.allow_branch_override, ...git,
        sync_timeout_seconds: Number(syncTimeout),
        proxy_credential_id: form.proxy_credential_id || null, ca_credential_id: form.ca_credential_id || null,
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
      onDone(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const usable = (creds.data ?? []).filter((c) => c.kind === "scm" && (can(c, "use") || c.id === project?.credential_id));
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const proxies = ofKind("proxy", project?.proxy_credential_id);
  const cas = ofKind("ca", project?.ca_credential_id);
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="project-title">
      <ModalHeader title={project ? `Edit ${project.name}` : "New project"} labelId="project-title" />
      <ModalBody>
        <Form id="project-form" onSubmit={save}>
          {(error || creds.error) && <Alert variant="danger" isInline isPlain title={error ?? creds.error} />}
          <FormGroup label="Name" isRequired fieldId="p-name">
            <TextInput id="p-name" value={form.name} onChange={set("name")} isRequired maxLength={63} autoFocus />
          </FormGroup>
          <FormGroup label="Description" fieldId="p-description">
            <TextInput id="p-description" value={form.description} onChange={set("description")} maxLength={500}
              placeholder="What it automates" />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="p-owner">
            <OwnerSelect id="p-owner" owners={owners} value={owner} onChange={(v) => {
              setOwner(v);
              setForm((f) => ({ ...f, credential_id: "", proxy_credential_id: "", ca_credential_id: "" }));
            }} />
          </FormGroup>
          {local ? (
            <FormGroup label="Path on the worker" fieldId="p-path">
              <TextInput id="p-path" value={project?.path ?? ""} isDisabled />
            </FormGroup>
          ) : (
            <>
              <FormGroup label="Git URL" isRequired fieldId="p-url">
                <TextInput id="p-url" value={form.url} onChange={set("url")} isRequired className="sindri-mono"
                  placeholder="https://git.example.com/infra/ansible.git" />
                <Helper>https://, ssh:// or git@host:path</Helper>
              </FormGroup>
              <FormGroup label="Branch, tag or commit" fieldId="p-branch">
                <TextInput id="p-branch" value={form.branch} onChange={set("branch")} placeholder="the repository's default branch" />
              </FormGroup>
              <FormGroup label="Source control credential" fieldId="p-cred">
                <FormSelect id="p-cred" value={form.credential_id} onChange={set("credential_id")}>
                  <FormSelectOption value="" label="None (public repository)" />
                  {usable.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
              </FormGroup>
              <FormGroup label="Options" fieldId="p-on-launch" role="group">
                <Checkbox id="p-on-launch" label="Update on launch" isChecked={onLaunch.update_on_launch}
                  description="Sync before every launch and run the commit fetched."
                  onChange={(_e, v) => setOnLaunch((o) => ({ ...o, update_on_launch: v }))} />
                <Checkbox id="p-branch-override" label="Allow a branch per template" isChecked={onLaunch.allow_branch_override}
                  description="Templates may name their own branch, tag or commit; their launches always sync it first."
                  onChange={(_e, v) => setOnLaunch((o) => ({ ...o, allow_branch_override: v }))} />
                <Checkbox id="p-track" label="Track submodules" isChecked={git.track_submodules}
                  description="Submodules follow the latest commit of their branch instead of the commit the repository pins. Jobs record the commits either way."
                  onChange={(_e, v) => setGit((g) => ({ ...g, track_submodules: v }))} />
                <Checkbox id="p-requirements" label="Install requirements" isChecked={git.install_requirements}
                  description="Install collections/requirements.yml and roles/requirements.yml with each sync, from the organization's Galaxy servers. Jobs get the versions of their sync."
                  onChange={(_e, v) => setGit((g) => ({ ...g, install_requirements: v }))} />
                <Checkbox id="p-lfs" label="Git LFS" isChecked={git.lfs}
                  description="Fetch LFS files; the sync EE needs git-lfs. Files missing on the server stay pointer files."
                  onChange={(_e, v) => setGit((g) => ({ ...g, lfs: v }))} />
              </FormGroup>
              {onLaunch.update_on_launch && (
                <FormGroup label="Cache time (seconds)" fieldId="p-cache">
                  <TextInput id="p-cache" type="number" min={0} max={86400} value={onLaunch.update_cache_seconds}
                    validated={cacheValid ? "default" : "error"}
                    onChange={(_e, v) => setOnLaunch((o) => ({ ...o, update_cache_seconds: v }))} />
                  <Helper>A launch reuses a successful sync of the same branch younger than this. 0: always sync.</Helper>
                </FormGroup>
              )}
              <FormGroup label="Sync timeout (seconds)" fieldId="p-timeout">
                <TextInput id="p-timeout" type="number" min={0} max={86400} value={syncTimeout}
                  validated={timeoutValid ? "default" : "error"} onChange={(_e, v) => setSyncTimeout(v)} />
                <Helper>A sync running longer fails and can be started again. 0: no limit.</Helper>
              </FormGroup>
              <FormGroup label="Proxy" fieldId="p-proxy">
                <FormSelect id="p-proxy" value={form.proxy_credential_id} onChange={set("proxy_credential_id")}>
                  <FormSelectOption value="" label="None: git connects directly" />
                  {proxies.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name}: ${c.url} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
                <Helper>A proxy credential, for HTTP(S); SSH connects directly.</Helper>
              </FormGroup>
              <FormGroup label="Certificate authorities" fieldId="p-cas">
                <FormSelect id="p-cas" value={form.ca_credential_id} onChange={set("ca_credential_id")}>
                  <FormSelectOption value="" label="None: the sync EE's" />
                  {cas.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
                <Helper>A certificate authorities credential, for git servers with a private CA; added to the sync EE's.</Helper>
              </FormGroup>
            </>
          )}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="project-form" isLoading={busy} isDisabled={busy || !valid}>
          {project ? "Save" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function SyncState({ p }: { p: Project }) {
  if (p.kind !== "git") return <span className="sindri-muted">local</span>;
  return (
    <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
      {p.sync_status && p.sync_job_id ? (
        <Link to={`/jobs/${p.sync_job_id}`}><StatusLabel status={p.sync_status} /></Link>
      ) : <span className="sindri-muted">never synced</span>}
      {p.revision && <span className="sindri-mono" title={p.revision}>{shortCommit(p.revision)}</span>}
      {p.sync_error && <span className="sindri-danger-text">{p.sync_error}</span>}
    </Flex>
  );
}

/** What the last sync of the project's branch found: playbooks (with the first play's name), roles and
 * collections, each from the repository or installed from the requirements files. */
function ProjectContentTabs({ p }: { p: Project }) {
  const content = useLoad((s) => api.get<ProjectContent>(`/projects/${p.id}/content`, s).catch(() => null),
    [p.id, p.revision, p.synced_at]);
  const [tab, setTab] = useState<"playbooks" | "roles" | "collections">("playbooks");
  const [filter, setFilter] = useState("");
  const c = content.data;
  if (c === undefined) return null; // loading
  if (!c) {
    return (
      <>
        <Title headingLevel="h2">Automation content</Title>
        <p className="sindri-muted">{p.revision
          ? "The last sync didn't list its content yet: sync the project to see its playbooks, roles and collections."
          : "Sync the project to see its playbooks, roles and collections."}</p>
        {p.playbooks.length > 0 && (
          <List isPlain aria-label="Playbooks" className="sindri-mono">
            {p.playbooks.map((pb) => <ListItem key={pb}>{pb}</ListItem>)}
          </List>
        )}
      </>
    );
  }
  const q = filter.trim().toLowerCase();
  const hit = (...texts: (string | null)[]) => !q || texts.some((x) => x?.toLowerCase().includes(q));
  const playbooks = c.playbooks.filter((pb) => hit(pb.path, pb.name));
  const items = (tab === "roles" ? c.roles : c.collections).filter((i) => hit(i.name, i.description, i.path));
  const count = (n: number) => <Badge isRead className="pf-v6-u-ml-sm">{n}</Badge>;
  return (
    <>
      <Title headingLevel="h2">Automation content</Title>
      <p className="sindri-muted">
        From the last sync, {formatTime(c.synced_at)}, commit <span className="sindri-mono">{shortCommit(c.revision)}</span>
        {c.content_revision && <> (with requirements: <span className="sindri-mono">{shortCommit(c.content_revision)}</span>)</>}
      </p>
      <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as typeof tab)} aria-label="Automation content">
        <Tab eventKey="playbooks" title={<TabTitleText>Playbooks{count(c.playbooks.length)}</TabTitleText>} />
        <Tab eventKey="roles" title={<TabTitleText>Roles{count(c.roles.length)}</TabTitleText>} />
        <Tab eventKey="collections" title={<TabTitleText>Collections{count(c.collections.length)}</TabTitleText>} />
      </Tabs>
      <SearchInput className="pf-v6-u-my-sm" style={{ maxWidth: "28rem" }} aria-label="Filter"
        placeholder={`Find ${tab === "playbooks" ? "a playbook" : tab === "roles" ? "a role" : "a collection"}…`}
        value={filter} onChange={(_e, v) => setFilter(v)} onClear={() => setFilter("")} />
      {tab === "playbooks" ? (
        <Table aria-label="Playbooks" variant="compact">
          <Thead><Tr><Th>Playbook</Th><Th>Description</Th></Tr></Thead>
          <Tbody>
            {playbooks.map((pb) => (
              <Tr key={pb.path}>
                <Td dataLabel="Playbook" className="sindri-mono">{pb.path}</Td>
                <Td dataLabel="Description">{pb.name ?? <span className="sindri-muted">–</span>}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      ) : (
        <Table aria-label={tab === "roles" ? "Roles" : "Collections"} variant="compact">
          <Thead><Tr><Th>Name</Th><Th>Version</Th><Th>Source</Th><Th>Description</Th></Tr></Thead>
          <Tbody>
            {items.map((i) => (
              <Tr key={`${i.source}:${i.path}`}>
                <Td dataLabel="Name" className="sindri-mono">
                  {i.name}
                  {tab === "roles" && i.source === "repository" && i.path !== `roles/${i.name}` &&
                    <div className="sindri-muted">{i.path}</div>}
                </Td>
                <Td dataLabel="Version" className="sindri-mono">{i.version ?? "–"}</Td>
                <Td dataLabel="Source">{i.source === "repository" ? "repository" : "requirements file"}</Td>
                <Td dataLabel="Description">{i.description ?? <span className="sindri-muted">–</span>}</Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
      {(tab === "playbooks" ? playbooks : items).length === 0 && (
        <p className="sindri-muted pf-v6-u-mt-sm">{q ? "Nothing matches." : `None in this commit.`}</p>
      )}
    </>
  );
}

/** Sync on push: the URL and secret to enter at GitHub, GitLab, Gitea or Forgejo. The secret is shown once,
 * right after it's made. */
function SyncOnPush({ p, onChange }: { p: Project; onChange: () => void }) {
  const [shown, setShown] = useState<{ url: string; secret: string } | null>(null);
  const [error, setError] = useState<string | null>(null);
  const edit = can(p, "edit");
  async function enable() {
    if (p.webhook_enabled && !window.confirm("Make a new secret? The current one stops working.")) return;
    setError(null);
    try {
      const hook = await api.post<{ path: string; secret: string }>(`/projects/${p.id}/webhook`, {});
      setShown({ url: `${window.location.origin}${hook.path}`, secret: hook.secret });
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  async function disable() {
    setError(null);
    try {
      await api.delete(`/projects/${p.id}/webhook`);
      setShown(null);
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  return (
    <>
      <Title headingLevel="h2" className="pf-v6-u-mt-md">Sync on push</Title>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
      <p className="sindri-muted">
        {p.webhook_enabled
          ? `On: a push to ${p.branch ? `branch ${p.branch}` : "the default branch"} syncs the project. Other branches are ignored.`
          : "Off. With a webhook at GitHub, GitLab, Gitea or Forgejo, a push to the project's branch syncs it."}
      </p>
      {shown && (
        <Alert variant="info" isInline title="Enter these at the git server; the secret isn't shown again" className="pf-v6-u-mt-sm">
          <DescriptionList isHorizontal isCompact>
            <DescriptionListGroup>
              <DescriptionListTerm>Payload URL</DescriptionListTerm>
              <DescriptionListDescription className="sindri-mono">{shown.url}</DescriptionListDescription>
            </DescriptionListGroup>
            <DescriptionListGroup>
              <DescriptionListTerm>Secret</DescriptionListTerm>
              <DescriptionListDescription className="sindri-mono">{shown.secret}</DescriptionListDescription>
            </DescriptionListGroup>
            <DescriptionListGroup>
              <DescriptionListTerm>Settings</DescriptionListTerm>
              <DescriptionListDescription>
                Content type application/json, push events. GitLab takes the secret as its token.
              </DescriptionListDescription>
            </DescriptionListGroup>
          </DescriptionList>
        </Alert>
      )}
      {edit && (
        <Flex gap={{ default: "gapSm" }} className="pf-v6-u-mt-sm">
          <Button variant="secondary" onClick={() => void enable()}>{p.webhook_enabled ? "New secret" : "Turn on"}</Button>
          {p.webhook_enabled && <Button variant="link" isDanger onClick={() => void disable()}>Turn off</Button>}
        </Flex>
      )}
    </>
  );
}

function useSync(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  async function sync(p: Project) {
    setError(null);
    try {
      await api.post<Job>(`/projects/${p.id}/sync`, {});
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  return { sync, error };
}

const syncing = (p: Project) => p.sync_status !== null && !FINISHED.includes(p.sync_status);

export function ProjectsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const projects = useLoad((s) => (org ? api.get<Project[]>(`/projects?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const [creating, setCreating] = useState(false);
  const { sync, error } = useSync(projects.reload);
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const busy = (projects.data ?? []).some(syncing);
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(projects.reload, 2000);
    return () => clearInterval(t);
  }, [busy, projects.reload]);

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">Projects</Title>
          {mayCreate && <Button onClick={() => setCreating(true)}>New project</Button>}
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {(projects.error || error) && <Alert variant="danger" isInline title={projects.error ?? error} />}
        {projects.data && !projects.data.length ? (
          <EmptyState titleText="No projects yet" headingLevel="h2">
            <EmptyStateBody>A project is a git repository with playbooks. Sync it, then use it in templates.</EmptyStateBody>
          </EmptyState>
        ) : (
          <Table aria-label="Projects" variant="compact">
            <Thead><Tr><Th>Name</Th><Th>Owner</Th><Th>Source</Th><Th>Last sync</Th><Th>Commit</Th><Th screenReaderText="Actions" /></Tr></Thead>
            <Tbody>
              {(projects.data ?? []).map((p) => (
                <Tr key={p.id}>
                  <Td dataLabel="Name"><Link to={`/projects/${p.id}`}>{p.name}</Link></Td>
                  <Td dataLabel="Owner">{owners.ownerLabel(p)}</Td>
                  <Td dataLabel="Source" className="sindri-mono">
                    {p.kind === "git" ? `${p.url}${p.branch ? ` @ ${p.branch}` : ""}` : p.path}
                  </Td>
                  <Td dataLabel="Last sync">{p.synced_at ? formatTime(p.synced_at) : "–"}</Td>
                  <Td dataLabel="Commit"><SyncState p={p} /></Td>
                  <Td dataLabel="Actions" isActionCell>
                    {p.kind === "git" && can(p, "use") && (
                      <Button variant="link" isInline icon={<SyncIcon />} isDisabled={syncing(p)}
                        onClick={() => void sync(p)}>Sync</Button>
                    )}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
      </PageSection>
      {creating && (
        <ProjectModal owners={owners} onClose={() => setCreating(false)}
          onDone={(p) => navigate(`/projects/${p.id}`)} />
      )}
    </>
  );
}

export function ProjectPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const project = useLoad((s) => api.get<Project>(`/projects/${id}`, s), [id]);
  const credential = useLoad((s) => (project.data?.credential_id
    ? api.get<Credential>(`/credentials/${project.data.credential_id}`, s).catch(() => undefined)
    : Promise.resolve(undefined)), [project.data?.credential_id]);
  const credentialLoad = (id: string | null | undefined) => (s: AbortSignal) => (id
    ? api.get<Credential>(`/credentials/${id}`, s).catch(() => undefined) : Promise.resolve(undefined));
  const proxy = useLoad(credentialLoad(project.data?.proxy_credential_id), [project.data?.proxy_credential_id]);
  const ca = useLoad(credentialLoad(project.data?.ca_credential_id), [project.data?.ca_credential_id]);
  const [editing, setEditing] = useState(false);
  const [access, setAccess] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const { sync, error: syncError } = useSync(project.reload);
  const p = project.data;
  const busy = p ? syncing(p) : false;
  useEffect(() => {
    if (!busy) return;
    const t = setInterval(project.reload, 2000);
    return () => clearInterval(t);
  }, [busy, project.reload]);

  async function remove() {
    if (!p || !window.confirm(`Delete project ${p.name}?`)) return;
    try {
      await api.delete(`/projects/${p.id}`);
      navigate("/projects");
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }

  return (
    <>
      <PageSection>
        <Breadcrumb>
          <BreadcrumbItem><Link to="/projects">Projects</Link></BreadcrumbItem>
          <BreadcrumbItem isActive>{p?.name ?? "…"}</BreadcrumbItem>
        </Breadcrumb>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <div>
            <Title headingLevel="h1">{p?.name ?? "Project"}</Title>
            {p?.description && <p className="sindri-muted">{p.description}</p>}
          </div>
          {p && (
            <Flex gap={{ default: "gapSm" }}>
              {p.kind === "git" && can(p, "use") && (
                <Button icon={<SyncIcon />} isDisabled={busy} isLoading={busy} onClick={() => void sync(p)}>
                  {busy ? "Syncing" : "Sync"}
                </Button>
              )}
              {can(p, "edit") && <Button variant="secondary" onClick={() => setEditing(true)}>Edit</Button>}
              <Button variant="secondary" onClick={() => setAccess(true)}>Access</Button>
              {can(p, "edit") && <Button variant="secondary" isDanger onClick={() => void remove()}>Delete</Button>}
            </Flex>
          )}
        </Flex>
      </PageSection>
      <PageSection>
        {(project.error || syncError || error) && <Alert variant="danger" isInline title={project.error ?? syncError ?? error} />}
        {p && (
          <DescriptionList isHorizontal isCompact>
            <DescriptionListGroup>
              <DescriptionListTerm>Owner</DescriptionListTerm>
              <DescriptionListDescription>{owners.ownerLabel(p)}</DescriptionListDescription>
            </DescriptionListGroup>
            {p.kind === "git" ? (
              <>
                <DescriptionListGroup>
                  <DescriptionListTerm>Git URL</DescriptionListTerm>
                  <DescriptionListDescription className="sindri-mono">{p.url}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Branch</DescriptionListTerm>
                  <DescriptionListDescription>{p.branch || "the repository's default branch"}</DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>On launch</DescriptionListTerm>
                  <DescriptionListDescription>
                    {p.update_on_launch ? "Syncs first" : "Runs the last synced commit"}
                    {p.update_on_launch && p.update_cache_seconds > 0
                      && `, reusing syncs younger than ${p.update_cache_seconds} s`}
                    {p.allow_branch_override && ". Templates may name their own branch."}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Sync timeout</DescriptionListTerm>
                  <DescriptionListDescription>
                    {p.sync_timeout_seconds ? `${p.sync_timeout_seconds} s` : "none"}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Content</DescriptionListTerm>
                  <DescriptionListDescription>
                    {p.track_submodules ? "Submodules follow their branch" : "Submodules at the pinned commit"}
                    {p.lfs ? "; Git LFS files fetched" : ""}
                    {p.install_requirements ? "; requirements installed" : ""}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                {p.proxy_credential_id && (
                  <DescriptionListGroup>
                    <DescriptionListTerm>Proxy</DescriptionListTerm>
                    <DescriptionListDescription className="sindri-mono">
                      {proxy.data ? `${proxy.data.name}: ${proxy.data.url}` : "not visible to you"}
                    </DescriptionListDescription>
                  </DescriptionListGroup>
                )}
                {p.ca_credential_id && (
                  <DescriptionListGroup>
                    <DescriptionListTerm>Certificate authorities</DescriptionListTerm>
                    <DescriptionListDescription>
                      {ca.data ? `${ca.data.name} (${countCertificates(ca.data.certificates)} added to the sync EE's)` : "not visible to you"}
                    </DescriptionListDescription>
                  </DescriptionListGroup>
                )}
                <DescriptionListGroup>
                  <DescriptionListTerm>Credential</DescriptionListTerm>
                  <DescriptionListDescription>
                    {p.credential_id ? (credential.data?.name ?? "not visible to you") : "none"}
                  </DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Last sync</DescriptionListTerm>
                  <DescriptionListDescription><SyncState p={p} /></DescriptionListDescription>
                </DescriptionListGroup>
                <DescriptionListGroup>
                  <DescriptionListTerm>Commit</DescriptionListTerm>
                  <DescriptionListDescription className="sindri-mono">
                    {p.revision ? `${p.revision} (${formatTime(p.synced_at!)})` : "–"}
                    {p.content_revision && <div className="sindri-muted">with collections and roles: {shortCommit(p.content_revision)}</div>}
                  </DescriptionListDescription>
                </DescriptionListGroup>
              </>
            ) : (
              <DescriptionListGroup>
                <DescriptionListTerm>Path on the worker</DescriptionListTerm>
                <DescriptionListDescription className="sindri-mono">{p.path}</DescriptionListDescription>
              </DescriptionListGroup>
            )}
          </DescriptionList>
        )}
      </PageSection>
      {p?.kind === "git" && (
        <PageSection isFilled>
          <ProjectContentTabs p={p} />
          {p.submodules.length > 0 && (
            <>
              <Title headingLevel="h2" className="pf-v6-u-mt-md">Submodules</Title>
              <List isPlain aria-label="Submodules" className="sindri-mono">
                {p.submodules.map((sm) => <ListItem key={sm.path}>{sm.path} <span title={sm.commit}>{shortCommit(sm.commit)}</span></ListItem>)}
              </List>
            </>
          )}
          {p.allow_branch_override && (
            <p className="sindri-muted">These are the project's own branch's; templates with a branch of their own may name others.</p>
          )}
          <SyncOnPush p={p} onChange={project.reload} />
        </PageSection>
      )}
      {editing && p && (
        <ProjectModal project={p} owners={owners} onClose={() => setEditing(false)} onDone={() => project.reload()} />
      )}
      {access && p && (
        <AccessModal onClose={() => setAccess(false)}
          scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
            ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
          scope={{ type: "project", id: p.id, name: p.name, organizationId: p.organization_id, canAdmin: can(p, "admin") }} />
      )}
    </>
  );
}
