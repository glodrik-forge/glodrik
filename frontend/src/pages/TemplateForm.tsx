// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a template: a page of its own (/templates/new?team=&folder=, /templates/{id}/edit), like
// the other object forms (AGENTS.md, "Page frame"). Projects and inventories come from the team's organization.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  PageSection,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { useMemo, useState } from "react";
import {
  Link,
  useLocation,
  useNavigate,
  useOutlet,
  useParams,
  useSearchParams,
} from "react-router";
import {
  api,
  CREDENTIAL_KINDS,
  type Credential,
  can,
  type ExecutionEnvironment,
  type Folder,
  type Group,
  type Host,
  type Named,
  type Project,
  type ProjectContent,
  type Prompt,
  type Template,
  type TemplateInput,
  usableBy,
} from "../api";
import { CredentialIcon } from "../components/CredentialIcon";
import {
  FieldHelp,
  HelpCheckbox,
  Helper,
  MenuSelect,
  MoreOptions,
  Seconds,
  Section,
} from "../components/FormCard";
import { formatTime } from "../components/format";
import { KindTitle } from "../components/KindTitle";
import {
  MAX_FORKS,
  MAX_TIMEOUT,
  PromptCheckbox,
  TagsPick,
  validCount,
} from "../components/LaunchPrompts";
import { MachineCredentialSelect } from "../components/MachineCredentialSelect";
import { PickList } from "../components/PickList";
import { useLoad } from "../components/useLoad";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { VaultCredentialsPick } from "../components/VaultCredentialsPick";
import { ENVIRONMENT_KINDS, vaultDefaults } from "../credentials";
import { environmentDefault, environmentLabel, FROM_LABELS } from "../environments";
import { checkHostPattern, IMPLICIT_GROUPS, isHostPattern } from "../hostPatterns";
import { type Owners, useOwners } from "../owners";
import { branchLabel } from "../projects";
import { useTeamsShown } from "../teamsShown";
import { type Location, LocationSelect } from "./FolderModals";
import { placeUrl } from "./Template";
import { type DraftEditorContext, type SurveyDraft, templateSurveySource } from "./TemplateSurvey";
import "./project-form.css";
import { useBreadcrumb } from "../breadcrumb";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";
import {
  JOB_TYPES,
  jobType,
  joinTags,
  playbookTags,
  RUN_OPTION_LABELS,
  splitTags,
  VERBOSITY_LABELS,
} from "../runOptions";

export function TemplateFormPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const owners = useOwners();
  const template = useLoad(
    (s) => (id ? api.get<Template>(`/templates/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  // The team: the template's, the one the list was in, the one chosen in the sidebar, or the only one the user can
  // create in.
  const editable = owners.teams.filter((t) => can(t, "edit"));
  const teamId =
    template.data?.team_id ??
    params.get("team") ??
    owners.chosenTeam ??
    (editable.length === 1 ? editable[0]!.id : null);
  const organizationId = owners.team(teamId)?.organization_id ?? owners.organizations[0]?.id;
  const folders = useLoad(
    (s) =>
      organizationId
        ? api.get<Folder[]>(`/folders?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const failed = failedLoad(template);
  if (failed) return <ErrorPage {...failed} />;
  // The teams first: they name the organization whose folders, projects and inventories the form offers.
  if ((id && !template.data) || !folders.data || (!owners.teams.length && !owners.error)) {
    const error = template.error ?? folders.error ?? owners.error;
    return (
      <PageSection>
        {error ? (
          <Alert variant="danger" isInline title={error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  const location: Location | null = template.data
    ? null
    : teamId
      ? { team_id: teamId, folder_id: params.get("folder") }
      : null;
  return (
    <TemplateForm
      key={template.data?.id ?? "new"}
      template={template.data}
      location={location}
      folders={folders.data}
      owners={owners}
    />
  );
}

function TemplateForm({
  template,
  location,
  folders,
  owners,
}: {
  template?: Template;
  location: Location | null;
  folders: Folder[];
  owners: Owners;
}) {
  const navigate = useNavigate();
  const { search } = useLocation();
  const showTeams = useTeamsShown();
  const [place, setPlace] = useState<Location | null>(
    template ? { team_id: template.team_id, folder_id: template.folder_id } : location,
  );
  const organizationId = owners.team(place?.team_id)?.organization_id;
  const projects = useLoad(
    (s) =>
      organizationId
        ? api.get<Project[]>(`/projects?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const inventories = useLoad(
    (s) =>
      organizationId
        ? api.get<Named[]>(`/inventories?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const ees = useLoad(
    (s) =>
      organizationId
        ? api.get<ExecutionEnvironment[]>(
            `/execution-environments?organization=${organizationId}`,
            s,
          )
        : Promise.resolve([]),
    [organizationId],
  );
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const [form, setForm] = useState({
    name: template?.name ?? "",
    description: template?.description ?? "",
    project_id: template?.project_id ?? "",
    playbook: template?.playbook ?? "",
    branch: template?.branch ?? "",
    inventory_id: template?.inventory_id ?? "",
    credential_id: template?.credential_id ?? "",
    strict_scope: template?.strict_scope ?? false,
    allow_simultaneous: template?.allow_simultaneous ?? false,
    execution_environment_id: template?.execution_environment_id ?? "",
    limit: template?.limit ?? "all",
    extra_vars: varsText(template?.extra_vars),
    timeout: String(template?.timeout_seconds ?? 0),
    check_mode: template?.check_mode ?? false,
    diff_mode: template?.diff_mode ?? false,
    verbosity: String(template?.verbosity ?? 0),
    forks: String(template?.forks ?? 0),
    start_at_task: template?.start_at_task ?? "",
    force_handlers: template?.force_handlers ?? false,
    become: template?.become ?? false,
  });
  const [jobTags, setJobTags] = useState<string[]>(splitTags(template?.job_tags ?? ""));
  const [skipTags, setSkipTags] = useState<string[]>(splitTags(template?.skip_tags ?? ""));
  const [delegates, setDelegates] = useState<string[]>(template?.delegate_hosts ?? []);
  const [vaultIds, setVaultIds] = useState<string[]>(template?.vault_credential_ids ?? []);
  const [appIds, setAppIds] = useState<string[]>(template?.application_credential_ids ?? []);
  const [prompts, setPrompts] = useState<Prompt[]>(template?.prompts ?? []);
  const [surveyDraft, setSurveyDraft] = useState<SurveyDraft>();
  const savedSurveySource = useMemo(() => templateSurveySource(template), [template]);
  const survey = surveyDraft ? surveyDraft.survey : template?.survey;
  const questionCount =
    survey?.pages.reduce((count, page) => count + page.questions.length, 0) ?? 0;
  const formPath = `${template ? `/templates/${template.id}/edit` : "/templates/new"}${search}`;
  const surveyEditor = useOutlet({
    name: form.name.trim(),
    source: surveyDraft ? (surveyDraft.payload.survey_source ?? "") : savedSurveySource,
    back: formPath,
    apply: setSurveyDraft,
  } satisfies DraftEditorContext);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const timeoutValid = validCount(form.timeout, MAX_TIMEOUT);
  const forksValid = validCount(form.forks, MAX_FORKS);

  const project = projects.data?.find((p) => p.id === form.project_id);
  // A branch of the template's own, if the project allows it (or to take away one it no longer allows).
  const branchField =
    project?.kind === "git" && (project.allow_branch_override || Boolean(form.branch));
  const branch = branchField ? form.branch.trim() : "";
  // The automation content of the project's branch, or of the template's own branch: the playbooks' names, and for
  // a branch of its own suggestions and a check (none before its first sync).
  const projectId = project?.kind === "git" ? project.id : null;
  const content = useLoad(
    (s) =>
      projectId
        ? api
            .get<ProjectContent>(
              `/projects/${projectId}/content${branch ? `?branch=${encodeURIComponent(branch)}` : ""}`,
              s,
            )
            .catch(() => null)
        : Promise.resolve(null),
    [projectId, branch],
  );
  const contentPaths = content.data?.playbooks.map((pb) => pb.path) ?? null;
  // The playbook's tags from the last sync of its branch (the project's, or the template's own).
  const tagSuggestions = playbookTags(content.data?.playbooks, form.playbook.trim());
  const playbookName = (path: string) =>
    content.data?.playbooks.find((pb) => pb.path === path)?.name;
  // A synced git project on its own branch offers its playbooks to choose; a local one, or another branch, takes a path.
  const synced = project?.kind === "git" && project.revision ? project.playbooks : null;
  const playbooks = branch ? null : synced;
  const suggestions = branch ? contentPaths : synced;
  const notInBranch =
    branch && content.data && form.playbook.trim() && !contentPaths!.includes(form.playbook.trim());

  const hosts = useLoad(
    (s) =>
      form.inventory_id
        ? api.get<Host[]>(`/inventories/${form.inventory_id}/hosts`, s).catch(() => [])
        : Promise.resolve([]),
    [form.inventory_id],
  );
  const groups = useLoad(
    (s) =>
      form.inventory_id
        ? api.get<Group[]>(`/inventories/${form.inventory_id}/groups`, s).catch(() => [])
        : Promise.resolve([]),
    [form.inventory_id],
  );
  const hostNames = new Set((hosts.data ?? []).map((h) => h.name));
  const groupNames = new Set((groups.data ?? []).map((g) => g.name));
  const delegateKind = (d: string) =>
    isHostPattern(d)
      ? "pattern"
      : hostNames.has(d)
        ? "host"
        : groupNames.has(d) || IMPLICIT_GROUPS.includes(d)
          ? "group"
          : hosts.data && groups.data
            ? "not in the inventory"
            : undefined;

  const extraVars = parseVars(form.extra_vars);
  const valid =
    !!place &&
    !!form.name.trim() &&
    !!form.project_id &&
    !!form.inventory_id &&
    !!form.playbook.trim() &&
    !!form.limit.trim() &&
    extraVars !== null &&
    timeoutValid &&
    forksValid;
  const back = template
    ? `/templates/${template.id}`
    : place
      ? placeUrl(place, showTeams)
      : "/templates";
  const formCrumb = {
    label: template ? "Edit" : "New template",
    to: surveyEditor ? formPath : undefined,
  };
  useBreadcrumb(
    [
      ...(template ? [{ label: template.name, to: back }] : []),
      formCrumb,
      ...(surveyEditor ? [{ label: "Edit survey" }] : []),
    ],
    template ? undefined : { label: "Templates", to: back },
  );

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: TemplateInput = {
      name: form.name.trim(),
      description: form.description.trim(),
      team_id: place!.team_id,
      folder_id: place!.folder_id,
      project_id: form.project_id,
      playbook: form.playbook.trim(),
      branch: branch || null,
      inventory_id: form.inventory_id,
      credential_id: form.credential_id || null,
      vault_credential_ids: vaultIds,
      application_credential_ids: appIds,
      strict_scope: form.strict_scope,
      allow_simultaneous: form.allow_simultaneous,
      execution_environment_id: form.execution_environment_id || null,
      limit: form.limit.trim(),
      prompts,
      delegate_hosts: delegates,
      extra_vars: extraVars!,
      timeout_seconds: Number(form.timeout),
      job_tags: joinTags(jobTags),
      skip_tags: joinTags(skipTags),
      check_mode: form.check_mode,
      diff_mode: form.diff_mode,
      verbosity: Number(form.verbosity),
      forks: Number(form.forks),
      start_at_task: form.start_at_task.trim(),
      force_handlers: form.force_handlers,
      become: form.become,
      ...surveyDraft?.payload,
    };
    setBusy(true);
    setError(null);
    try {
      const saved = template
        ? await api.patch<Template>(`/templates/${template.id}`, body)
        : await api.post<Template>("/templates", body);
      navigate(`/templates/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  if (surveyEditor) {
    return !template || can(template, "edit") ? (
      surveyEditor
    ) : (
      <PageSection>
        <Alert variant="danger" isInline title="You don’t have permission to edit this survey." />
      </PageSection>
    );
  }

  const loadError = projects.error ?? inventories.error ?? creds.error;
  // What hosts without a credential get when the template has none.
  const team = owners.team(place?.team_id);
  const org = owners.organizations.find((o) => o.id === organizationId);
  const defaultEe = environmentDefault(team, org, ees.data ?? undefined);
  const eeName = (id: string) => ees.data?.find((x) => x.id === id)?.name ?? "one you can't see";
  const eeId = form.execution_environment_id || defaultEe?.id;
  const usedEe = ees.data?.find((x) => x.id === eeId);
  const apps = (creds.data ?? []).filter((c) => ENVIRONMENT_KINDS.includes(c.kind));
  const appById = Object.fromEntries(apps.map((c) => [c.id, c]));
  const credName = (id: string) =>
    creds.data?.find((c) => c.id === id)?.name ?? "a credential not visible to you";
  const fallback = team?.default_credential_id
    ? { where: "team", name: credName(team.default_credential_id) }
    : org?.default_credential_id
      ? { where: "organization", name: credName(org.default_credential_id) }
      : null;
  const projectOptions = (projects.data ?? [])
    .filter((p) => (can(p, "use") && usableBy(p, place?.team_id)) || p.id === template?.project_id)
    .map((p) => ({ value: p.id, label: `${p.name} (${owners.ownerLabel(p)})` }));
  const inventoryOptions = (inventories.data ?? [])
    .filter(
      (i) => (can(i, "use") && usableBy(i, place?.team_id)) || i.id === template?.inventory_id,
    )
    .map((i) => ({ value: i.id, label: `${i.name} (${owners.ownerLabel(i)})` }));
  const eeOptions = [
    {
      value: "",
      label: defaultEe
        ? `Default: ${eeName(defaultEe.id)} (${FROM_LABELS[defaultEe.from]})`
        : "Default",
    },
    ...(ees.data ?? [])
      .filter(
        (x) =>
          (can(x, "use") && usableBy(x, place?.team_id)) ||
          x.id === template?.execution_environment_id,
      )
      .map((x) => ({ value: x.id, label: environmentLabel(x, owners) })),
  ];
  const playbookOptions =
    playbooks &&
    [
      ...playbooks,
      ...(form.playbook && !playbooks.includes(form.playbook) ? [form.playbook] : []),
    ].map((pb) => ({ value: pb, label: playbookName(pb) ? `${pb} – ${playbookName(pb)}` : pb }));
  const choose = (field: keyof typeof form) => (v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const scopeSet = form.strict_scope || delegates.length > 0;
  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="template">{template ? "Edit template" : "New template"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="template-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || loadError) && <Alert variant="danger" isInline title={error ?? loadError} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="t-name">
                <TextInput
                  id="t-name"
                  value={form.name}
                  onChange={set("name")}
                  isRequired
                  autoFocus={!template}
                  maxLength={127}
                />
              </FormGroup>
              <FormGroup
                label={showTeams || owners.teams.length > 1 ? "Team and folder" : "Folder"}
                isRequired
                fieldId="t-folder"
                labelHelp={
                  <FieldHelp label="Team and folder">
                    Who sees and launches it follows from there; projects, inventories and
                    credentials come from the team's organization.
                  </FieldHelp>
                }
              >
                <LocationSelect
                  id="t-folder"
                  folders={folders}
                  owners={owners}
                  value={place}
                  organizationId={
                    template ? owners.team(template.team_id)?.organization_id : undefined
                  }
                  onChange={(v) => {
                    // Another organization has other projects and inventories.
                    if (owners.team(v.team_id)?.organization_id !== organizationId) {
                      setForm((f) => ({ ...f, project_id: "", inventory_id: "" }));
                      setDelegates([]);
                    }
                    setPlace(v);
                  }}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="t-description" className="glodrik-form-wide">
                <TextArea
                  id="t-description"
                  value={form.description}
                  onChange={set("description")}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>

          <Section title="Job">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Project"
                isRequired
                fieldId="t-project"
                labelHelp={
                  <FieldHelp label="Project">The organization's projects you may use.</FieldHelp>
                }
              >
                <MenuSelect
                  id="t-project"
                  value={form.project_id}
                  onChange={choose("project_id")}
                  options={projectOptions}
                  filter={projectOptions.length > 10}
                  isDisabled={!place}
                  placeholder={place ? "Select a project" : "Choose the folder first"}
                />
              </FormGroup>
              <FormGroup
                label="Playbook"
                isRequired
                fieldId="t-playbook"
                labelHelp={
                  <FieldHelp label="Playbook">
                    {playbookOptions
                      ? "From the project's last sync."
                      : branch
                        ? "A path in the template's branch; suggestions from its last sync."
                        : "A path inside the project."}
                  </FieldHelp>
                }
              >
                {playbookOptions ? (
                  <MenuSelect
                    id="t-playbook"
                    value={form.playbook}
                    onChange={choose("playbook")}
                    options={playbookOptions}
                    filter={playbookOptions.length > 10}
                    placeholder="Select a playbook"
                  />
                ) : (
                  <>
                    <TextInput
                      id="t-playbook"
                      value={form.playbook}
                      onChange={set("playbook")}
                      isRequired
                      className="glodrik-mono"
                      list={suggestions ? "t-playbooks" : undefined}
                      validated={notInBranch ? "warning" : "default"}
                    />
                    {suggestions && (
                      <datalist id="t-playbooks">
                        {suggestions.map((pb) => (
                          <option key={pb} value={pb} label={playbookName(pb) ?? undefined} />
                        ))}
                      </datalist>
                    )}
                  </>
                )}
                {notInBranch && content.data ? (
                  <Helper variant="warning">
                    Not in branch {branch} as of its last sync ({formatTime(content.data.synced_at)}
                    ): a launch fails unless the playbook is there by then.
                  </Helper>
                ) : project?.kind === "git" && !project.revision ? (
                  <Helper>Sync the project to choose from its playbooks.</Helper>
                ) : branch && !content.data ? (
                  <Helper>Not synced yet: the path is checked when a launch syncs it.</Helper>
                ) : null}
              </FormGroup>
              {branchField && (
                <FormGroup
                  labelInfo={
                    <PromptCheckbox
                      prompt="branch"
                      prompts={prompts}
                      onChange={setPrompts}
                      isDisabled={!project?.allow_branch_override}
                    />
                  }
                  label="Branch, tag or commit"
                  fieldId="t-branch"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Branch, tag or commit">
                      Optional: every launch syncs it first and runs the commit fetched. Empty: the
                      project's{project ? `, ${branchLabel(project)}` : ""}.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="t-branch"
                    value={form.branch}
                    onChange={set("branch")}
                    className="glodrik-mono"
                    validated={project?.allow_branch_override || !form.branch ? "default" : "error"}
                  />
                  {!project?.allow_branch_override && (
                    <Helper variant="warning">
                      The project no longer allows a branch per template: clear this field.
                    </Helper>
                  )}
                </FormGroup>
              )}
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="inventory" prompts={prompts} onChange={setPrompts} />
                }
                label="Inventory"
                isRequired
                fieldId="t-inventory"
                labelHelp={
                  <FieldHelp label="Inventory">
                    The organization's inventories you may use.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="t-inventory"
                  value={form.inventory_id}
                  onChange={choose("inventory_id")}
                  options={inventoryOptions}
                  filter={inventoryOptions.length > 10}
                  isDisabled={!place}
                  placeholder={place ? "Select an inventory" : "Choose the folder first"}
                />
              </FormGroup>
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="limit" prompts={prompts} onChange={setPrompts} />
                }
                label="Limit"
                isRequired
                fieldId="t-limit"
                labelHelp={
                  <FieldHelp label="Limit">
                    Hosts or groups as Ansible's --limit takes them, such as webservers:!web3; all
                    for every host of the inventory.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="t-limit"
                  value={form.limit}
                  onChange={set("limit")}
                  className="glodrik-mono"
                  isRequired
                />
              </FormGroup>
              <div className="glodrik-form-wide glodrik-form-mores">
                <MoreOptions
                  title="Scope"
                  set={scopeSet}
                  summary={
                    scopeSet
                      ? [
                          form.strict_scope ? "Strict" : "On demand",
                          delegates.length ? `Delegate hosts: ${delegates.join(", ")}` : "",
                        ]
                          .filter(Boolean)
                          .join(" · ")
                      : "Strict scope · Delegate hosts"
                  }
                >
                  <div className="glodrik-form-stack">
                    <HelpCheckbox
                      id="t-strict"
                      label="Strict scope"
                      isChecked={form.strict_scope}
                      onChange={(_e, on) => setForm((f) => ({ ...f, strict_scope: on }))}
                      help="Only the hosts the plays match after the limit and the delegate hosts get a connection; no hosts added at run time. Off: jobs reach every host of the inventory and hosts the playbook adds with add_host, connecting when first used."
                    />
                    <PickList
                      id="t-delegate"
                      label="Delegate hosts"
                      columns={["Host, group or pattern", "Kind"]}
                      items={delegates.map((d) => ({ id: d, label: d, detail: delegateKind(d) }))}
                      options={[
                        ...(hosts.data ?? [])
                          .filter((h) => !delegates.includes(h.name))
                          .map((h) => ({ id: h.name, label: h.name })),
                        ...(groups.data ?? [])
                          .filter((g) => !delegates.includes(g.name))
                          .map((g) => ({ id: g.name, label: `group ${g.name}` })),
                      ]}
                      custom={{ label: "Or a host pattern", check: checkHostPattern }}
                      onAdd={(v) => setDelegates((xs) => [...xs, v])}
                      onRemove={(v) => setDelegates((xs) => xs.filter((x) => x !== v))}
                      disabled={!form.inventory_id}
                      help={
                        <>
                          Hosts the playbook delegates to without its plays targeting them: names,
                          groups or Ansible patterns (web*, ~^db\d+$, backend:&amp;dc1, !old), read
                          together like a play's hosts and without the limit.{" "}
                          {form.strict_scope
                            ? "With strict scope only these and the targeted hosts get a connection."
                            : "Without strict scope, optional: their connections open at the start instead of when first used."}
                        </>
                      }
                    />
                  </div>
                </MoreOptions>
              </div>
              <FormGroup
                labelInfo={
                  <PromptCheckbox
                    prompt="execution_environment"
                    prompts={prompts}
                    onChange={setPrompts}
                  />
                }
                label="Execution environment"
                fieldId="t-ee"
                labelHelp={
                  <FieldHelp label="Execution environment">
                    The image the playbook runs in, with Ansible and the collections it needs: the
                    organization's <Link to="/environments">execution environments</Link> you may
                    use. With the default, the template follows its team's, else the organization's,
                    when that changes.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="t-ee"
                  value={form.execution_environment_id}
                  onChange={choose("execution_environment_id")}
                  options={eeOptions}
                  filter={eeOptions.length > 10}
                  isDisabled={!place}
                />
                {usedEe?.missing.length ? (
                  <Helper variant="warning">It lacks {usedEe.missing.join(", ")}.</Helper>
                ) : null}
              </FormGroup>
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="timeout" prompts={prompts} onChange={setPrompts} />
                }
                label="Timeout"
                fieldId="t-timeout"
                labelHelp={
                  <FieldHelp label="Timeout">
                    A job running longer is stopped and fails; at most a week. 0: no time limit.
                  </FieldHelp>
                }
              >
                <Seconds
                  id="t-timeout"
                  value={form.timeout}
                  onChange={(v) => setForm((f) => ({ ...f, timeout: v }))}
                  valid={timeoutValid}
                />
              </FormGroup>
              <div className="glodrik-form-wide">
                <HelpCheckbox
                  id="t-simultaneous"
                  label="Allow simultaneous jobs"
                  isChecked={form.allow_simultaneous}
                  onChange={(_e, on) => setForm((f) => ({ ...f, allow_simultaneous: on }))}
                  help="Jobs of this template may run at the same time, such as for different hosts. Off: a job waits until the one before it is done."
                />
              </div>
            </div>
          </Section>

          <Section title="Run options">
            <div className="glodrik-form-grid">
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="check_mode" prompts={prompts} onChange={setPrompts} />
                }
                label={RUN_OPTION_LABELS.check_mode}
                fieldId="t-job-type"
                labelHelp={
                  <FieldHelp label="Job type">
                    Run changes the hosts. Check runs the playbook without changing them and reports
                    what it would change, as --check; tasks that don't support check mode are
                    skipped.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="t-job-type"
                  value={jobType(form.check_mode)}
                  onChange={(x) => setForm((f) => ({ ...f, check_mode: x === "check" }))}
                  options={JOB_TYPES}
                />
              </FormGroup>
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="verbosity" prompts={prompts} onChange={setPrompts} />
                }
                label={RUN_OPTION_LABELS.verbosity}
                fieldId="t-verbosity"
                labelHelp={
                  <FieldHelp label="Verbosity">
                    How much the output shows, as -v to -vvvvv. Connection debugging shows each
                    connection's details, masked like the rest.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="t-verbosity"
                  value={form.verbosity}
                  onChange={choose("verbosity")}
                  options={VERBOSITY_LABELS.map((label, n) => ({ value: String(n), label }))}
                />
              </FormGroup>
              <div>
                <TagsPick
                  labelInfo={
                    <PromptCheckbox prompt="job_tags" prompts={prompts} onChange={setPrompts} />
                  }
                  id="t-tags"
                  label={RUN_OPTION_LABELS.job_tags}
                  value={jobTags}
                  suggestions={tagSuggestions}
                  onChange={setJobTags}
                  help="Only tasks with one of these tags run, as with ansible-playbook --tags. None: every task. The playbook's tags come from the project's last sync."
                />
              </div>
              <div>
                <TagsPick
                  labelInfo={
                    <PromptCheckbox prompt="skip_tags" prompts={prompts} onChange={setPrompts} />
                  }
                  id="t-skip-tags"
                  label={RUN_OPTION_LABELS.skip_tags}
                  value={skipTags}
                  suggestions={tagSuggestions}
                  onChange={setSkipTags}
                  help="Tasks with one of these tags don't run, as with --skip-tags."
                />
              </div>
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="forks" prompts={prompts} onChange={setPrompts} />
                }
                label={RUN_OPTION_LABELS.forks}
                fieldId="t-forks"
                labelHelp={
                  <FieldHelp label="Forks">
                    How many hosts Ansible works on at the same time. 0: the project's ansible.cfg,
                    else 5. At most 1000.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="t-forks"
                  value={form.forks}
                  onChange={set("forks")}
                  validated={forksValid ? "default" : "error"}
                  inputMode="numeric"
                />
                {!forksValid && <Helper variant="error">A number from 0 to 1000.</Helper>}
              </FormGroup>
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="start_at_task" prompts={prompts} onChange={setPrompts} />
                }
                label={RUN_OPTION_LABELS.start_at_task}
                fieldId="t-start-at-task"
                labelHelp={
                  <FieldHelp label="Start at task">
                    The name of the task to start at, as the output shows it; the tasks before it
                    are left out. Empty: from the first task.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="t-start-at-task"
                  value={form.start_at_task}
                  onChange={set("start_at_task")}
                  className="glodrik-mono"
                  maxLength={1024}
                />
              </FormGroup>
              <div className="glodrik-form-checks" role="group" aria-label="Run option flags">
                <div className="glodrik-check-prompt">
                  <HelpCheckbox
                    id="t-diff_mode"
                    label={RUN_OPTION_LABELS.diff_mode}
                    isChecked={form.diff_mode}
                    onChange={(_e, on) => setForm((f) => ({ ...f, diff_mode: on }))}
                    help="Shows the changes to files and templates in the output, as --diff, masked like the rest of it."
                  />
                  <PromptCheckbox prompt="diff_mode" prompts={prompts} onChange={setPrompts} />
                </div>
                {(
                  [
                    [
                      "force_handlers",
                      "Notified handlers run even if a task fails on the host, as --force-handlers.",
                    ],
                    [
                      "become",
                      "Every play runs with become, as --become; the become password comes from the host's credential.",
                    ],
                  ] as const
                ).map(([flag, help]) => (
                  <HelpCheckbox
                    key={flag}
                    id={`t-${flag}`}
                    label={RUN_OPTION_LABELS[flag]}
                    isChecked={form[flag]}
                    onChange={(_e, on) => setForm((f) => ({ ...f, [flag]: on }))}
                    help={help}
                  />
                ))}
              </div>
            </div>
          </Section>

          <Section title="Credentials">
            <div className="glodrik-form-grid">
              <FormGroup
                labelInfo={
                  <PromptCheckbox prompt="credential" prompts={prompts} onChange={setPrompts} />
                }
                label="Machine"
                fieldId="t-credential"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Machine credential">
                    For hosts without a credential of their own or from their groups; it doesn't win
                    over those. Jobs reach hosts with the credentials and gateways set on the hosts
                    and groups in the inventory, so ansible_user, passwords and SSH arguments aren't
                    variables here.
                  </FieldHelp>
                }
              >
                <MachineCredentialSelect
                  id="t-credential"
                  creds={creds.data}
                  value={form.credential_id}
                  current={template?.credential_id}
                  onChange={(v) => setForm((f) => ({ ...f, credential_id: v }))}
                  owners={owners}
                  owner={place?.team_id}
                  none={fallback ? `None: the ${fallback.where} default, ${fallback.name}` : "None"}
                  isDisabled={!place}
                />
              </FormGroup>
              <div className="glodrik-form-wide">
                <VaultCredentialsPick
                  labelInfo={
                    <PromptCheckbox
                      prompt="vault_credentials"
                      prompts={prompts}
                      onChange={setPrompts}
                    />
                  }
                  id="t-vault"
                  creds={creds.data}
                  value={vaultIds}
                  onChange={setVaultIds}
                  owners={owners}
                  ownerTeam={place?.team_id}
                  disabled={!place}
                  defaults={vaultDefaults(team, org)}
                  help="Ansible Vault passwords for the project's encrypted variables and files, one per vault ID. What they decrypt is masked in the job's output."
                />
              </div>
              <div className="glodrik-form-wide">
                <PickList
                  labelInfo={
                    <PromptCheckbox
                      prompt="application_credentials"
                      prompts={prompts}
                      onChange={setPrompts}
                    />
                  }
                  id="t-application"
                  label="Application credentials"
                  columns={["Credential", "Type"]}
                  items={appIds.map((id) => {
                    const c = appById[id];
                    return {
                      id,
                      label: c ? `${c.name} (${owners.ownerLabel(c)})` : "not visible to you",
                      detail: c ? CREDENTIAL_KINDS[c.kind] : undefined,
                      icon: c && <CredentialIcon kind={c.kind} />,
                    };
                  })}
                  options={apps
                    .filter((c) => !appIds.includes(c.id) && can(c, "use"))
                    .map((c) => ({
                      id: c.id,
                      label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]} (${owners.ownerLabel(c)})`,
                      icon: <CredentialIcon kind={c.kind} />,
                      unavailable: owners.whyNot(c, place?.team_id),
                    }))}
                  onAdd={(v) => setAppIds((xs) => [...xs, v])}
                  onRemove={(v) => setAppIds((xs) => xs.filter((x) => x !== v))}
                  disabled={!place}
                  help="Logins for the applications the playbook calls, such as NetBox, Satellite or IPA: their variables and files are in the playbook's environment and masked in the job's output. Two credentials can't set the same variable."
                />
              </div>
            </div>
          </Section>

          <Section
            title="Extra variables"
            actions={<PromptCheckbox prompt="extra_vars" prompts={prompts} onChange={setPrompts} />}
          >
            <VarsField
              id="t-vars"
              label="Extra variables"
              value={form.extra_vars}
              onChange={(v) => setForm((f) => ({ ...f, extra_vars: v }))}
            />
          </Section>

          <Section title="Survey">
            <div className="glodrik-form-head">
              <span>
                {questionCount
                  ? `${questionCount} ${questionCount === 1 ? "question" : "questions"} at launch`
                  : "No questions at launch"}
              </span>
              <Button
                component={(props) => <Link {...props} to={{ pathname: "survey", search }} />}
                variant="secondary"
                icon={<PencilAltIcon />}
              >
                Edit survey
              </Button>
            </div>
          </Section>

          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {template ? "Save changes" : "Create template"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
