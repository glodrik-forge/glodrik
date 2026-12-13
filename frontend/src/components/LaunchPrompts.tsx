// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Prompt on launch: the template form's "Prompt on launch" checkboxes, and the fields a launch (or a schedule) fills
 * for the template's prompts, starting from the template's settings. The API refuses anything a template doesn't
 * prompt for and an empty limit. */

import { Checkbox, FormGroup, TextInput } from "@patternfly/react-core";
import {
  api,
  type Capability,
  CREDENTIAL_KINDS,
  type Credential,
  can,
  type ExecutionEnvironment,
  type LaunchChoices,
  type Named,
  type Prompt,
  type Template,
  usableBy,
} from "../api";
import { ENVIRONMENT_KINDS, vaultDefaults } from "../credentials";
import { environmentLabel } from "../environments";
import { useOwners } from "../owners";
import { CredentialIcon } from "./CredentialIcon";
import { Row } from "./DetailCard";
import { Helper, MenuSelect } from "./FormCard";
import { MachineCredentialSelect } from "./MachineCredentialSelect";
import { PickList } from "./PickList";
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
};

/** The template form's checkbox under a field: a launch may choose another value. */
export function PromptCheckbox({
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
  return (
    <Checkbox
      id={`t-prompt-${prompt}`}
      label="Prompt on launch"
      aria-label={`${PROMPT_LABELS[prompt]}: prompt on launch`}
      isChecked={prompts.includes(prompt)}
      isDisabled={isDisabled}
      onChange={(_e, on) =>
        onChange(on ? [...prompts, prompt] : prompts.filter((p) => p !== prompt))
      }
      className="glodrik-prompt-check"
    />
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
}

export function promptValues(
  t: Template,
  stored?: { choices: LaunchChoices; limit: string | null; extra_vars: Record<string, unknown> },
): PromptValues {
  const c = stored?.choices ?? {};
  return {
    inventory_id: c.inventory_id ?? t.inventory_id,
    credential_id: c.credential_id ?? t.credential_id ?? "",
    vault_credential_ids: c.vault_credential_ids ?? t.vault_credential_ids,
    application_credential_ids: c.application_credential_ids ?? t.application_credential_ids,
    execution_environment_id:
      c.execution_environment_id ?? t.effective_execution_environment_id ?? "",
    branch: c.branch ?? t.branch ?? "",
    limit: stored?.limit ?? t.limit,
    extra_vars: stored && Object.keys(stored.extra_vars).length ? varsText(stored.extra_vars) : "",
  };
}

/** What's wrong with the values, if anything: an empty limit or unreadable extra variables. */
export function promptProblem(t: Template, v: PromptValues): string | null {
  if (t.prompts.includes("limit") && !v.limit.trim()) return 'Limit: "all" for every host.';
  if (t.prompts.includes("extra_vars") && parseVars(v.extra_vars) === null)
    return "Extra variables: not valid YAML or JSON.";
  return null;
}

/** The launch's (or schedule's) body for the prompted fields; the template's own values change nothing. changed: only
 * what differs from the template's (a schedule's, which then follows the template's settings for the rest). */
export function promptBody(t: Template, v: PromptValues, changed = false) {
  const own = promptValues(t);
  const has = (p: Prompt, k?: keyof PromptValues) =>
    t.prompts.includes(p) && (!changed || !k || JSON.stringify(v[k]) !== JSON.stringify(own[k]));
  const choices: LaunchChoices = {
    ...(has("inventory", "inventory_id") ? { inventory_id: v.inventory_id } : {}),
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
  return { owners, org, inventories, ees, creds };
}

export function PromptFields({
  template: t,
  value: v,
  onChange,
  idPrefix = "launch",
}: {
  template: Template;
  value: PromptValues;
  onChange: (v: PromptValues) => void;
  idPrefix?: string;
}) {
  const { owners, org, inventories, ees, creds } = useChoices(t);
  const has = (p: Prompt) => t.prompts.includes(p);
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
  return (
    <>
      {has("inventory") && (
        <FormGroup label="Inventory" isRequired fieldId={id("inventory")}>
          <MenuSelect
            id={id("inventory")}
            value={v.inventory_id}
            onChange={(x) => set("inventory_id", x)}
            options={usable(inventories.data ?? [], t.inventory_id).map((i) => ({
              value: i.id,
              label: `${i.name} (${owners.ownerLabel(i)})`,
            }))}
            filter={(inventories.data?.length ?? 0) > 10}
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
            options={usable(ees.data ?? [], t.effective_execution_environment_id).map((x) => ({
              value: x.id,
              label: environmentLabel(x, owners),
            }))}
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
            none={t.credential_id ? undefined : "None: the team's or organization's default"}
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
                label: c ? `${c.name} (${owners.ownerLabel(c)})` : "not visible to you",
                detail: c ? CREDENTIAL_KINDS[c.kind] : undefined,
                icon: c && <CredentialIcon kind={c.kind} />,
              };
            })}
            options={apps
              .filter((c) => !v.application_credential_ids.includes(c.id) && can(c, "use"))
              .map((c) => ({
                id: c.id,
                label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]} (${owners.ownerLabel(c)})`,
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
    </>
  );
}

/** The wizard's review of the prompted settings, by name. */
export function PromptReview({
  template: t,
  body,
}: {
  template: Template;
  body: ReturnType<typeof promptBody>;
}) {
  const { owners, inventories, ees, creds } = useChoices(t);
  const has = (p: Prompt) => t.prompts.includes(p);
  const c = body.choices;
  const credName = (id: string) => {
    const x = creds.data?.find((y) => y.id === id);
    return x ? `${x.name} (${owners.ownerLabel(x)})` : "a credential not visible to you";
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
