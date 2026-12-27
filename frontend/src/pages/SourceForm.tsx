// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Adding and editing an inventory source: a page of its own, on the project form's blueprint (AGENTS.md, "Page frame").

import {
  Alert,
  Button,
  Checkbox,
  Form,
  FormGroup,
  PageSection,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import {
  api,
  type Capability,
  CREDENTIAL_KINDS,
  type Credential,
  can,
  type ExecutionEnvironment,
  type Inventory,
  type InventorySource,
  type Job,
  type Project,
  SOURCE_KINDS,
  type SourceKind,
  usableBy,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CredentialIcon, credentialOption } from "../components/CredentialIcon";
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
import { PickList } from "../components/PickList";
import { useLoad } from "../components/useLoad";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { VaultCredentialsPick } from "../components/VaultCredentialsPick";
import { ENVIRONMENT_KINDS, vaultDefaults } from "../credentials";
import { environmentOption } from "../environments";
import { KIND_ICONS } from "../kindIcons";
import { type Owners, useOwners } from "../owners";
import { branchLabel } from "../projects";
import { RUN_OPTION_LABELS, VERBOSITY_LABELS } from "../runOptions";
import { validEnabledVar } from "../sources";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";
import { ConnectionFields, useConnectionChoices, useZones, ZoneField } from "./HostForm";

/** What the plugin options are and the ones used most. */
const OPTIONS_HELP: Partial<Record<SourceKind, string>> = {
  netbox:
    "The options of netbox.netbox.nb_inventory, as in its configuration file: group_by, query_filters, compose and others.",
  foreman:
    "The options of theforeman.foreman.foreman, as in its configuration file: host_filters, want_hostcollections, want_facts, compose and others.",
  aws: "The options of amazon.aws.aws_ec2, as in its configuration file: regions, filters, hostnames, keyed_groups, compose and others. Without regions, all are read.",
  checkmk:
    "The options of checkmk.general.checkmk, as in its configuration file: folder, recursive, groupsources, want_ipv4 and others.",
};

export function SourceFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const source = useLoad(
    (s) =>
      id
        ? api.get<InventorySource>(`/inventories/${inv}/sources/${id}`, s)
        : Promise.resolve(undefined),
    [inv, id],
  );
  const failed = failedLoad(inventory, source);
  if (failed) return <ErrorPage {...failed} />;
  if (!inventory.data || (id && !source.data)) {
    const error = inventory.error ?? source.error;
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
  return (
    <SourceForm
      key={source.data?.id ?? "new"}
      inventory={inventory.data}
      source={source.data}
      owners={owners}
    />
  );
}

function SourceForm({
  inventory,
  source,
  owners,
}: {
  inventory: Inventory;
  source?: InventorySource;
  owners: Owners;
}) {
  const navigate = useNavigate();
  const [kind, setKind] = useState<SourceKind>(source?.kind ?? "project");
  const ofProject = kind === "project";
  const [options, setOptions] = useState(varsText(source?.options));
  // The credential of the source's kind; the others (Environment) are in the list below.
  const [login, setLogin] = useState<string | null>(null);
  const [form, setForm] = useState({
    name: source?.name ?? "",
    description: source?.description ?? "",
    project_id: source?.project_id ?? "",
    path: source?.path ?? "",
    branch: source?.branch ?? "",
    limit: source?.limit ?? "",
    verbosity: String(source?.verbosity ?? 0),
    execution_environment_id: source?.execution_environment_id ?? "",
    proxy_credential_id: source?.proxy_credential_id ?? "",
    ca_credential_id: source?.ca_credential_id ?? "",
    enabled_var: source?.enabled_var ?? "",
    enabled_value: source?.enabled_value ?? "",
    machine_credential_id: source?.credential_id ?? "",
    gateway_id: source?.gateway_id ?? "",
    zone_id: source?.zone_id ?? "",
  });
  const connections = useConnectionChoices(inventory.organization_id);
  const zones = useZones();
  const [credentialIds, setCredentialIds] = useState<string[]>(source?.credential_ids ?? []);
  const [vaultIds, setVaultIds] = useState<string[]>(source?.vault_credential_ids ?? []);
  const [flags, setFlags] = useState({
    sync_after_project: source?.sync_after_project ?? false,
    update_on_launch: source?.update_on_launch ?? false,
    keep_if_unread: source?.keep_if_unread ?? false,
  });
  const [cache, setCache] = useState(String(source?.update_cache_seconds ?? 0));
  const [timeout, setTimeout_] = useState(String(source?.timeout_seconds ?? 300));
  const [syncAfter, setSyncAfter] = useState(!source);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const org = inventory.organization_id;
  const projects = useLoad((s) => api.get<Project[]>(`/projects?organization=${org}`, s), [org]);
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${org}`, s), [org]);
  const ees = useLoad(
    (s) => api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org}`, s),
    [org],
  );
  // What the user may use and the inventory's team may refer to (usableBy), and what's set now.
  const usable = (
    c: { id: string; access?: Capability[]; team_id: string | null; shared_team_ids?: string[] },
    current: string[],
  ) => (can(c, "use") && usableBy(c, inventory.team_id)) || current.includes(c.id);
  const projectChoices = (projects.data ?? []).filter((p) => usable(p, [source?.project_id ?? ""]));
  // Credentials: what the user may use, and what's set now; those the inventory's team may not use are greyed out.
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const setNow = [
    ...(source?.credential_ids ?? []),
    source?.proxy_credential_id,
    source?.ca_credential_id,
  ];
  const whyNot = (c: Credential) =>
    setNow.includes(c.id) ? undefined : owners.whyNot(c, inventory.team_id);
  const pluginCreds = (creds.data ?? []).filter((c) => ENVIRONMENT_KINDS.includes(c.kind));
  const byId = Object.fromEntries(pluginCreds.map((c) => [c.id, c]));
  // A source without a project has one credential of its kind.
  const logins = ofProject
    ? []
    : pluginCreds.filter(
        (c) => c.kind === kind && (can(c, "use") || (source?.credential_ids ?? []).includes(c.id)),
      );
  const loginId = login ?? credentialIds.find((id) => byId[id]?.kind === kind) ?? "";
  const others = ofProject ? credentialIds : credentialIds.filter((id) => byId[id]?.kind !== kind);
  const addable = pluginCreds.filter(
    (c) => (ofProject || c.kind === "environment") && !others.includes(c.id) && can(c, "use"),
  );
  const proxies = ofKind("proxy", source?.proxy_credential_id);
  const cas = ofKind("ca", source?.ca_credential_id);
  const project = projects.data?.find((p) => p.id === form.project_id);
  // A branch of the source's own, if the project allows it (or to take away one it no longer allows), as templates'.
  const branchField =
    ofProject &&
    project?.kind === "git" &&
    (project.allow_branch_override || Boolean(form.branch.trim()));
  const branch = branchField ? form.branch.trim() : "";

  const parsedOptions = ofProject ? {} : parseVars(options);
  const seconds = (v: string) => /^\d+$/.test(v) && Number(v) <= MAX_SECONDS;
  const enabledVarOk = validEnabledVar(form.enabled_var.trim());
  const valid =
    enabledVarOk &&
    !!form.name.trim() &&
    (ofProject ? !!form.project_id && !!form.path.trim() : !!loginId && parsedOptions !== null) &&
    (!branch || !!project?.allow_branch_override) &&
    seconds(cache) &&
    seconds(timeout);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const flag = (field: keyof typeof flags) => (_e: unknown, v: boolean) =>
    setFlags((f) => ({ ...f, [field]: v }));
  const back = `/inventories/${inventory.id}?tab=sources`;
  useBreadcrumb([
    { label: inventory.name, to: back },
    { label: source ? `Edit ${source.name}` : "New source" },
  ]);
  const base = `/inventories/${inventory.id}/sources`;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body = {
      name: form.name.trim(),
      description: form.description.trim(),
      ...(ofProject
        ? { project_id: form.project_id, path: form.path.trim(), branch: branch || null }
        : { options: parsedOptions }),
      limit: form.limit.trim(),
      verbosity: Number(form.verbosity),
      execution_environment_id: form.execution_environment_id || null,
      credential_ids: ofProject ? credentialIds : [loginId, ...others],
      vault_credential_ids: ofProject ? vaultIds : [],
      proxy_credential_id: form.proxy_credential_id || null,
      ca_credential_id: form.ca_credential_id || null,
      ...flags,
      ...(ofProject ? {} : { sync_after_project: false, keep_if_unread: false }),
      // The project's syncs are of its own branch.
      ...(branch ? { sync_after_project: false } : {}),
      update_cache_seconds: Number(cache),
      timeout_seconds: Number(timeout),
      enabled_var: form.enabled_var.trim(),
      enabled_value: form.enabled_var.trim() ? form.enabled_value.trim() : "",
      credential_id: form.machine_credential_id || null,
      gateway_id: form.gateway_id || null,
      zone_id: form.zone_id || null,
    };
    setBusy(true);
    setError(null);
    try {
      const saved = source
        ? await api.patch<InventorySource>(`${base}/${source.id}`, body)
        : await api.post<InventorySource>(base, { ...body, kind });
      if (syncAfter) {
        try {
          await api.post<Job>(`${base}/${saved.id}/sync`, {});
        } catch (err) {
          // Saved; the sync didn't start (the project was never synced, say). The tab shows the source.
          navigate(back, {
            state: {
              notice: `Saved, but the sync didn't start: ${err instanceof Error ? err.message : String(err)}`,
            },
          });
          return;
        }
      }
      navigate(back);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const proxyName = proxies.find((c) => c.id === form.proxy_credential_id)?.name;
  const caName = cas.find((c) => c.id === form.ca_credential_id)?.name;
  const pick = (field: keyof typeof form) => (v: string) => set(field)(null, v);

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          {/* A source is part of its inventory: the inventory's icon. */}
          <KindTitle kind="inventory">{source ? "Edit source" : "New source"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="source-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || projects.error || creds.error) && (
            <Alert variant="danger" isInline title={error ?? projects.error ?? creds.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Name"
                isRequired
                fieldId="s-name"
                labelHelp={<FieldHelp label="Name">Unique in the inventory.</FieldHelp>}
              >
                <TextInput
                  id="s-name"
                  value={form.name}
                  onChange={set("name")}
                  isRequired
                  maxLength={127}
                  autoFocus={!source}
                />
              </FormGroup>
              <FormGroup label="Type" isRequired fieldId="s-kind">
                <MenuSelect
                  id="s-kind"
                  value={kind}
                  onChange={(v) => {
                    setKind(v as SourceKind);
                    setLogin(null);
                    setCredentialIds([]);
                    setOptions("");
                  }}
                  isDisabled={Boolean(source)}
                  options={Object.entries(SOURCE_KINDS).map(([value, label]) => ({
                    value,
                    label,
                    icon:
                      value === "project" ? (
                        <KIND_ICONS.project />
                      ) : (
                        <CredentialIcon kind={value as Credential["kind"]} />
                      ),
                  }))}
                />
              </FormGroup>
              {ofProject && (
                <FormGroup
                  label="Project"
                  isRequired
                  fieldId="s-project"
                  labelHelp={
                    <FieldHelp label="Project">Syncs read its last synced commit.</FieldHelp>
                  }
                >
                  <MenuSelect
                    id="s-project"
                    value={form.project_id}
                    onChange={pick("project_id")}
                    placeholder="Choose a project"
                    filter={projectChoices.length > 10}
                    options={projectChoices.map((p) => ({
                      value: p.id,
                      label: p.name,
                      badge: owners.ownerTag(p),
                    }))}
                  />
                  {project?.kind === "git" && !project.revision && !branch && (
                    <Helper variant="warning">
                      Not synced yet: sync the project before the source.
                    </Helper>
                  )}
                </FormGroup>
              )}
              {branchField && (
                <FormGroup
                  label="Branch, tag or commit"
                  fieldId="s-branch"
                  labelHelp={
                    <FieldHelp label="Branch, tag or commit">
                      Optional: every sync of the source syncs it first and reads the commit
                      fetched. Empty: the project's{project ? `, ${branchLabel(project)}` : ""}.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="s-branch"
                    value={form.branch}
                    onChange={set("branch")}
                    className="glodrik-mono"
                    validated={project?.allow_branch_override || !branch ? "default" : "error"}
                  />
                  {!project?.allow_branch_override && (
                    <Helper variant="warning">
                      The project no longer allows a branch per template: clear this field.
                    </Helper>
                  )}
                </FormGroup>
              )}
              {ofProject && (
                <FormGroup
                  label="Path"
                  isRequired
                  fieldId="s-path"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Path">
                      In the project, as for ansible-inventory -i: an inventory file, a directory of
                      them, or a plugin configuration such as netbox_inventory.yml; / is the whole
                      project. In a directory, Ansible reads every file as an inventory, except
                      hidden files and some endings such as .md, .txt and .cfg. host_vars and
                      group_vars beside it are read too. A change takes effect with the next sync,
                      which removes what the source no longer reports.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="s-path"
                    value={form.path}
                    onChange={set("path")}
                    isRequired
                    className="glodrik-mono"
                  />
                </FormGroup>
              )}
              {!ofProject && (
                <FormGroup
                  label="Credential"
                  isRequired
                  fieldId="s-login"
                  labelHelp={
                    <FieldHelp label="Credential">
                      The server and the login, a {SOURCE_KINDS[kind]} credential.
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="s-login"
                    value={loginId}
                    onChange={setLogin}
                    placeholder="Choose a credential"
                    options={logins.map((c) =>
                      credentialOption(c, c.name, whyNot(c), owners.ownerTag(c)),
                    )}
                  />
                </FormGroup>
              )}
              <FormGroup label="Description" fieldId="s-description" className="glodrik-form-wide">
                <TextArea
                  id="s-description"
                  value={form.description}
                  onChange={set("description")}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>

          {!ofProject && (
            <Section title="Plugin options">
              <VarsField
                id="s-options"
                label="Plugin options"
                value={options}
                onChange={setOptions}
                help={OPTIONS_HELP[kind]}
              />
            </Section>
          )}

          <Section title={ofProject ? "Credentials" : "More credentials"}>
            <PickList
              id="s-add-credential"
              label="Credentials"
              columns={["Credential", "Type"]}
              items={others.map((cid) => {
                const c = byId[cid];
                return {
                  id: cid,
                  label: c ? c.name : "not visible to you",
                  badge: c && owners.ownerTag(c),
                  detail: c ? CREDENTIAL_KINDS[c.kind] : undefined,
                  icon: c && <CredentialIcon kind={c.kind} />,
                };
              })}
              options={addable.map((c) => ({
                id: c.id,
                label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]}`,
                badge: owners.ownerTag(c),
                icon: <CredentialIcon kind={c.kind} />,
                unavailable: whyNot(c),
              }))}
              onAdd={(v) => setCredentialIds((ids) => [...ids, v])}
              onRemove={(v) => setCredentialIds((ids) => ids.filter((x) => x !== v))}
              help={
                <>
                  {ofProject
                    ? "Environment credentials and those of an application (NetBox, Foreman / Red Hat Satellite, Amazon Web Services, Checkmk) give the plugin its URL, tokens and files."
                    : "Environment credentials give the plugin more variables and files."}{" "}
                  They reach the ansible-inventory run only, and their secrets are masked in its
                  output. Two credentials can't set the same variable.
                </>
              }
            />
            {ofProject && (
              <VaultCredentialsPick
                id="s-vault"
                creds={creds.data}
                value={vaultIds}
                onChange={setVaultIds}
                owners={owners}
                ownerTeam={inventory.team_id}
                defaults={vaultDefaults(
                  owners.team(inventory.team_id),
                  owners.organizations.find((o) => o.id === org),
                )}
                help={
                  <>
                    Ansible Vault passwords for the project's encrypted files ansible-inventory
                    reads, such as group_vars beside the path, one per vault ID. Values of encrypted
                    files are stored encrypted again, and jobs decrypt them with their own vault
                    credentials.
                  </>
                }
              />
            )}
            <div className="glodrik-form-mores">
              <MoreOptions
                title="Connection settings"
                options={[
                  { name: "Proxy", value: proxyName },
                  { name: "Certificate authorities", value: caName },
                ]}
              >
                <div className="glodrik-form-grid">
                  <FormGroup
                    label="Proxy"
                    fieldId="s-proxy"
                    labelHelp={
                      <FieldHelp label="Proxy">Given to the run as HTTP(S)_PROXY.</FieldHelp>
                    }
                  >
                    <MenuSelect
                      id="s-proxy"
                      value={form.proxy_credential_id}
                      onChange={pick("proxy_credential_id")}
                      options={[
                        { value: "", label: "None: the plugin connects directly" },
                        ...proxies.map((c) =>
                          credentialOption(c, `${c.name}: ${c.url}`, whyNot(c), owners.ownerTag(c)),
                        ),
                      ]}
                    />
                  </FormGroup>
                  <FormGroup
                    label="Certificate authorities"
                    fieldId="s-cas"
                    labelHelp={
                      <FieldHelp label="Certificate authorities">
                        For an API with a private CA; added to the EE's.
                      </FieldHelp>
                    }
                  >
                    <MenuSelect
                      id="s-cas"
                      value={form.ca_credential_id}
                      onChange={pick("ca_credential_id")}
                      options={[
                        { value: "", label: "None: the EE's" },
                        ...cas.map((c) =>
                          credentialOption(c, c.name, whyNot(c), owners.ownerTag(c)),
                        ),
                      ]}
                    />
                  </FormGroup>
                </div>
              </MoreOptions>
            </div>
          </Section>

          <Section title="Connection">
            <ConnectionFields
              prefix="s"
              credentialId={form.machine_credential_id}
              gatewayId={form.gateway_id}
              onCredential={(v) => setForm((f) => ({ ...f, machine_credential_id: v }))}
              onGateway={(v) => setForm((f) => ({ ...f, gateway_id: v }))}
              choices={connections}
              owners={owners}
              owner={inventory.team_id}
              current={
                source && { credential_id: source.credential_id, gateway_id: source.gateway_id }
              }
              help={{
                credential:
                  "For the hosts it reports that get none from themselves or their groups. glodrik_credential in its variables wins.",
                gateway:
                  "For the hosts it reports that get none from themselves or their groups. glodrik_gateway in its variables wins.",
              }}
            />
            <div className="glodrik-form-grid">
              <ZoneField
                id="s-zone"
                value={form.zone_id}
                onChange={(v) => setForm((f) => ({ ...f, zone_id: v }))}
                zones={zones.data}
                none="Main zone"
                help="The workers that run its syncs, for a server only that zone reaches. Its hosts' zones come from glodrik_zone in its variables."
              />
            </div>
          </Section>

          <Section title="Sync behavior">
            <div className="glodrik-form-sync">
              <div className="glodrik-form-checks" role="group" aria-label="Sync options">
                {ofProject && !branch && (
                  <HelpCheckbox
                    id="s-after-project"
                    label="Sync after the project"
                    isChecked={flags.sync_after_project}
                    onChange={flag("sync_after_project")}
                    help="When a sync of the project brings a new commit, a push through its webhook included."
                  />
                )}
                <HelpCheckbox
                  id="s-on-launch"
                  label="Update on launch"
                  isChecked={flags.update_on_launch}
                  onChange={flag("update_on_launch")}
                  help={
                    <>
                      Launches of templates using the inventory sync it first and wait, unless a
                      sync within the cache timeout succeeded. A failed sync fails the launch.
                    </>
                  }
                />
                {ofProject && (
                  <HelpCheckbox
                    id="s-keep"
                    label="Keep hosts if files can't be read"
                    isChecked={flags.keep_if_unread}
                    onChange={flag("keep_if_unread")}
                    help="A sync that skips files it can't read adds and changes hosts and groups, but removes none."
                  />
                )}
              </div>
              <div className="glodrik-form-sync-side">
                {flags.update_on_launch && (
                  <FormGroup
                    label="Cache timeout"
                    fieldId="s-cache"
                    labelHelp={
                      <FieldHelp label="Cache timeout">
                        A launch reuses a successful sync younger than this.
                      </FieldHelp>
                    }
                  >
                    <Seconds
                      id="s-cache"
                      value={cache}
                      onChange={setCache}
                      valid={seconds(cache)}
                    />
                    <Helper>0: always sync.</Helper>
                  </FormGroup>
                )}
                <FormGroup
                  label="Sync timeout"
                  fieldId="s-timeout"
                  labelHelp={<FieldHelp label="Sync timeout">A longer sync fails.</FieldHelp>}
                >
                  <Seconds
                    id="s-timeout"
                    value={timeout}
                    onChange={setTimeout_}
                    valid={seconds(timeout)}
                  />
                  <Helper>0: no time limit.</Helper>
                </FormGroup>
              </div>
            </div>
            <div className="glodrik-form-grid">
              <FormGroup
                label="Limit"
                fieldId="s-limit"
                labelHelp={
                  <FieldHelp label="Limit">
                    Only these hosts, as Ansible's --limit takes them, such as webservers:!web3; the
                    sync removes the others it held. Empty: every host it reports.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="s-limit"
                  value={form.limit}
                  onChange={set("limit")}
                  className="glodrik-mono"
                />
              </FormGroup>
              <FormGroup
                label={RUN_OPTION_LABELS.verbosity}
                fieldId="s-verbosity"
                labelHelp={
                  <FieldHelp label="Verbosity">
                    How much the sync's output shows of what ansible-inventory and the plugin do, as
                    -v to -vvvvv.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="s-verbosity"
                  value={form.verbosity}
                  onChange={pick("verbosity")}
                  options={VERBOSITY_LABELS.map((label, n) => ({ value: String(n), label }))}
                />
              </FormGroup>
              <FormGroup
                label="Execution environment"
                fieldId="s-ee"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Execution environment">
                    An image with the plugin's Python libraries, if the management EE lacks them.
                    Collections can also come from the project's collections/requirements.yml.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="s-ee"
                  value={form.execution_environment_id}
                  onChange={pick("execution_environment_id")}
                  options={[
                    { value: "", label: "Glodrik's management EE" },
                    ...(ees.data ?? [])
                      .filter((x) => usable(x, [source?.execution_environment_id ?? ""]))
                      .map((x) => environmentOption(x, owners)),
                  ]}
                />
              </FormGroup>
              <FormGroup
                label="Enabled variable"
                fieldId="s-enabled-var"
                labelHelp={
                  <FieldHelp label="Enabled variable">
                    A host variable that says whether a host is enabled, such as status or
                    runtime.powerState. Jobs leave out the hosts it says are off; a host without it
                    stays enabled. Empty: the source doesn't disable hosts.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="s-enabled-var"
                  value={form.enabled_var}
                  onChange={set("enabled_var")}
                  maxLength={255}
                  className="glodrik-mono"
                  validated={enabledVarOk ? "default" : "error"}
                />
              </FormGroup>
              <FormGroup
                label="Enabled value"
                fieldId="s-enabled-value"
                labelHelp={
                  <FieldHelp label="Enabled value">
                    The value that means enabled, such as running. Empty: a true value (true, yes,
                    on or a number other than 0).
                  </FieldHelp>
                }
              >
                <TextInput
                  id="s-enabled-value"
                  value={form.enabled_value}
                  onChange={set("enabled_value")}
                  maxLength={255}
                  isDisabled={!form.enabled_var.trim()}
                  className="glodrik-mono"
                />
              </FormGroup>
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Checkbox
              id="s-sync-after"
              label={source ? "Sync after saving" : "Sync after creating"}
              isChecked={syncAfter}
              onChange={(_e, v) => setSyncAfter(v)}
              className="glodrik-form-actions-start"
            />
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {source ? "Save changes" : "Add source"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
