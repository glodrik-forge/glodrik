import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router";
import {
  Alert, Breadcrumb, BreadcrumbItem, Button, DescriptionList, DescriptionListDescription, DescriptionListGroup,
  DescriptionListTerm, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, FormSelect,
  FormSelectOption, HelperText, HelperTextItem, List, ListItem, Modal, ModalBody, ModalFooter, ModalHeader,
  PageSection, TextInput, Title,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { api, can, FINISHED, shortCommit, type Credential, type Job, type Project } from "../api";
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
    name: project?.name ?? "", url: project?.url ?? "", branch: project?.branch ?? "",
    credential_id: project?.credential_id ?? "",
  });
  const organizationId = owner ? (owner.startsWith("org:") ? owner.slice(4)
    : owners.team(owner.slice(5))?.organization_id) : undefined;
  const creds = useLoad((s) => (organizationId ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const local = project?.kind === "local";
  const valid = form.name.trim() && (local || form.url.trim()) && owner;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), ...ownerFields(owner),
      ...(local ? {} : { url: form.url.trim(), branch: form.branch.trim() || null, credential_id: form.credential_id || null }),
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
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="project-title">
      <ModalHeader title={project ? `Edit ${project.name}` : "New project"} labelId="project-title" />
      <ModalBody>
        <Form id="project-form" onSubmit={save}>
          {(error || creds.error) && <Alert variant="danger" isInline isPlain title={error ?? creds.error} />}
          <FormGroup label="Name" isRequired fieldId="p-name">
            <TextInput id="p-name" value={form.name} onChange={set("name")} isRequired maxLength={63} autoFocus />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="p-owner">
            <OwnerSelect id="p-owner" owners={owners} value={owner} onChange={(v) => {
              setOwner(v);
              setForm((f) => ({ ...f, credential_id: "" }));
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
    </Flex>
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
          <Title headingLevel="h1">{p?.name ?? "Project"}</Title>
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
          <Title headingLevel="h2">Playbooks</Title>
          {p.playbooks.length ? (
            <List isPlain aria-label="Playbooks" className="sindri-mono">
              {p.playbooks.map((pb) => <ListItem key={pb}>{pb}</ListItem>)}
            </List>
          ) : (
            <p className="sindri-muted">{p.revision ? "No playbooks found in the last sync." : "Sync the project to find its playbooks."}</p>
          )}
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
