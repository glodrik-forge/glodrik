// Creating and editing a template: a page of its own (/templates/new?team=&folder=, /templates/{id}/edit), like
// the other object forms (AGENTS.md, "Page frame"). Projects and inventories come from the team's organization.
import { useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useOutlet, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Checkbox, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption, HelperText, HelperTextItem, PageSection,
  TextInput, Title,
} from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import {
  api, can, CREDENTIAL_KINDS, usableBy, type Credential, type ExecutionEnvironment, type Folder, type Group, type Host, type Named, type Project, type ProjectContent, type Template, type TemplateInput,
} from "../api";
import { Helper, Seconds, Section } from "../components/FormCard";
import { MachineCredentialSelect } from "../components/MachineCredentialSelect";
import { PickList } from "../components/PickList";
import { ENVIRONMENT_KINDS } from "../credentials";
import { checkHostPattern, IMPLICIT_GROUPS, isHostPattern } from "../hostPatterns";
import { StatusLabel } from "../components/StatusLabel";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { formatAgo, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";
import { useTeamsShown } from "../teamsShown";
import { branchLabel } from "../projects";
import { environmentLabel } from "./Environments";
import { LocationSelect, type Location } from "./FolderModals";
import { placeUrl } from "./Template";
import { templateSurveySource, type DraftEditorContext, type SurveyDraft } from "./TemplateSurvey";
import "./project-form.css";
import { useBreadcrumb } from "../breadcrumb";

/** A job may run a week at most (the API's limit). */
const MAX_TIMEOUT = 604800;

function Warning({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem variant="warning">{children}</HelperTextItem></HelperText></FormHelperText>;
}

export function TemplateFormPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const owners = useOwners();
  const template = useLoad((s) => (id ? api.get<Template>(`/templates/${id}`, s) : Promise.resolve(undefined)), [id]);
  // The team: the template's, the one the list was in, or the only one the user can create in.
  const editable = owners.teams.filter((t) => can(t, "edit"));
  const teamId = template.data?.team_id ?? params.get("team") ?? (editable.length === 1 ? editable[0]!.id : null);
  const organizationId = owners.team(teamId)?.organization_id ?? owners.organizations[0]?.id;
  const folders = useLoad((s) => (organizationId ? api.get<Folder[]>(`/folders?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  // The teams first: they name the organization whose folders, projects and inventories the form offers.
  if ((id && !template.data) || !folders.data || (!owners.teams.length && !owners.error)) {
    const error = template.error ?? folders.error ?? owners.error;
    return (
      <PageSection>
        {error ? <Alert variant="danger" isInline title={error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  const location: Location | null = template.data ? null
    : teamId ? { team_id: teamId, folder_id: params.get("folder") } : null;
  return <TemplateForm key={template.data?.id ?? "new"} template={template.data} location={location} folders={folders.data}
    owners={owners} />;
}

/** The template as it is now, beside the form. */
function CurrentTemplate({ t }: { t: Template }) {
  return (
    <section className="glodrik-panel glodrik-form-card" aria-label="Current template">
      <Title headingLevel="h2" size="xl">Current template</Title>
      <dl className="glodrik-form-current">
        <dt>Last job</dt>
        <dd>{t.last_job ? <><StatusLabel status={t.last_job.status} />{" "}
          <Link to={`/jobs/${t.last_job.id}`} title={formatTime(t.last_job.created_at)}>{formatAgo(t.last_job.created_at)}</Link></>
          : <span className="glodrik-muted">not launched yet</span>}</dd>
        <dt>Playbook</dt>
        <dd className="glodrik-mono">{t.playbook}</dd>
      </dl>
      <p className="glodrik-form-note">Changes apply to the next launch; jobs that ran keep what they ran with.</p>
    </section>
  );
}

function TemplateForm({ template, location, folders, owners }: {
  template?: Template; location: Location | null; folders: Folder[]; owners: Owners;
}) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const showTeams = useTeamsShown();
  const [place, setPlace] = useState<Location | null>(
    template ? { team_id: template.team_id, folder_id: template.folder_id } : location);
  const organizationId = owners.team(place?.team_id)?.organization_id;
  const projects = useLoad((s) => organizationId
    ? api.get<Project[]>(`/projects?organization=${organizationId}`, s) : Promise.resolve([]), [organizationId]);
  const inventories = useLoad((s) => organizationId
    ? api.get<Named[]>(`/inventories?organization=${organizationId}`, s) : Promise.resolve([]), [organizationId]);
  const ees = useLoad((s) => organizationId
    ? api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${organizationId}`, s) : Promise.resolve([]),
  [organizationId]);
  const creds = useLoad((s) => organizationId
    ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s) : Promise.resolve([]), [organizationId]);
  const [form, setForm] = useState({
    name: template?.name ?? "",
    description: template?.description ?? "",
    project_id: template?.project_id ?? "",
    playbook: template?.playbook ?? "",
    branch: template?.branch ?? "",
    inventory_id: template?.inventory_id ?? "",
    credential_id: template?.credential_id ?? "",
    strict_scope: template?.strict_scope ?? false,
    execution_environment_id: template?.execution_environment_id ?? "",
    limit: template?.limit ?? "",
    extra_vars: varsText(template?.extra_vars),
    timeout: String(template?.timeout_seconds ?? 0),
  });
  const [delegates, setDelegates] = useState<string[]>(template?.delegate_hosts ?? []);
  const [vaultIds, setVaultIds] = useState<string[]>(template?.vault_credential_ids ?? []);
  const [appIds, setAppIds] = useState<string[]>(template?.application_credential_ids ?? []);
  const [surveyDraft, setSurveyDraft] = useState<SurveyDraft>();
  const savedSurveySource = useMemo(() => templateSurveySource(template), [template]);
  const survey = surveyDraft ? surveyDraft.survey : template?.survey;
  const questionCount = survey?.pages.reduce((count, page) => count + page.questions.length, 0) ?? 0;
  const formPath = `${template ? `/templates/${template.id}/edit` : "/templates/new"}${search}`;
  const surveyEditor = useOutlet({
    name: form.name.trim(),
    source: surveyDraft ? surveyDraft.payload.survey_source ?? "" : savedSurveySource,
    back: formPath,
    apply: setSurveyDraft,
  } satisfies DraftEditorContext);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const timeoutValid = /^\d+$/.test(form.timeout) && Number(form.timeout) <= MAX_TIMEOUT;

  const project = projects.data?.find((p) => p.id === form.project_id);
  // A branch of the template's own, if the project allows it (or to take away one it no longer allows).
  const branchField = project?.kind === "git" && (project.allow_branch_override || Boolean(form.branch));
  const branch = branchField ? form.branch.trim() : "";
  // The automation content of the project's branch, or of the template's own branch: the playbooks' names, and for
  // a branch of its own suggestions and a check (none before its first sync).
  const projectId = project?.kind === "git" ? project.id : null;
  const content = useLoad((s) => projectId
    ? api.get<ProjectContent>(`/projects/${projectId}/content${branch ? `?branch=${encodeURIComponent(branch)}` : ""}`, s)
      .catch(() => null)
    : Promise.resolve(null), [projectId, branch]);
  const contentPaths = content.data?.playbooks.map((pb) => pb.path) ?? null;
  const playbookName = (path: string) => content.data?.playbooks.find((pb) => pb.path === path)?.name;
  // A synced git project on its own branch offers its playbooks to choose; a local one, or another branch, takes a path.
  const synced = project?.kind === "git" && project.revision ? project.playbooks : null;
  const playbooks = branch ? null : synced;
  const suggestions = branch ? contentPaths : synced;
  const notInBranch = branch && content.data && form.playbook.trim() && !contentPaths!.includes(form.playbook.trim());

  const hosts = useLoad((s) => (form.inventory_id ? api.get<Host[]>(`/inventories/${form.inventory_id}/hosts`, s).catch(() => [])
    : Promise.resolve([])), [form.inventory_id]);
  const groups = useLoad((s) => (form.inventory_id ? api.get<Group[]>(`/inventories/${form.inventory_id}/groups`, s).catch(() => [])
    : Promise.resolve([])), [form.inventory_id]);
  const hostNames = new Set((hosts.data ?? []).map((h) => h.name));
  const groupNames = new Set((groups.data ?? []).map((g) => g.name));
  const delegateKind = (d: string) => (isHostPattern(d) ? "pattern" : hostNames.has(d) ? "host"
    : groupNames.has(d) || IMPLICIT_GROUPS.includes(d) ? "group" : hosts.data && groups.data ? "not in the inventory" : undefined);

  const extraVars = parseVars(form.extra_vars);
  const valid = !!place && !!form.name.trim() && !!form.project_id && !!form.inventory_id && !!form.playbook.trim()
    && !!form.execution_environment_id && extraVars !== null && timeoutValid;
  const back = template ? `/templates/${template.id}` : place ? placeUrl(place, showTeams) : "/templates";
  const formCrumb = { label: template ? "Edit" : "New template", to: surveyEditor ? formPath : undefined };
  useBreadcrumb([
    ...(template ? [{ label: template.name, to: back }] : []),
    formCrumb,
    ...(surveyEditor ? [{ label: "Edit survey" }] : []),
  ], template ? undefined : { label: "Templates", to: back });

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: TemplateInput = {
      name: form.name.trim(), description: form.description.trim(), team_id: place!.team_id, folder_id: place!.folder_id,
      project_id: form.project_id, playbook: form.playbook.trim(), branch: branch || null, inventory_id: form.inventory_id,
      credential_id: form.credential_id || null, vault_credential_ids: vaultIds, application_credential_ids: appIds, strict_scope: form.strict_scope,
      execution_environment_id: form.execution_environment_id, limit: form.limit.trim() || null, delegate_hosts: delegates, extra_vars: extraVars!,
      timeout_seconds: Number(form.timeout),
      ...surveyDraft?.payload,
    };
    setBusy(true);
    setError(null);
    try {
      const saved = template ? await api.patch<Template>(`/templates/${template.id}`, body) : await api.post<Template>("/templates", body);
      navigate(`/templates/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  if (surveyEditor) {
    return !template || can(template, "edit") ? surveyEditor
      : <PageSection><Alert variant="danger" isInline title="You don’t have permission to edit this survey." /></PageSection>;
  }

  const loadError = projects.error ?? inventories.error ?? creds.error;
  // What hosts without a credential get when the template has none.
  const team = owners.team(place?.team_id);
  const org = owners.organizations.find((o) => o.id === organizationId);
  const chosenEe = ees.data?.find((x) => x.id === form.execution_environment_id);
  const vaults = (creds.data ?? []).filter((c) => c.kind === "vault");
  const vaultById = Object.fromEntries(vaults.map((c) => [c.id, c]));
  const vaultIdOf = (c: Credential) => c.username || "default";
  const vaultIdsTaken = new Set(vaultIds.map((id) => vaultById[id]).filter(Boolean).map(vaultIdOf));
  const apps = (creds.data ?? []).filter((c) => ENVIRONMENT_KINDS.includes(c.kind));
  const appById = Object.fromEntries(apps.map((c) => [c.id, c]));
  const credName = (id: string) => creds.data?.find((c) => c.id === id)?.name ?? "a credential not visible to you";
  const fallback = team?.default_credential_id ? { where: "team", name: credName(team.default_credential_id) }
    : org?.default_credential_id ? { where: "organization", name: credName(org.default_credential_id) } : null;
  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <Title headingLevel="h1">{template ? `Edit template ${template.name}` : "New template"}</Title>
        <p className="glodrik-muted">A playbook of a project, run against an inventory, launched as often as needed.</p>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="template-form" onSubmit={save} className="glodrik-form-layout">
          <div className="glodrik-form-main">
            {(error || loadError) && <Alert variant="danger" isInline title={error ?? loadError} />}
            <Section title="General" aside={<>Required fields are marked <span className="glodrik-required">*</span></>}>
              <div className="glodrik-form-grid">
                <FormGroup label="Name" isRequired fieldId="t-name">
                  <TextInput id="t-name" value={form.name} onChange={set("name")} isRequired autoFocus={!template} maxLength={127} />
                </FormGroup>
                <FormGroup label={showTeams || owners.teams.length > 1 ? "Team and folder" : "Folder"} isRequired fieldId="t-folder">
                  <LocationSelect id="t-folder" folders={folders} owners={owners} value={place}
                    organizationId={template ? owners.team(template.team_id)?.organization_id : undefined}
                    onChange={(v) => {
                      // Another organization has other projects and inventories.
                      if (owners.team(v.team_id)?.organization_id !== organizationId) {
                        setForm((f) => ({ ...f, project_id: "", inventory_id: "" }));
                        setDelegates([]);
                      }
                      setPlace(v);
                    }} />
                  <Helper>Who sees and launches it follows from there.</Helper>
                </FormGroup>
                <FormGroup label="Description" fieldId="t-description" className="glodrik-form-wide">
                  <TextInput id="t-description" value={form.description} onChange={set("description")} maxLength={500}
                    placeholder="What it does, for those who launch it" />
                </FormGroup>
              </div>
            </Section>

            <Section title="Project and playbook">
              <div className="glodrik-form-grid">
                <FormGroup label="Project" isRequired fieldId="t-project">
                  <FormSelect id="t-project" value={form.project_id} onChange={set("project_id")} isRequired>
                    <FormSelectOption value="" label={place ? "Select a project" : "Choose the team first"} isPlaceholder />
                    {(projects.data ?? []).filter((p) => (can(p, "use") && usableBy(p, place?.team_id)) || p.id === template?.project_id)
                      .map((p) => <FormSelectOption key={p.id} value={p.id} label={`${p.name} (${owners.ownerLabel(p)})`} />)}
                  </FormSelect>
                  <Helper>Projects of the organization you may use.</Helper>
                </FormGroup>
                <FormGroup label="Playbook" isRequired fieldId="t-playbook">
                  {playbooks ? (
                    <FormSelect id="t-playbook" value={form.playbook} onChange={set("playbook")} isRequired>
                      <FormSelectOption value="" label="Select a playbook" isPlaceholder />
                      {[...playbooks, ...(form.playbook && !playbooks.includes(form.playbook) ? [form.playbook] : [])]
                        .map((pb) => <FormSelectOption key={pb} value={pb} label={playbookName(pb) ? `${pb} – ${playbookName(pb)}` : pb} />)}
                    </FormSelect>
                  ) : (
                    <>
                      <TextInput id="t-playbook" value={form.playbook} onChange={set("playbook")} isRequired className="glodrik-mono"
                        placeholder="site.yml" list={suggestions ? "t-playbooks" : undefined} validated={notInBranch ? "warning" : "default"} />
                      {suggestions && <datalist id="t-playbooks">{suggestions.map((pb) => <option key={pb} value={pb} label={playbookName(pb) ?? undefined} />)}</datalist>}
                    </>
                  )}
                  {notInBranch && content.data ? (
                    <Warning>
                      Not in branch {branch} as of its last sync ({formatTime(content.data.synced_at)}): a launch fails unless
                      the playbook is there by then.
                    </Warning>
                  ) : (
                    <Helper>{branch ? (content.data
                      ? `Path in that branch; suggestions from its last sync (${formatTime(content.data.synced_at)}).`
                      : "Path in that branch; it wasn't synced yet, so the path is checked when a launch syncs it.")
                      : project?.kind === "git" && !project.revision ? "Sync the project to choose from its playbooks."
                        : playbooks ? "From the project's last sync." : "Path inside the project."}</Helper>
                  )}
                </FormGroup>
                {branchField && (
                  <FormGroup label="Branch, tag or commit" fieldId="t-branch" className="glodrik-form-wide">
                    <TextInput id="t-branch" value={form.branch} onChange={set("branch")} className="glodrik-mono"
                      placeholder={`the project's: ${project ? branchLabel(project) : ""}`}
                      validated={project?.allow_branch_override || !form.branch ? "default" : "error"} />
                    <Helper>{project?.allow_branch_override
                      ? "Optional. Every launch syncs this branch first and runs the commit fetched."
                      : "The project no longer allows a branch per template: clear this field."}</Helper>
                  </FormGroup>
                )}
              </div>
            </Section>

            <Section title="Hosts">
              <div className="glodrik-form-grid">
                <FormGroup label="Inventory" isRequired fieldId="t-inventory">
                  <FormSelect id="t-inventory" value={form.inventory_id} onChange={set("inventory_id")} isRequired>
                    <FormSelectOption value="" label={place ? "Select an inventory" : "Choose the team first"} isPlaceholder />
                    {(inventories.data ?? []).filter((i) => (can(i, "use") && usableBy(i, place?.team_id)) || i.id === template?.inventory_id)
                      .map((i) => <FormSelectOption key={i.id} value={i.id} label={`${i.name} (${owners.ownerLabel(i)})`} />)}
                  </FormSelect>
                  <Helper>Inventories of the organization you may use.</Helper>
                </FormGroup>
                <FormGroup label="Limit" fieldId="t-limit">
                  <TextInput id="t-limit" value={form.limit} onChange={set("limit")} className="glodrik-mono"
                    placeholder="all hosts" />
                  <Helper>Hosts or groups as Ansible's --limit takes them, e.g. webservers:!web3.</Helper>
                </FormGroup>
                <FormGroup label="Machine credential" fieldId="t-credential" className="glodrik-form-wide">
                  <MachineCredentialSelect id="t-credential" creds={creds.data} value={form.credential_id}
                    current={template?.credential_id} onChange={(v) => setForm((f) => ({ ...f, credential_id: v }))} owners={owners}
                    owner={place?.team_id}
                    none={fallback ? `None: the ${fallback.where} default, ${fallback.name}` : "None: hosts without one can't be reached"} isDisabled={!place} />
                  <Helper>For hosts without a credential of their own or from their groups; it doesn't win over those.</Helper>
                </FormGroup>
                <div className="glodrik-form-wide">
                  <PickList id="t-vault" label="Vault credentials" columns={["Credential", "Vault ID"]}
                    items={vaultIds.map((id) => {
                      const c = vaultById[id];
                      return { id, label: c ? `${c.name} (${owners.ownerLabel(c)})` : "not visible to you",
                        detail: c ? vaultIdOf(c) : undefined };
                    })}
                    options={vaults.filter((c) => !vaultIds.includes(c.id) && can(c, "use") && usableBy(c, place?.team_id) && !vaultIdsTaken.has(vaultIdOf(c)))
                      .map((c) => ({ id: c.id, label: `${c.name}: ${vaultIdOf(c)} (${owners.ownerLabel(c)})` }))}
                    onAdd={(v) => setVaultIds((xs) => [...xs, v])}
                    onRemove={(v) => setVaultIds((xs) => xs.filter((x) => x !== v))}
                    disabled={!place}
                    help="Ansible Vault passwords for the project's encrypted variables and files, one per vault ID. What they decrypt is masked in the job's output." />
                </div>
                <div className="glodrik-form-wide">
                  <PickList id="t-application" label="Application credentials" columns={["Credential", "Type"]}
                    items={appIds.map((id) => {
                      const c = appById[id];
                      return { id, label: c ? `${c.name} (${owners.ownerLabel(c)})` : "not visible to you",
                        detail: c ? CREDENTIAL_KINDS[c.kind] : undefined };
                    })}
                    options={apps.filter((c) => !appIds.includes(c.id) && can(c, "use") && usableBy(c, place?.team_id))
                      .map((c) => ({ id: c.id, label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]} (${owners.ownerLabel(c)})` }))}
                    onAdd={(v) => setAppIds((xs) => [...xs, v])}
                    onRemove={(v) => setAppIds((xs) => xs.filter((x) => x !== v))}
                    disabled={!place}
                    help="Logins for the applications the playbook calls, such as NetBox, Satellite or IPA: their variables and files are in the playbook's environment and masked in the job's output. Two credentials can't set the same variable." />
                </div>
                <div className="glodrik-form-wide glodrik-form-checks" role="group" aria-label="Scope">
                  <Checkbox id="t-strict" label="Strict scope" isChecked={form.strict_scope}
                    description={form.strict_scope
                      ? "Only the hosts the plays match after the limit and the delegate hosts below; no hosts added at run time."
                      : "Off: jobs reach every host of the inventory and hosts the playbook adds with add_host, connecting when first used."}
                    onChange={(_e, on) => setForm((f) => ({ ...f, strict_scope: on }))} />
                </div>
                <div className="glodrik-form-wide">
                  <PickList id="t-delegate" label="Delegate hosts"
                    columns={["Host, group or pattern", "Kind"]}
                    items={delegates.map((d) => ({ id: d, label: d, detail: delegateKind(d) }))}
                    options={[
                      ...(hosts.data ?? []).filter((h) => !delegates.includes(h.name)).map((h) => ({ id: h.name, label: h.name })),
                      ...(groups.data ?? []).filter((g) => !delegates.includes(g.name)).map((g) => ({ id: g.name, label: `group ${g.name}` })),
                    ]}
                    custom={{ label: "Or a host pattern", placeholder: "web*, ~^db\\d+$, backend:&dc1, !old", check: checkHostPattern }}
                    onAdd={(v) => setDelegates((xs) => [...xs, v])}
                    onRemove={(v) => setDelegates((xs) => xs.filter((x) => x !== v))}
                    disabled={!form.inventory_id}
                    help={form.strict_scope
                      ? "Hosts the playbook delegates to without its plays targeting them: names, groups or Ansible patterns, read together like a play's hosts and without the limit. With strict scope only these and the targeted hosts get a connection."
                      : "Optional without strict scope: their connections open at the start instead of when first used. Names, groups or Ansible patterns, like a play's hosts."} />
                </div>
              </div>
            </Section>

            <Section title="Run">
              <div className="glodrik-form-grid">
                <FormGroup label="Execution environment" isRequired fieldId="t-ee">
                  <FormSelect id="t-ee" value={form.execution_environment_id} onChange={set("execution_environment_id")} isRequired
                    isDisabled={!place}>
                    <FormSelectOption value="" label={place ? "Select an execution environment" : "Choose the team first"} isPlaceholder />
                    {(ees.data ?? []).filter((x) => (can(x, "use") && usableBy(x, place?.team_id)) || x.id === template?.execution_environment_id)
                      .map((x) => <FormSelectOption key={x.id} value={x.id} label={environmentLabel(x, owners)} />)}
                  </FormSelect>
                  <Helper>
                    The image the playbook runs in, with Ansible and the collections it needs: the organization's{" "}
                    <Link to="/environments">execution environments</Link> you may use.
                    {chosenEe?.missing.length ? ` It lacks ${chosenEe.missing.join(", ")}.` : ""}
                  </Helper>
                </FormGroup>
                <FormGroup label="Timeout" fieldId="t-timeout">
                  <Seconds id="t-timeout" value={form.timeout} onChange={(v) => setForm((f) => ({ ...f, timeout: v }))} valid={timeoutValid} />
                  <Helper>A job running longer is stopped and fails. 0: no limit; at most a week.</Helper>
                </FormGroup>
              </div>
            </Section>

            <Section title="Extra variables">
              <VarsField id="t-vars" label="Extra variables" value={form.extra_vars} onChange={(v) => setForm((f) => ({ ...f, extra_vars: v }))}
                placeholder={'version: "1.2"'}
                help="For every job; they win over the inventory's and the playbook's. Not secret: shown to everyone who can see the template." />
            </Section>

            <Section title="Survey">
              <div className="glodrik-form-head">
                <span className="glodrik-muted">{questionCount
                  ? `${questionCount} ${questionCount === 1 ? "question" : "questions"} at launch` : "No questions at launch"}</span>
                <Button component={(props) => <Link {...props} to={{ pathname: "survey", search }} />}
                  variant="secondary" icon={<PencilAltIcon />} size="sm">Edit survey</Button>
              </div>
            </Section>
          </div>
          <aside className="glodrik-form-side">
            {template ? <CurrentTemplate t={template} /> : (
              <section className="glodrik-panel glodrik-form-card" aria-label="After creating">
                <Title headingLevel="h2" size="xl">After creating</Title>
                <p className="glodrik-form-note">
                  Launch it from its page or the tree. Each job runs the project's latest synced commit (a project with
                  update on launch syncs first) and can be launched again with the same commit.
                </p>
              </section>
            )}
            <section className="glodrik-panel glodrik-form-card" aria-label="Connections">
              <Title headingLevel="h2" size="xl">Connections</Title>
              <p className="glodrik-form-note">
                Jobs reach hosts with the credentials and gateways set on the hosts and their groups in the
                inventory; hosts without a credential get the template's, else the team's or the organization's
                default. So ansible_user, passwords and SSH arguments aren't variables here.
              </p>
            </section>
          </aside>
        </Form>
      </PageSection>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="template-form" isLoading={busy} isDisabled={busy || !valid}>
          {template ? "Save changes" : "Create template"}
        </Button>
      </div>
    </>
  );
}
