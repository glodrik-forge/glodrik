// Adding and editing an inventory source: a page of its own, like the project form (AGENTS.md, "Page frame").
// Docs: design/inventory-sources.md.
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import {
  Alert, Button, Checkbox, Form, FormGroup, FormSelect, FormSelectOption, PageSection, TextArea, TextInput, Title,
} from "@patternfly/react-core";
import {
  api, can, usableBy, CREDENTIAL_KINDS, type Capability, type Credential, type ExecutionEnvironment, type Inventory, type InventorySource,
  type Job, type Project,
} from "../api";
import { environmentLabel } from "./Environments";
import { Helper, MAX_SECONDS, Seconds, Section } from "../components/FormCard";
import { PickList } from "../components/PickList";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";
import { useBreadcrumb } from "../breadcrumb";

/** The credential kinds a source takes: plugins read their settings from the environment. */
const SOURCE_KINDS: Credential["kind"][] = ["netbox", "environment"];

export function SourceFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const source = useLoad((s) => (id ? api.get<InventorySource>(`/inventories/${inv}/sources/${id}`, s)
    : Promise.resolve(undefined)), [inv, id]);
  if (!inventory.data || (id && !source.data)) {
    const error = inventory.error ?? source.error;
    return (
      <PageSection>
        {error ? <Alert variant="danger" isInline title={error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  return <SourceForm key={source.data?.id ?? "new"} inventory={inventory.data} source={source.data} owners={owners} />;
}

function SourceForm({ inventory, source, owners }: { inventory: Inventory; source?: InventorySource; owners: Owners }) {
  const navigate = useNavigate();
  const [form, setForm] = useState({
    name: source?.name ?? "", description: source?.description ?? "", project_id: source?.project_id ?? "",
    path: source?.path ?? "", execution_environment_id: source?.execution_environment_id ?? "",
    proxy_credential_id: source?.proxy_credential_id ?? "", ca_credential_id: source?.ca_credential_id ?? "",
  });
  const [credentialIds, setCredentialIds] = useState<string[]>(source?.credential_ids ?? []);
  const [flags, setFlags] = useState({
    sync_after_project: source?.sync_after_project ?? false, update_on_launch: source?.update_on_launch ?? false,
  });
  const [cache, setCache] = useState(String(source?.update_cache_seconds ?? 0));
  const [timeout, setTimeout_] = useState(String(source?.timeout_seconds ?? 300));
  const [syncAfter, setSyncAfter] = useState(!source);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const org = inventory.organization_id;
  const projects = useLoad((s) => api.get<Project[]>(`/projects?organization=${org}`, s), [org]);
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${org}`, s), [org]);
  const ees = useLoad((s) => api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org}`, s), [org]);
  // What the user may use and the inventory's team may refer to (usableBy), and what's set now.
  const usable = (c: { id: string; access?: Capability[]; team_id: string | null; shared_team_ids?: string[] },
    current: string[]) => (can(c, "use") && usableBy(c, inventory.team_id)) || current.includes(c.id);
  const projectChoices = (projects.data ?? []).filter((p) => usable(p, [source?.project_id ?? ""]));
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && usable(c, [current ?? ""]));
  const pluginCreds = (creds.data ?? []).filter((c) => SOURCE_KINDS.includes(c.kind));
  const byId = Object.fromEntries(pluginCreds.map((c) => [c.id, c]));
  const addable = pluginCreds.filter((c) => !credentialIds.includes(c.id) && can(c, "use") && usableBy(c, inventory.team_id));
  const proxies = ofKind("proxy", source?.proxy_credential_id);
  const cas = ofKind("ca", source?.ca_credential_id);
  const project = projects.data?.find((p) => p.id === form.project_id);

  const seconds = (v: string) => /^\d+$/.test(v) && Number(v) <= MAX_SECONDS;
  const valid = !!form.name.trim() && !!form.project_id && !!form.path.trim() && seconds(cache) && seconds(timeout);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const flag = (field: keyof typeof flags) => (_e: unknown, v: boolean) => setFlags((f) => ({ ...f, [field]: v }));
  const back = `/inventories/${inventory.id}?tab=sources`;
  useBreadcrumb([{ label: inventory.name, to: back }, { label: source ? `Edit ${source.name}` : "New source" }]);
  const base = `/inventories/${inventory.id}/sources`;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body = {
      name: form.name.trim(), description: form.description.trim(), project_id: form.project_id,
      path: form.path.trim(), execution_environment_id: form.execution_environment_id || null, credential_ids: credentialIds,
      proxy_credential_id: form.proxy_credential_id || null, ca_credential_id: form.ca_credential_id || null,
      ...flags, update_cache_seconds: Number(cache), timeout_seconds: Number(timeout),
    };
    setBusy(true);
    setError(null);
    try {
      const saved = source ? await api.patch<InventorySource>(`${base}/${source.id}`, body)
        : await api.post<InventorySource>(base, body);
      if (syncAfter) {
        try {
          await api.post<Job>(`${base}/${saved.id}/sync`, {});
        } catch (err) {
          // Saved; the sync didn't start (the project was never synced, say). The tab shows the source.
          navigate(back, { state: { notice: `Saved, but the sync didn't start: ${err instanceof Error ? err.message : String(err)}` } });
          return;
        }
      }
      navigate(back);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <Title headingLevel="h1">{source ? `Edit source ${source.name}` : "New inventory source"}</Title>
        <p className="glodrik-muted">
          Hosts and groups from a project: inventory files, or a plugin configuration such as netbox_inventory.yml,
          run with ansible-inventory.
        </p>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="source-form" onSubmit={save} className="glodrik-form-layout">
          <div className="glodrik-form-main">
            {(error || projects.error || creds.error) && (
              <Alert variant="danger" isInline title={error ?? projects.error ?? creds.error} />
            )}
            <Section title="General" aside={<>Required fields are marked <span className="glodrik-required">*</span></>}>
              <div className="glodrik-form-grid">
                <FormGroup label="Name" isRequired fieldId="s-name">
                  <TextInput id="s-name" value={form.name} onChange={set("name")} isRequired maxLength={63}
                    autoFocus={!source} placeholder="netbox-vienna" />
                  <Helper>Unique in the inventory.</Helper>
                </FormGroup>
                <FormGroup label="Project" isRequired fieldId="s-project">
                  <FormSelect id="s-project" value={form.project_id} onChange={set("project_id")} isRequired>
                    <FormSelectOption value="" label="Choose a project" isPlaceholder />
                    {projectChoices.map((p) => <FormSelectOption key={p.id} value={p.id} label={`${p.name} (${owners.ownerLabel(p)})`} />)}
                  </FormSelect>
                  <Helper>{project?.kind === "git" && !project.revision
                    ? "Not synced yet: sync the project before the source."
                    : "Syncs read its last synced commit."}</Helper>
                </FormGroup>
                <FormGroup label="Path" isRequired fieldId="s-path" className="glodrik-form-wide">
                  <TextInput id="s-path" value={form.path} onChange={set("path")} isRequired className="glodrik-mono"
                    placeholder="inventory/netbox_inventory.yml" />
                  <Helper>
                    In the project, as for ansible-inventory -i: an inventory file, a directory of them, or a plugin
                    configuration. host_vars and group_vars beside it are read too.
                  </Helper>
                </FormGroup>
                <FormGroup label="Description" fieldId="s-description" className="glodrik-form-wide">
                  <TextArea id="s-description" value={form.description} onChange={set("description")} maxLength={500}
                    resizeOrientation="vertical" rows={2} placeholder="Which hosts it brings" />
                </FormGroup>
              </div>
            </Section>

            <Section title="Credentials">
              <p className="glodrik-form-note">
                NetBox and Environment credentials give the plugin its URL, tokens and files. They reach the
                ansible-inventory run only, and their values are masked in its output.
              </p>
              <PickList id="s-add-credential" label="Credentials" columns={["Credential", "Type"]}
                items={credentialIds.map((cid) => {
                  const c = byId[cid];
                  return { id: cid, label: c ? `${c.name} (${owners.ownerLabel(c)})` : "not visible to you",
                    detail: c ? CREDENTIAL_KINDS[c.kind] : undefined };
                })}
                options={addable.map((c) => ({ id: c.id, label: `${c.name}: ${CREDENTIAL_KINDS[c.kind]} (${owners.ownerLabel(c)})` }))}
                onAdd={(v) => setCredentialIds((ids) => [...ids, v])}
                onRemove={(v) => setCredentialIds((ids) => ids.filter((x) => x !== v))}
                help="Two credentials can't set the same variable." />
              <div className="glodrik-form-grid">
                <FormGroup label="Proxy" fieldId="s-proxy">
                  <FormSelect id="s-proxy" value={form.proxy_credential_id} onChange={set("proxy_credential_id")}>
                    <FormSelectOption value="" label="None: the plugin connects directly" />
                    {proxies.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name}: ${c.url} (${owners.ownerLabel(c)})`} />)}
                  </FormSelect>
                  <Helper>Given to the run as HTTP(S)_PROXY.</Helper>
                </FormGroup>
                <FormGroup label="Certificate authorities" fieldId="s-cas" className="glodrik-form-wide">
                  <FormSelect id="s-cas" value={form.ca_credential_id} onChange={set("ca_credential_id")}>
                    <FormSelectOption value="" label="None: the EE's" />
                    {cas.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                  </FormSelect>
                  <Helper>For an API with a private CA; added to the EE's.</Helper>
                </FormGroup>
              </div>
            </Section>

            <Section title="Sync behavior">
              <div className="glodrik-form-sync">
                <div className="glodrik-form-checks" role="group" aria-label="Sync options">
                  <Checkbox id="s-after-project" label="Sync after the project" isChecked={flags.sync_after_project}
                    description="When a sync of the project brings a new commit, a push through its webhook included."
                    onChange={flag("sync_after_project")} />
                  <Checkbox id="s-on-launch" label="Update on launch" isChecked={flags.update_on_launch}
                    description="Launches of templates using the inventory sync it first and wait, unless a sync within the cache timeout succeeded. A failed sync fails the launch."
                    onChange={flag("update_on_launch")} />
                </div>
                <div className="glodrik-form-sync-side">
                  <FormGroup label="Cache timeout" fieldId="s-cache">
                    <Seconds id="s-cache" value={cache} onChange={setCache} valid={seconds(cache)} disabled={!flags.update_on_launch} />
                    <Helper>{flags.update_on_launch ? "A launch reuses a younger successful sync. 0: always sync."
                      : "With update on launch."}</Helper>
                  </FormGroup>
                  <FormGroup label="Timeout" fieldId="s-timeout">
                    <Seconds id="s-timeout" value={timeout} onChange={setTimeout_} valid={seconds(timeout)} />
                    <Helper>A longer sync fails. 0 disables the time limit.</Helper>
                  </FormGroup>
                  <Checkbox id="s-sync-after" label="Sync after saving" isChecked={syncAfter}
                    onChange={(_e, v) => setSyncAfter(v)} />
                </div>
              </div>
              <div className="glodrik-form-grid">
                <FormGroup label="Execution environment" fieldId="s-ee" className="glodrik-form-wide">
                  <FormSelect id="s-ee" value={form.execution_environment_id} onChange={set("execution_environment_id")}>
                    <FormSelectOption value="" label="Glodrik's management EE" />
                    {(ees.data ?? []).filter((x) => usable(x, [source?.execution_environment_id ?? ""]))
                      .map((x) => <FormSelectOption key={x.id} value={x.id} label={environmentLabel(x, owners)} />)}
                  </FormSelect>
                  <Helper>
                    An image with the plugin's Python libraries, if the management EE lacks them. Collections can also come
                    from the project's collections/requirements.yml.
                  </Helper>
                </FormGroup>
              </div>
            </Section>
          </div>

          <aside className="glodrik-form-side">
            {source ? (
              <section className="glodrik-panel glodrik-form-card" aria-label="What it holds">
                <Title headingLevel="h2" size="xl">What it holds</Title>
                <p className="glodrik-form-note">
                  It reports {source.host_count} host{source.host_count === 1 ? "" : "s"}. Changing the project or
                  path takes effect with the next sync, which removes what the source no longer reports.
                </p>
              </section>
            ) : (
              <section className="glodrik-panel glodrik-form-card" aria-label="After creating">
                <Title headingLevel="h2" size="xl">After creating</Title>
                <p className="glodrik-form-note">
                  The first sync brings its hosts and groups. Sourced entries come from git: only their credential
                  and gateway change in Glodrik. Hosts that already exist get the source's claim and stay when it's
                  removed.
                </p>
              </section>
            )}
          </aside>
        </Form>
      </PageSection>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="source-form" isLoading={busy} isDisabled={busy || !valid}>
          {source ? "Save changes" : "Add source"}
        </Button>
      </div>
    </>
  );
}
