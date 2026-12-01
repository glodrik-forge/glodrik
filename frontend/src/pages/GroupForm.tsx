// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Adding and editing a group of an inventory: a page of its own, like the host form. A group a source reports
// changes only its credential, gateway and hand-made members (docs: design/inventory-sources.md).
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Alert, Button, Form, FormGroup, PageSection, TextInput } from "@patternfly/react-core";
import { api, type Group, type Host, type Inventory } from "../api";
import { FieldHelp, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { PickList } from "../components/PickList";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";
import { ConnectionFields, SourcedNote, useConnectionChoices } from "./HostForm";
import { useBreadcrumb } from "../breadcrumb";
import "./project-form.css";

export function GroupFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${inv}/hosts`, s), [inv]);
  const group = groups.data?.find((g) => g.id === id);
  if (!inventory.data || !groups.data || !hosts.data || (id && !group)) {
    const error = inventory.error ?? groups.error ?? hosts.error ?? (id && groups.data && !group ? "group not found" : null);
    return (
      <PageSection>
        {error ? <Alert variant="danger" isInline title={error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  return <GroupForm key={group?.id ?? "new"} inventory={inventory.data} group={group} groups={groups.data}
    hosts={hosts.data} owners={owners} />;
}

/** The groups that would make a cycle as children of group: itself and those it's (indirectly) a child of. */
function ancestors(group: Group | undefined, groups: Group[]): Set<string> {
  const out = new Set<string>();
  if (!group) return out;
  const parentsOf = (name: string) => groups.filter((g) => g.children.includes(name)).map((g) => g.name);
  const todo = [group.name];
  while (todo.length) {
    const n = todo.pop()!;
    if (out.has(n)) continue;
    out.add(n);
    todo.push(...parentsOf(n));
  }
  return out;
}

function GroupForm({ inventory, group, groups, hosts, owners }: {
  inventory: Inventory; group?: Group; groups: Group[]; hosts: Host[]; owners: Owners;
}) {
  const navigate = useNavigate();
  const sourced = !!group?.sources.length;
  const [form, setForm] = useState({
    name: group?.name ?? "", priority: group?.priority === null || group?.priority === undefined ? "" : String(group.priority),
    vars: varsText(group?.vars), credential_id: group?.credential_id ?? "", gateway_id: group?.gateway_id ?? "",
  });
  const lockedHosts = group?.sourced_hosts ?? [];
  const lockedChildren = group?.sourced_children ?? [];
  const [memberHosts, setMemberHosts] = useState<string[]>((group?.hosts ?? []).filter((h) => !lockedHosts.includes(h)));
  const [children, setChildren] = useState<string[]>((group?.children ?? []).filter((c) => !lockedChildren.includes(c)));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = useConnectionChoices(inventory.organization_id);

  const vars = parseVars(form.vars);
  const priorityOk = form.priority.trim() === "" || /^-?\d+$/.test(form.priority.trim());
  const valid = !!form.name.trim() && vars !== null && priorityOk;
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const back = `/inventories/${inventory.id}?tab=groups`;
  useBreadcrumb([{ label: inventory.name, to: back }, { label: group ? `Edit ${group.name}` : "New group" }]);
  const shownHosts = [...lockedHosts, ...memberHosts];
  const shownChildren = [...lockedChildren, ...children];
  const noCycle = ancestors(group, groups);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const members = { hosts: memberHosts, children };
    const connection = { credential_id: form.credential_id || null, gateway_id: form.gateway_id || null };
    const body = sourced ? { ...members, ...connection } : {
      name: form.name.trim(), priority: form.priority.trim() === "" ? null : Number(form.priority), vars: vars!,
      ...members, ...connection,
    };
    setBusy(true);
    setError(null);
    try {
      const base = `/inventories/${inventory.id}/groups`;
      if (group) await api.patch(`${base}/${group.id}`, body);
      else await api.post(base, body);
      navigate(back);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          {/* A group is part of its inventory: the inventory's icon. */}
          <KindTitle kind="inventory">{group ? "Edit group" : "New group"}</KindTitle>
          <span className="glodrik-muted"><span className="glodrik-required">*</span> Required</span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="group-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || choices.error) && <Alert variant="danger" isInline title={error ?? choices.error} />}
          {group && sourced && <SourcedNote fromGit="name, priority, variables and source members"
            here="credential, gateway and hand-made members" sources={group.sources} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="g-name" labelHelp={<FieldHelp label="Name">
                As templates, playbooks and limits name it: letters, digits, _ and -.</FieldHelp>}>
                <TextInput id="g-name" value={form.name} onChange={set("name")} isRequired maxLength={255}
                  isDisabled={sourced} autoFocus={!group} className="glodrik-mono" />
              </FormGroup>
              <FormGroup label="Priority" fieldId="g-priority" labelHelp={<FieldHelp label="Priority">
                ansible_group_priority. A host gets the variables of every group it's in: the inventory's first, then
                parents before children, groups of one level by priority (the higher wins), then the host's own.
                Empty: 1, Ansible's default.</FieldHelp>}>
                <TextInput id="g-priority" type="number" value={form.priority} onChange={set("priority")}
                  isDisabled={sourced} validated={priorityOk ? "default" : "error"} />
              </FormGroup>
            </div>
          </Section>

          <Section title="Members">
            <PickList id="g-add-host" label="Hosts" columns={["Host"]}
              items={shownHosts.map((h) => ({ id: h, label: h,
                locked: lockedHosts.includes(h) ? "A source put it there: change it in git" : undefined }))}
              options={hosts.filter((h) => !shownHosts.includes(h.name)).map((h) => ({ id: h.name, label: h.name }))}
              onAdd={(v) => setMemberHosts((xs) => [...xs, v])}
              onRemove={(v) => setMemberHosts((xs) => xs.filter((x) => x !== v))} />
            <PickList id="g-add-child" label="Child groups" columns={["Group"]}
              items={shownChildren.map((c) => ({ id: c, label: c,
                locked: lockedChildren.includes(c) ? "A source put it there: change it in git" : undefined }))}
              options={groups.filter((g) => !shownChildren.includes(g.name) && !noCycle.has(g.name) && g.name !== form.name.trim())
                .map((g) => ({ id: g.name, label: g.name }))}
              onAdd={(v) => setChildren((xs) => [...xs, v])}
              onRemove={(v) => setChildren((xs) => xs.filter((x) => x !== v))}
              help="A child's hosts are in this group too. Groups it's already in can't be its children." />
          </Section>

          <Section title="Connection">
            <ConnectionFields prefix="g" credentialId={form.credential_id} gatewayId={form.gateway_id}
              onCredential={(v) => setForm((f) => ({ ...f, credential_id: v }))}
              onGateway={(v) => setForm((f) => ({ ...f, gateway_id: v }))}
              choices={choices} owners={owners} owner={inventory.team_id} current={group} />
          </Section>

          <Section title="Variables">
            <VarsField id="g-vars" value={form.vars} onChange={(v) => setForm((f) => ({ ...f, vars: v }))} disabled={sourced} />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>{group ? "Save changes" : "Add group"}</Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
