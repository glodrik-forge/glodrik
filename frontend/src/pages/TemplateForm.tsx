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
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  type AskedCredential,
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
  PromptCount,
  PromptField,
  PromptToggle,
  validCount,
} from "../components/LaunchPrompts";
import { MachineCredentialSelect } from "../components/MachineCredentialSelect";
import { PickList } from "../components/PickList";
import { LaunchWizard } from "../components/SurveyWizard";
import { TagInput } from "../components/TagInput";
import { useLoad } from "../components/useLoad";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { VaultCredentialsPick } from "../components/VaultCredentialsPick";
import { credentialDefault, ENVIRONMENT_KINDS, vaultDefaults } from "../credentials";
import { environmentDefault, environmentOption } from "../environments";
import { checkHostPattern, IMPLICIT_GROUPS, isHostPattern } from "../hostPatterns";
import { type Owners, useOwners } from "../owners";
import { branchLabel } from "../projects";
import { useTeamsShown } from "../teamsShown";
import { templateDraft } from "../templateDraft";
import { type Location, LocationSelect } from "./FolderModals";
import { placeUrl } from "./Template";
import "./project-form.css";
import { useBreadcrumb } from "../breadcrumb";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";
import {
  checkTag,
  JOB_TYPES,
  jobType,
  joinTags,
  playbookTags,
  RUN_OPTION_LABELS,
  splitTags,
  VERBOSITY_LABELS,
} from "../runOptions";
import { hostState } from "../sources";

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
    fact_cache: template?.fact_cache ?? true,
    webhook_enabled: template?.webhook_enabled ?? false,
    host_requests_enabled: template?.host_requests_enabled ?? false,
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
  const [promptsShown, setPromptsShown] = useState(false);
  const [preview, setPreview] = useState<Template | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const timeoutValid = validCount(form.timeout, MAX_TIMEOUT);
  const forksValid = validCount(form.forks, MAX_FORKS);

  const project = projects.data?.find((p) => p.id === form.project_id);
  // Run commands, Update Glodrik: the name, project, playbook and survey come with Glodrik, as do the prompts for
  // inventory and limit.
  const builtIn = Boolean(template?.built_in);
  // Update Glodrik: also its inventory (Glodrik's machines) and its prompts.
  const updates = template?.built_in === "update_glodrik";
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
  const disabledNames = new Set(
    (hosts.data ?? []).filter((h) => hostState(h) !== "on").map((h) => h.name),
  );
  const groupNames = new Set((groups.data ?? []).map((g) => g.name));
  const delegateKind = (d: string) =>
    isHostPattern(d)
      ? "pattern"
      : disabledNames.has(d)
        ? "disabled host"
        : hostNames.has(d)
          ? "host"
          : groupNames.has(d) || IMPLICIT_GROUPS.includes(d)
            ? "group"
            : hosts.data && groups.data
              ? "not in the inventory"
              : undefined;

  const extraVars = parseVars(form.extra_vars);
  // Without an inventory the launch chooses one; webhooks and host requests launch with the template's.
  const inventoryAtLaunch = prompts.includes("inventory");
  const needsInventory = form.webhook_enabled || form.host_requests_enabled;
  const valid =
    !!place &&
    !!form.name.trim() &&
    !!form.project_id &&
    (!!form.inventory_id || (inventoryAtLaunch && !needsInventory)) &&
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
  useBreadcrumb(
    [
      ...(template ? [{ label: template.name, to: back }] : []),
      { label: template ? "Edit" : "New template" },
    ],
    template ? undefined : { label: "Templates", to: back },
  );

  /** What's saved, and what the preview of the launch shows. */
  function input() {
    return {
      name: form.name.trim(),
      description: form.description.trim(),
      team_id: place!.team_id,
      folder_id: place!.folder_id,
      project_id: form.project_id,
      playbook: form.playbook.trim(),
      branch: branch || null,
      inventory_id: form.inventory_id || null,
      credential_id: form.credential_id || null,
      vault_credential_ids: vaultIds,
      application_credential_ids: appIds,
      strict_scope: form.strict_scope,
      allow_simultaneous: form.allow_simultaneous,
      fact_cache: form.fact_cache,
      webhook_enabled: form.webhook_enabled,
      host_requests_enabled: form.host_requests_enabled,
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
    } satisfies TemplateInput;
  }

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body = input();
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
  const fallback = credentialDefault(team, org);
  const inheritedTag = (from: "team" | "organization" | "built_in") =>
    owners.inheritedTag(from, team?.id, organizationId ?? "");
  const projectOptions = (projects.data ?? [])
    .filter(
      (p) =>
        (can(p, "use") && usableBy(p, place?.team_id) && p.kind !== "built_in") ||
        p.id === template?.project_id,
    )
    .map((p) => ({ value: p.id, label: p.name, badge: owners.ownerTag(p) }));
  const inventoryOptions = [
    ...(prompts.includes("inventory") ? [{ value: "", label: "None: chosen at launch" }] : []),
    ...(inventories.data ?? [])
      .filter(
        (i) => (can(i, "use") && usableBy(i, place?.team_id)) || i.id === template?.inventory_id,
      )
      .map((i) => ({ value: i.id, label: i.name, badge: owners.ownerTag(i) })),
  ];
  const eeOptions = [
    defaultEe
      ? { value: "", label: eeName(defaultEe.id), badge: inheritedTag(defaultEe.from) }
      : { value: "", label: "Default" },
    ...(ees.data ?? [])
      .filter(
        (x) =>
          (can(x, "use") && usableBy(x, place?.team_id)) ||
          x.id === template?.execution_environment_id,
      )
      .map((x) => environmentOption(x, owners)),
  ];
  const playbookOptions =
    playbooks &&
    [
      ...playbooks,
      ...(form.playbook && !playbooks.includes(form.playbook) ? [form.playbook] : []),
    ].map((pb) => ({ value: pb, label: playbookName(pb) ? `${pb} – ${playbookName(pb)}` : pb }));
  const choose = (field: keyof typeof form) => (v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="template">{template ? "Edit template" : "New template"}</KindTitle>
          <div className="glodrik-form-head-actions">
            <PromptCount
              count={prompts.length}
              shown={promptsShown}
              onToggle={() => setPromptsShown((x) => !x)}
            />
            <Button
              variant="secondary"
              isDisabled={!place || extraVars === null || !timeoutValid || !forksValid}
              onClick={() => setPreview(templateDraft(input(), eeId ?? null, template))}
            >
              Preview launch
            </Button>
          </div>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form
          id="template-form"
          onSubmit={save}
          className={`glodrik-form-main glodrik-form-narrow${promptsShown ? " glodrik-prompts-shown" : ""}`}
        >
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
                  isDisabled={builtIn}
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
                  teamId={builtIn ? template?.team_id : undefined}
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

          <Section title="Job configuration">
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
                  isDisabled={!place || builtIn}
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
                      isDisabled={builtIn}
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
              <FormGroup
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
                <PromptField
                  prompt="check_mode"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <MenuSelect
                    id="t-job-type"
                    value={jobType(form.check_mode)}
                    onChange={(x) => setForm((f) => ({ ...f, check_mode: x === "check" }))}
                    options={JOB_TYPES}
                  />
                </PromptField>
              </FormGroup>
              <FormGroup
                label={RUN_OPTION_LABELS.verbosity}
                fieldId="t-verbosity"
                labelHelp={
                  <FieldHelp label="Verbosity">
                    How much the output shows, as -v to -vvvvv. Connection debugging shows each
                    connection's details, masked like the rest.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="verbosity"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <MenuSelect
                    id="t-verbosity"
                    value={form.verbosity}
                    onChange={choose("verbosity")}
                    options={VERBOSITY_LABELS.map((label, n) => ({ value: String(n), label }))}
                  />
                </PromptField>
              </FormGroup>
              {branchField && (
                <FormGroup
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
                  <PromptField
                    prompt="branch"
                    prompts={prompts}
                    onChange={setPrompts}
                    isDisabled={!project?.allow_branch_override}
                  >
                    <TextInput
                      id="t-branch"
                      value={form.branch}
                      onChange={set("branch")}
                      className="glodrik-mono"
                      validated={
                        project?.allow_branch_override || !form.branch ? "default" : "error"
                      }
                    />
                  </PromptField>
                  {!project?.allow_branch_override && (
                    <Helper variant="warning">
                      The project no longer allows a branch per template: clear this field.
                    </Helper>
                  )}
                </FormGroup>
              )}
            </div>
          </Section>

          <Section title="Execution">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Inventory"
                isRequired={!inventoryAtLaunch}
                fieldId="t-inventory"
                labelHelp={
                  <FieldHelp label="Inventory">
                    The organization's inventories you may use. With its prompt on, it may be left
                    empty: each launch and schedule chooses one.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="inventory"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={builtIn}
                >
                  <MenuSelect
                    id="t-inventory"
                    value={form.inventory_id}
                    onChange={choose("inventory_id")}
                    options={inventoryOptions}
                    filter={inventoryOptions.length > 10}
                    isDisabled={!place || updates}
                    placeholder={place ? "Select an inventory" : "Choose the folder first"}
                  />
                </PromptField>
              </FormGroup>
              <FormGroup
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
                <PromptField
                  prompt="limit"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={builtIn}
                >
                  <TextInput
                    id="t-limit"
                    value={form.limit}
                    onChange={set("limit")}
                    className="glodrik-mono"
                    isRequired
                  />
                </PromptField>
              </FormGroup>
              <div className="glodrik-form-wide glodrik-form-mores">
                <MoreOptions
                  title="Scope"
                  options={[
                    { name: "Strict scope", value: form.strict_scope },
                    { name: "Delegate hosts", value: delegates.join(", ") },
                  ]}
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
                <PromptField
                  prompt="execution_environment"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <MenuSelect
                    id="t-ee"
                    value={form.execution_environment_id}
                    onChange={choose("execution_environment_id")}
                    options={eeOptions}
                    filter={eeOptions.length > 10}
                    isDisabled={!place}
                  />
                </PromptField>
                {usedEe?.missing.length ? (
                  <Helper variant="warning">It lacks {usedEe.missing.join(", ")}.</Helper>
                ) : null}
              </FormGroup>
              <FormGroup
                label="Timeout"
                fieldId="t-timeout"
                labelHelp={
                  <FieldHelp label="Timeout">
                    A job running longer is stopped and fails; at most a week. 0: no time limit.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="timeout"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <Seconds
                    id="t-timeout"
                    value={form.timeout}
                    onChange={(v) => setForm((f) => ({ ...f, timeout: v }))}
                    valid={timeoutValid}
                  />
                </PromptField>
              </FormGroup>
              <div className="glodrik-form-wide glodrik-form-checks glodrik-form-checks-row">
                <HelpCheckbox
                  id="t-simultaneous"
                  label="Allow simultaneous jobs"
                  isChecked={form.allow_simultaneous}
                  onChange={(_e, on) => setForm((f) => ({ ...f, allow_simultaneous: on }))}
                  help="Jobs of this template may run at the same time, such as for different hosts. Off: a job waits until the one before it is done."
                />
                <HelpCheckbox
                  id="t-fact-cache"
                  label="Fact cache"
                  isChecked={form.fact_cache}
                  onChange={(_e, on) => setForm((f) => ({ ...f, fact_cache: on }))}
                  help="Jobs get the facts that earlier jobs gathered, while they're newer than the time on the Settings page, and store what they gather; the host page shows them."
                />
                <HelpCheckbox
                  id="t-webhook"
                  label="Enable webhooks"
                  isChecked={form.webhook_enabled}
                  onChange={(_e, on) => setForm((f) => ({ ...f, webhook_enabled: on }))}
                  help="Another system or a git server launches it through a webhook, for the template's team; its secrets are on the Permissions tab."
                />
                <HelpCheckbox
                  id="t-host-requests"
                  label="Allow host requests"
                  isChecked={form.host_requests_enabled}
                  onChange={(_e, on) => setForm((f) => ({ ...f, host_requests_enabled: on }))}
                  help="A host of the inventory asks for a run of itself, such as a laptop that comes online, on the host request port; the job runs for the template's team on that host only. How hosts prove who they are is on the Permissions tab."
                />
              </div>
              {!form.inventory_id && needsInventory && (
                <div className="glodrik-form-wide">
                  <Helper variant="error">
                    Webhooks and host requests launch with the template's inventory: choose one.
                  </Helper>
                </div>
              )}
              {template && form.webhook_enabled && template.webhook_secret_count === 0 && (
                <div className="glodrik-form-wide">
                  <Helper variant="warning">
                    No webhook secret yet: calls are refused until one is made on the Permissions
                    tab.
                  </Helper>
                </div>
              )}
            </div>
          </Section>

          <Section title="Run options">
            <div className="glodrik-form-grid">
              <FormGroup
                label={RUN_OPTION_LABELS.job_tags}
                fieldId="t-tags"
                labelHelp={
                  <FieldHelp label={RUN_OPTION_LABELS.job_tags}>
                    Only tasks with one of these tags run, as with ansible-playbook --tags. The
                    playbook's tags come from the project's last sync; others can be typed.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="job_tags"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <TagInput
                    id="t-tags"
                    label={RUN_OPTION_LABELS.job_tags}
                    value={jobTags}
                    suggestions={tagSuggestions}
                    onChange={setJobTags}
                    check={checkTag}
                    placeholder="Every task"
                  />
                </PromptField>
              </FormGroup>
              <FormGroup
                label={RUN_OPTION_LABELS.skip_tags}
                fieldId="t-skip-tags"
                labelHelp={
                  <FieldHelp label={RUN_OPTION_LABELS.skip_tags}>
                    Tasks with one of these tags don't run, as with --skip-tags.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="skip_tags"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <TagInput
                    id="t-skip-tags"
                    label={RUN_OPTION_LABELS.skip_tags}
                    value={skipTags}
                    suggestions={tagSuggestions}
                    onChange={setSkipTags}
                    check={checkTag}
                    placeholder="None"
                  />
                </PromptField>
              </FormGroup>
              <FormGroup
                label={RUN_OPTION_LABELS.forks}
                fieldId="t-forks"
                labelHelp={
                  <FieldHelp label="Forks">
                    How many hosts Ansible works on at the same time. 0: the project's ansible.cfg,
                    else 5. At most 1000.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="forks"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <TextInput
                    id="t-forks"
                    value={form.forks}
                    onChange={set("forks")}
                    validated={forksValid ? "default" : "error"}
                    inputMode="numeric"
                  />
                </PromptField>
                {!forksValid && <Helper variant="error">A number from 0 to 1000.</Helper>}
              </FormGroup>
              <FormGroup
                label={RUN_OPTION_LABELS.start_at_task}
                fieldId="t-start-at-task"
                labelHelp={
                  <FieldHelp label="Start at task">
                    The name of the task to start at, as the output shows it; the tasks before it
                    are left out. Empty: from the first task.
                  </FieldHelp>
                }
              >
                <PromptField
                  prompt="start_at_task"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <TextInput
                    id="t-start-at-task"
                    value={form.start_at_task}
                    onChange={set("start_at_task")}
                    className="glodrik-mono"
                    maxLength={1024}
                  />
                </PromptField>
              </FormGroup>
              <div
                className="glodrik-form-wide glodrik-form-checks glodrik-form-checks-row"
                role="group"
                aria-label="Run option flags"
              >
                <div className="glodrik-check-prompt">
                  <HelpCheckbox
                    id="t-diff_mode"
                    label={RUN_OPTION_LABELS.diff_mode}
                    isChecked={form.diff_mode}
                    onChange={(_e, on) => setForm((f) => ({ ...f, diff_mode: on }))}
                    help="Shows the changes to files and templates in the output, as --diff, masked like the rest of it."
                  />
                  <PromptToggle prompt="diff_mode" prompts={prompts} onChange={setPrompts} />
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
                <PromptField
                  prompt="credential"
                  prompts={prompts}
                  onChange={setPrompts}
                  isDisabled={updates}
                >
                  <MachineCredentialSelect
                    id="t-credential"
                    creds={creds.data}
                    value={form.credential_id}
                    current={template?.credential_id}
                    onChange={(v) => setForm((f) => ({ ...f, credential_id: v }))}
                    owners={owners}
                    owner={place?.team_id}
                    none={
                      fallback
                        ? { label: credName(fallback.id), badge: inheritedTag(fallback.from) }
                        : "None"
                    }
                    isDisabled={!place}
                  />
                </PromptField>
              </FormGroup>
              <div className="glodrik-form-wide">
                <VaultCredentialsPick
                  beside={
                    <PromptToggle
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
                  beside={
                    <PromptToggle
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
                      label: c ? c.name : "not visible to you",
                      badge: c && owners.ownerTag(c),
                      detail: c ? CREDENTIAL_KINDS[c.kind] : undefined,
                      icon: c && <CredentialIcon kind={c.kind} />,
                    };
                  })}
                  options={apps
                    .filter((c) => !appIds.includes(c.id) && can(c, "use"))
                    .map((c) => ({
                      id: c.id,
                      label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]}`,
                      badge: owners.ownerTag(c),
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

          <Section title="Extra variables">
            <PromptField
              prompt="extra_vars"
              prompts={prompts}
              onChange={setPrompts}
              isDisabled={updates}
            >
              <VarsField
                id="t-vars"
                label="Extra variables"
                value={form.extra_vars}
                onChange={(v) => setForm((f) => ({ ...f, extra_vars: v }))}
              />
            </PromptField>
          </Section>

          <div className="glodrik-form-actions">
            <span className="glodrik-form-actions-start glodrik-muted">
              <span className="glodrik-required">*</span> Required
            </span>
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {template ? "Save changes" : "Create template"}
            </Button>
          </div>
        </Form>
      </PageSection>
      {preview && (
        <LaunchWizard
          template={preview}
          title={preview.name || "new template"}
          onClose={() => setPreview(null)}
          ask={(choices, s) => {
            const inventory = choices.inventory_id ?? preview.inventory_id;
            return inventory
              ? api.post<AskedCredential[]>(
                  "/templates/asked-credentials",
                  {
                    template_id: template?.id ?? null,
                    team_id: preview.team_id,
                    folder_id: preview.folder_id,
                    inventory_id: inventory,
                    credential_id: choices.credential_id ?? preview.credential_id,
                  },
                  s,
                )
              : Promise.resolve([]);
          }}
        />
      )}
    </>
  );
}
