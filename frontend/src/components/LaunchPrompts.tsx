// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Prompt on launch: the template form's "Prompt on launch" checkboxes, and the fields a launch (or a schedule) fills
 * for the template's prompts, starting from the template's settings. The API refuses anything a template doesn't
 * prompt for and an empty limit. */

import { Button, Checkbox, FormGroup, TextInput, Tooltip } from "@patternfly/react-core";
import CommentIcon from "@patternfly/react-icons/dist/esm/icons/comment-icon";
import OutlinedCommentIcon from "@patternfly/react-icons/dist/esm/icons/outlined-comment-icon";
import {
  api,
  type Capability,
  CREDENTIAL_KINDS,
  type Credential,
  can,
  type ExecutionEnvironment,
  type LaunchChoices,
  type Named,
  type ProjectContent,
  type Prompt,
  type RunOptions,
  type Template,
  usableBy,
} from "../api";
import { credentialDefault, ENVIRONMENT_KINDS, vaultDefaults } from "../credentials";
import { environmentLabel, environmentOption } from "../environments";
import { useOwners } from "../owners";
import {
  checkTag,
  JOB_TYPES,
  jobType,
  jobTypeLabel,
  joinTags,
  playbookTags,
  RUN_OPTION_LABELS,
  splitTags,
  VERBOSITY_LABELS,
} from "../runOptions";
import { CredentialIcon } from "./CredentialIcon";
import { Row, SettingStatus } from "./DetailCard";
import { FieldHelp, Helper, MenuSelect, Seconds } from "./FormCard";
import { formatSeconds } from "./format";
import { MachineCredentialSelect } from "./MachineCredentialSelect";
import { PickList } from "./PickList";
import { TagInput } from "./TagInput";
import { useLoad } from "./useLoad";
import { parseVars, VarsField, VarsView, varsText } from "./VarsField";
import { VaultCredentialsPick } from "./VaultCredentialsPick";

export const PROMPT_LABELS: Record<Prompt, string> = {
  inventory: "Inventory",
  credential: "Machine credential",
  vault_credentials: "Vault credentials",
  application_credentials: "Application credentials",
  execution_environment: "Execution environment",
  branch: "Branch",
  limit: "Limit",
  extra_vars: "Extra variables",
  timeout: "Timeout",
  check_mode: RUN_OPTION_LABELS.check_mode,
  job_tags: RUN_OPTION_LABELS.job_tags,
  skip_tags: RUN_OPTION_LABELS.skip_tags,
  diff_mode: RUN_OPTION_LABELS.diff_mode,
  verbosity: RUN_OPTION_LABELS.verbosity,
  forks: RUN_OPTION_LABELS.forks,
  start_at_task: RUN_OPTION_LABELS.start_at_task,
};

/** A job may run a week at most, with up to 1000 forks (the API's limits). */
export const MAX_TIMEOUT = 604800;
export const MAX_FORKS = 1000;

/** Whether a typed timeout or forks count is a whole number the API takes. */
export const validCount = (v: string, max: number) => /^\d+$/.test(v) && Number(v) <= max;

/** The template form's "Prompt on launch" of a field: a button with a speech bubble beside the field, outlined while
 * the template's value is fixed, filled while a launch may choose another (aria-pressed, so not by colour alone). */
export function PromptToggle({
  prompt,
  prompts,
  onChange,
  isDisabled,
}: {
  prompt: Prompt;
  prompts: Prompt[];
  onChange: (prompts: Prompt[]) => void;
  isDisabled?: boolean;
}) {
  const on = prompts.includes(prompt);
  return (
    <Tooltip content={on ? "Prompt on launch: on" : "Prompt on launch: off"}>
      <Button
        id={`t-prompt-${prompt}`}
        variant="control"
        className={on ? "glodrik-prompt-toggle glodrik-prompt-on" : "glodrik-prompt-toggle"}
        aria-label={`${PROMPT_LABELS[prompt]}: prompt on launch`}
        aria-pressed={on}
        isAriaDisabled={isDisabled}
        icon={on ? <CommentIcon /> : <OutlinedCommentIcon />}
        onClick={() => onChange(on ? prompts.filter((p) => p !== prompt) : [...prompts, prompt])}
      />
    </Tooltip>
  );
}

/** A field with its PromptToggle at the right, at the height of the field (helper texts stay under the field). */
export function PromptField({
  children,
  ...toggle
}: {
  children: React.ReactNode;
  prompt: Prompt;
  prompts: Prompt[];
  onChange: (prompts: Prompt[]) => void;
  isDisabled?: boolean;
}) {
  return (
    <div className="glodrik-prompt-field">
      <div className="glodrik-prompt-field-main">{children}</div>
      <PromptToggle {...toggle} />
    </div>
  );
}

/** How many prompts a template has, with the filled speech bubble; selected, the form outlines the prompted fields. */
export function PromptCount({
  count,
  shown,
  onToggle,
}: {
  count: number;
  shown: boolean;
  onToggle: () => void;
}) {
  const text = `${count} ${count === 1 ? "prompt" : "prompts"} on launch`;
  if (!count)
    return (
      <span className="glodrik-muted glodrik-prompt-count">
        <OutlinedCommentIcon /> No prompts on launch
      </span>
    );
  return (
    <Button
      variant="secondary"
      className="glodrik-prompt-count"
      icon={<CommentIcon />}
      aria-pressed={shown}
      onClick={onToggle}
    >
      {text}
    </Button>
  );
}

/** What the fields hold: the template's settings until changed; extra variables are added to the template's. */
export interface PromptValues {
  inventory_id: string;
  credential_id: string;
  vault_credential_ids: string[];
  application_credential_ids: string[];
  execution_environment_id: string;
  branch: string;
  limit: string;
  extra_vars: string;
  /** Typed: seconds and forks as text until checked. */
  timeout: string;
  job_tags: string[];
  skip_tags: string[];
  check_mode: boolean;
  diff_mode: boolean;
  verbosity: number;
  forks: string;
  start_at_task: string;
}

/** The run options a launch may choose: force handlers and become are the template's alone. */
const OPTION_PROMPTS = (Object.keys(RUN_OPTION_LABELS) as (keyof RunOptions)[]).filter(
  (o): o is Prompt & keyof RunOptions => o in PROMPT_LABELS,
);

export function promptValues(
  t: Template,
  stored?: { choices: LaunchChoices; limit: string | null; extra_vars: Record<string, unknown> },
): PromptValues {
  const c = stored?.choices ?? {};
  return {
    inventory_id: c.inventory_id ?? t.inventory_id ?? "",
    credential_id: c.credential_id ?? t.credential_id ?? "",
    vault_credential_ids: c.vault_credential_ids ?? t.vault_credential_ids,
    application_credential_ids: c.application_credential_ids ?? t.application_credential_ids,
    execution_environment_id:
      c.execution_environment_id ?? t.effective_execution_environment_id ?? "",
    branch: c.branch ?? t.branch ?? "",
    limit: stored?.limit ?? t.limit,
    extra_vars: stored && Object.keys(stored.extra_vars).length ? varsText(stored.extra_vars) : "",
    timeout: String(c.timeout_seconds ?? t.timeout_seconds),
    job_tags: splitTags(c.job_tags ?? t.job_tags),
    skip_tags: splitTags(c.skip_tags ?? t.skip_tags),
    check_mode: c.check_mode ?? t.check_mode,
    diff_mode: c.diff_mode ?? t.diff_mode,
    verbosity: c.verbosity ?? t.verbosity,
    forks: String(c.forks ?? t.forks),
    start_at_task: c.start_at_task ?? t.start_at_task,
  };
}

/** What's wrong with the values, if anything: an empty limit or unreadable extra variables. */
export function promptProblem(t: Template, v: PromptValues): string | null {
  if (t.prompts.includes("inventory") && !v.inventory_id) return "Inventory: choose one.";
  if (t.prompts.includes("limit") && !v.limit.trim()) return 'Limit: "all" for every host.';
  if (t.prompts.includes("extra_vars") && parseVars(v.extra_vars) === null)
    return "Extra variables: not valid YAML or JSON.";
  if (t.prompts.includes("timeout") && !validCount(v.timeout, MAX_TIMEOUT))
    return "Timeout: seconds, at most a week.";
  if (t.prompts.includes("forks") && !validCount(v.forks, MAX_FORKS))
    return "Forks: a number up to 1000.";
  return null;
}

/** The launch's (or schedule's) body for the prompted fields; the template's own values change nothing. changed: only
 * what differs from the template's (a schedule's, which then follows the template's settings for the rest). */
export function promptBody(t: Template, v: PromptValues, changed = false) {
  const own = promptValues(t);
  const has = (p: Prompt, k?: keyof PromptValues) =>
    t.prompts.includes(p) && (!changed || !k || JSON.stringify(v[k]) !== JSON.stringify(own[k]));
  const choices: LaunchChoices = {
    ...(has("inventory", "inventory_id") && v.inventory_id ? { inventory_id: v.inventory_id } : {}),
    ...(has("credential", "credential_id") && v.credential_id
      ? { credential_id: v.credential_id }
      : {}),
    ...(has("vault_credentials", "vault_credential_ids")
      ? { vault_credential_ids: v.vault_credential_ids }
      : {}),
    ...(has("application_credentials", "application_credential_ids")
      ? { application_credential_ids: v.application_credential_ids }
      : {}),
    ...(has("execution_environment", "execution_environment_id") && v.execution_environment_id
      ? { execution_environment_id: v.execution_environment_id }
      : {}),
    ...(has("branch", "branch") && v.branch.trim() ? { branch: v.branch.trim() } : {}),
    ...(has("timeout", "timeout") ? { timeout_seconds: Number(v.timeout) } : {}),
    ...(has("job_tags", "job_tags") ? { job_tags: joinTags(v.job_tags) } : {}),
    ...(has("skip_tags", "skip_tags") ? { skip_tags: joinTags(v.skip_tags) } : {}),
    ...(has("check_mode", "check_mode") ? { check_mode: v.check_mode } : {}),
    ...(has("diff_mode", "diff_mode") ? { diff_mode: v.diff_mode } : {}),
    ...(has("verbosity", "verbosity") ? { verbosity: v.verbosity } : {}),
    ...(has("forks", "forks") ? { forks: Number(v.forks) } : {}),
    ...(has("start_at_task", "start_at_task") ? { start_at_task: v.start_at_task.trim() } : {}),
  };
  return {
    choices,
    limit: has("limit", "limit") ? v.limit.trim() : undefined,
    extra_vars: has("extra_vars") ? (parseVars(v.extra_vars) ?? {}) : {},
  };
}

/** The organization's objects the prompted fields offer. */
function useChoices(t: Template) {
  const owners = useOwners();
  const org = owners.team(t.team_id)?.organization_id;
  const has = (p: Prompt) => t.prompts.includes(p);
  const wantInventories = Boolean(org && has("inventory"));
  const wantEes = Boolean(org && has("execution_environment"));
  const wantCreds = Boolean(
    org && (has("credential") || has("vault_credentials") || has("application_credentials")),
  );
  const inventories = useLoad(
    (s) =>
      wantInventories
        ? api.get<Named[]>(`/inventories?organization=${org}`, s)
        : Promise.resolve([] as Named[]),
    [org, wantInventories],
  );
  const ees = useLoad(
    (s) =>
      wantEes
        ? api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org}`, s)
        : Promise.resolve([] as ExecutionEnvironment[]),
    [org, wantEes],
  );
  const creds = useLoad(
    (s) =>
      wantCreds
        ? api.get<Credential[]>(`/credentials?organization=${org}`, s)
        : Promise.resolve([] as Credential[]),
    [org, wantCreds],
  );
  // The tags to offer: those the last sync of the template's branch listed for its playbook.
  const wantTags = has("job_tags") || has("skip_tags");
  const content = useLoad(
    (s) =>
      wantTags
        ? api
            .get<ProjectContent>(
              `/projects/${t.project_id}/content${t.branch ? `?branch=${encodeURIComponent(t.branch)}` : ""}`,
              s,
            )
            .catch(() => null)
        : Promise.resolve(null),
    [t.project_id, t.branch, wantTags],
  );
  const tags = playbookTags(content.data?.playbooks, t.playbook);
  return { owners, org, inventories, ees, creds, tags };
}

export function PromptFields({
  template: t,
  value: v,
  onChange,
  idPrefix = "launch",
  hide,
}: {
  template: Template;
  value: PromptValues;
  onChange: (v: PromptValues) => void;
  idPrefix?: string;
  /** Prompts whose fields the caller shows otherwise (Run commands' several inventories). */
  hide?: Prompt[];
}) {
  const { owners, org, inventories, ees, creds, tags } = useChoices(t);
  const has = (p: Prompt) => t.prompts.includes(p) && !hide?.includes(p);
  const set = <K extends keyof PromptValues>(k: K, x: PromptValues[K]) =>
    onChange({ ...v, [k]: x });
  const usable = <T extends { id: string; team_id: string | null; access?: Capability[] }>(
    xs: T[],
    own: string | null,
  ) => xs.filter((x) => (can(x, "use") && usableBy(x, t.team_id)) || x.id === own);
  const team = owners.team(t.team_id);
  const organization = owners.organizations.find((o) => o.id === org);
  const apps = (creds.data ?? []).filter((c) => ENVIRONMENT_KINDS.includes(c.kind));
  const appById = Object.fromEntries(apps.map((c) => [c.id, c]));
  const id = (name: string) => `${idPrefix}-${name}`;
  const limitEmpty = has("limit") && !v.limit.trim();
  const fallback = credentialDefault(team, organization);
  const fallbackCred = fallback && creds.data?.find((c) => c.id === fallback.id);
  const credentialNone = fallback
    ? {
        label: fallbackCred?.name ?? "a credential not visible to you",
        badge: owners.inheritedTag(fallback.from, team?.id, org ?? ""),
      }
    : "None";
  return (
    <>
      {has("inventory") && (
        <FormGroup label="Inventory" isRequired fieldId={id("inventory")}>
          <MenuSelect
            id={id("inventory")}
            value={v.inventory_id}
            onChange={(x) => set("inventory_id", x)}
            options={usable(
              // Run commands: run on an inventory is enough (operators on their team's).
              (inventories.data ?? []).map((i) =>
                t.built_in && can(i, "run")
                  ? { ...i, access: [...(i.access ?? []), "use" as const] }
                  : i,
              ),
              t.inventory_id,
            ).map((i) => ({
              value: i.id,
              label: i.name,
              badge: owners.ownerTag(i),
            }))}
            filter={(inventories.data?.length ?? 0) > 10}
            placeholder="Select an inventory"
          />
        </FormGroup>
      )}
      {has("limit") && (
        <FormGroup label="Limit" isRequired fieldId={id("limit")}>
          <TextInput
            id={id("limit")}
            value={v.limit}
            onChange={(_e, x) => set("limit", x)}
            className="glodrik-mono"
            validated={limitEmpty ? "error" : "default"}
            isRequired
          />
          <Helper variant={limitEmpty ? "error" : undefined}>
            Hosts or groups as Ansible's --limit takes them; all for every host.
          </Helper>
        </FormGroup>
      )}
      {has("branch") && (
        <FormGroup label="Branch, tag or commit" fieldId={id("branch")}>
          <TextInput
            id={id("branch")}
            value={v.branch}
            onChange={(_e, x) => set("branch", x)}
            className="glodrik-mono"
          />
          <Helper>Synced first. Empty: the template's or the project's.</Helper>
        </FormGroup>
      )}
      {has("execution_environment") && (
        <FormGroup label="Execution environment" isRequired fieldId={id("ee")}>
          <MenuSelect
            id={id("ee")}
            value={v.execution_environment_id}
            onChange={(x) => set("execution_environment_id", x)}
            options={usable(ees.data ?? [], t.effective_execution_environment_id).map((x) =>
              environmentOption(x, owners),
            )}
            filter={(ees.data?.length ?? 0) > 10}
          />
        </FormGroup>
      )}
      {has("credential") && (
        <FormGroup label="Machine credential" fieldId={id("credential")}>
          <MachineCredentialSelect
            id={id("credential")}
            creds={creds.data}
            value={v.credential_id}
            current={t.credential_id}
            onChange={(x) => set("credential_id", x)}
            owners={owners}
            owner={t.team_id}
            none={t.credential_id ? undefined : credentialNone}
          />
        </FormGroup>
      )}
      {has("vault_credentials") && (
        <div className="glodrik-form-wide">
          <VaultCredentialsPick
            id={id("vault")}
            creds={creds.data}
            value={v.vault_credential_ids}
            onChange={(x) => set("vault_credential_ids", x)}
            owners={owners}
            ownerTeam={t.team_id}
            defaults={vaultDefaults(team, organization)}
            help="Ansible Vault passwords, one per vault ID."
          />
        </div>
      )}
      {has("application_credentials") && (
        <div className="glodrik-form-wide">
          <PickList
            id={id("application")}
            label="Application credentials"
            columns={["Credential", "Type"]}
            items={v.application_credential_ids.map((cid) => {
              const c = appById[cid];
              return {
                id: cid,
                label: c ? c.name : "not visible to you",
                badge: c && owners.ownerTag(c),
                detail: c ? CREDENTIAL_KINDS[c.kind] : undefined,
                icon: c && <CredentialIcon kind={c.kind} />,
              };
            })}
            options={apps
              .filter((c) => !v.application_credential_ids.includes(c.id) && can(c, "use"))
              .map((c) => ({
                id: c.id,
                label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]}`,
                badge: owners.ownerTag(c),
                icon: <CredentialIcon kind={c.kind} />,
                unavailable: owners.whyNot(c, t.team_id),
              }))}
            onAdd={(x) => set("application_credential_ids", [...v.application_credential_ids, x])}
            onRemove={(x) =>
              set(
                "application_credential_ids",
                v.application_credential_ids.filter((y) => y !== x),
              )
            }
            help="Their variables and files are in the playbook's environment."
          />
        </div>
      )}
      {has("extra_vars") && (
        <FormGroup label="Extra variables" fieldId={id("vars")} className="glodrik-form-wide">
          <VarsField
            id={id("vars")}
            label="Extra variables"
            value={v.extra_vars}
            onChange={(x) => set("extra_vars", x)}
            rows={4}
            help="Over the template's extra variables."
          />
          {Object.keys(t.extra_vars).length > 0 && (
            <>
              <Helper>The template's:</Helper>
              <VarsView vars={t.extra_vars} />
            </>
          )}
        </FormGroup>
      )}
      {has("timeout") && (
        <FormGroup
          label="Timeout"
          fieldId={id("timeout")}
          labelHelp={<FieldHelp label="Timeout">0: no time limit; at most a week.</FieldHelp>}
        >
          <Seconds
            id={id("timeout")}
            value={v.timeout}
            onChange={(x) => set("timeout", x)}
            valid={validCount(v.timeout, MAX_TIMEOUT)}
          />
        </FormGroup>
      )}
      {has("check_mode") && (
        <FormGroup label={RUN_OPTION_LABELS.check_mode} fieldId={id("job-type")}>
          <MenuSelect
            id={id("job-type")}
            value={jobType(v.check_mode)}
            onChange={(x) => set("check_mode", x === "check")}
            options={JOB_TYPES}
          />
        </FormGroup>
      )}
      {has("job_tags") && (
        <FormGroup
          label={RUN_OPTION_LABELS.job_tags}
          fieldId={id("tags")}
          labelHelp={
            <FieldHelp label={RUN_OPTION_LABELS.job_tags}>
              Only tasks with one of these tags run. None: every task.
            </FieldHelp>
          }
        >
          <TagInput
            id={id("tags")}
            label={RUN_OPTION_LABELS.job_tags}
            value={v.job_tags}
            suggestions={tags}
            onChange={(x) => set("job_tags", x)}
            check={checkTag}
            placeholder="Every task"
          />
        </FormGroup>
      )}
      {has("skip_tags") && (
        <FormGroup
          label={RUN_OPTION_LABELS.skip_tags}
          fieldId={id("skip-tags")}
          labelHelp={
            <FieldHelp label={RUN_OPTION_LABELS.skip_tags}>
              Tasks with one of these tags don't run.
            </FieldHelp>
          }
        >
          <TagInput
            id={id("skip-tags")}
            label={RUN_OPTION_LABELS.skip_tags}
            value={v.skip_tags}
            suggestions={tags}
            onChange={(x) => set("skip_tags", x)}
            check={checkTag}
            placeholder="None"
          />
        </FormGroup>
      )}
      {has("verbosity") && (
        <FormGroup label={RUN_OPTION_LABELS.verbosity} fieldId={id("verbosity")}>
          <MenuSelect
            id={id("verbosity")}
            value={String(v.verbosity)}
            onChange={(x) => set("verbosity", Number(x))}
            options={VERBOSITY_LABELS.map((label, n) => ({ value: String(n), label }))}
          />
        </FormGroup>
      )}
      {has("forks") && (
        <FormGroup
          label={RUN_OPTION_LABELS.forks}
          fieldId={id("forks")}
          labelHelp={
            <FieldHelp label="Forks">0: the project's ansible.cfg, else 5; at most 1000.</FieldHelp>
          }
        >
          <TextInput
            id={id("forks")}
            value={v.forks}
            onChange={(_e, x) => set("forks", x)}
            validated={validCount(v.forks, MAX_FORKS) ? "default" : "error"}
            inputMode="numeric"
          />
        </FormGroup>
      )}
      {has("start_at_task") && (
        <FormGroup
          label={RUN_OPTION_LABELS.start_at_task}
          fieldId={id("start-at-task")}
          labelHelp={<FieldHelp label="Start at task">Empty: from the first task.</FieldHelp>}
        >
          <TextInput
            id={id("start-at-task")}
            value={v.start_at_task}
            onChange={(_e, x) => set("start_at_task", x)}
            className="glodrik-mono"
          />
        </FormGroup>
      )}
      {has("diff_mode") && (
        <div className="glodrik-form-wide">
          <Checkbox
            id={id("diff_mode")}
            label={RUN_OPTION_LABELS.diff_mode}
            isChecked={v.diff_mode}
            onChange={(_e, on) => set("diff_mode", on)}
          />
        </div>
      )}
    </>
  );
}

/** A run option's value as the review shows it. */
function optionValue(o: keyof RunOptions, value: RunOptions[keyof RunOptions] | undefined) {
  if (o === "check_mode") return jobTypeLabel(Boolean(value));
  if (typeof value === "boolean") return <SettingStatus enabled={value} />;
  if (o === "verbosity") return VERBOSITY_LABELS[Number(value ?? 0)];
  if (o === "forks") return value ? String(value) : "Default";
  if (o === "job_tags" || o === "skip_tags")
    return value ? splitTags(String(value)).join(", ") : "None";
  return value ? <span className="glodrik-mono">{String(value)}</span> : "None";
}

/** The wizard's review of the prompted settings, by name. */
export function PromptReview({
  template: t,
  body,
  hide,
}: {
  template: Template;
  body: ReturnType<typeof promptBody>;
  hide?: Prompt[];
}) {
  const { owners, inventories, ees, creds } = useChoices(t);
  const has = (p: Prompt) => t.prompts.includes(p) && !hide?.includes(p);
  const c = body.choices;
  const credName = (id: string) => {
    const x = creds.data?.find((y) => y.id === id);
    return x ? owners.ownedLabel(x.name, x) : "a credential not visible to you";
  };
  const names = (ids: string[]) => (ids.length ? ids.map(credName).join(", ") : "None");
  const inventory = inventories.data?.find((i) => i.id === c.inventory_id);
  const ee = ees.data?.find((x) => x.id === c.execution_environment_id);
  return (
    <div className="pf-v6-u-mb-md">
      <dl className="glodrik-card-rows">
        {has("inventory") && (
          <Row term="Inventory">{inventory ? inventory.name : "Not visible to you"}</Row>
        )}
        {has("limit") && (
          <Row term="Limit">
            <span className="glodrik-mono">{body.limit}</span>
          </Row>
        )}
        {has("branch") && (
          <Row term="Branch">
            {c.branch ? <span className="glodrik-mono">{c.branch}</span> : "The template's"}
          </Row>
        )}
        {has("execution_environment") && (
          <Row term="Execution environment">
            {ee ? environmentLabel(ee, owners) : "Not visible to you"}
          </Row>
        )}
        {has("credential") && (
          <Row term="Machine credential">
            {c.credential_id ? credName(c.credential_id) : "None"}
          </Row>
        )}
        {has("vault_credentials") && (
          <Row term="Vault credentials">{names(c.vault_credential_ids ?? [])}</Row>
        )}
        {has("application_credentials") && (
          <Row term="Application credentials">{names(c.application_credential_ids ?? [])}</Row>
        )}
        {has("timeout") && (
          <Row term="Timeout">
            {c.timeout_seconds ? formatSeconds(c.timeout_seconds) : "No limit"}
          </Row>
        )}
        {OPTION_PROMPTS.filter((o) => has(o)).map((o) => (
          <Row key={o} term={RUN_OPTION_LABELS[o]}>
            {optionValue(o, c[o])}
          </Row>
        ))}
      </dl>
      {has("extra_vars") && Object.keys(body.extra_vars).length > 0 && (
        <>
          <Helper>Extra variables, over the template's:</Helper>
          <VarsView vars={body.extra_vars} />
        </>
      )}
    </div>
  );
}
