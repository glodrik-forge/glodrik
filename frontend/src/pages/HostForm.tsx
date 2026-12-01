// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Adding and editing a host: a page of its own, like the other object forms (AGENTS.md, "Page frame"). A host a
// source reports changes only its credential, gateway and hand-made groups (docs: design/inventory-sources.md).
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { Alert, Button, Form, FormGroup, PageSection, TextInput } from "@patternfly/react-core";
import { api, can, usableBy, type Credential, type Gateway, type Group, type Host, type Inventory } from "../api";
import { FieldHelp, MenuSelect, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { MachineCredentialSelect } from "../components/MachineCredentialSelect";
import { PickList } from "../components/PickList";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { useLoad } from "../components/useLoad";
import { useOwners, type Owners } from "../owners";
import { useBreadcrumb } from "../breadcrumb";
import "./project-form.css";

export function HostFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const host = useLoad((s) => (id ? api.get<Host>(`/inventories/${inv}/hosts/${id}`, s) : Promise.resolve(undefined)), [inv, id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  if (!inventory.data || !groups.data || (id && !host.data)) {
    const error = inventory.error ?? groups.error ?? host.error;
    return (
      <PageSection>
        {error ? <Alert variant="danger" isInline title={error} /> : <span className="glodrik-muted">Loading…</span>}
      </PageSection>
    );
  }
  return <HostForm key={host.data?.id ?? "new"} inventory={inventory.data} host={host.data} groups={groups.data} owners={owners} />;
}

/** The connection a host or group gets: a machine credential and a gateway of the inventory's organization. */
export function useConnectionChoices(organizationId: string) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s), [organizationId]);
  const gateways = useLoad((s) => api.get<Gateway[]>(`/gateways?organization=${organizationId}`, s), [organizationId]);
  return { creds, gateways, error: creds.error ?? gateways.error };
}

/** Credential and gateway selects; what's set now stays choosable even without use on it. */
export function ConnectionFields({ prefix, credentialId, gatewayId, onCredential, onGateway, choices, owners, owner, current }: {
  prefix: string; credentialId: string; gatewayId: string; onCredential: (v: string) => void; onGateway: (v: string) => void;
  choices: ReturnType<typeof useConnectionChoices>; owners: Owners; current?: { credential_id: string | null; gateway_id: string | null };
  /** The inventory's team (null: the organization's): only what it may use is offered. */
  owner: string | null;
}) {
  const gws = (choices.gateways.data ?? []).filter((g) => (can(g, "use") && usableBy(g, owner)) || g.id === current?.gateway_id);
  return (
    <div className="glodrik-form-grid">
      <FormGroup label="Machine credential" fieldId={`${prefix}-credential`} labelHelp={<FieldHelp label="Machine credential">
        The first set wins: host, groups, template, team, organization.</FieldHelp>}>
        <MachineCredentialSelect id={`${prefix}-credential`} creds={choices.creds.data} value={credentialId}
          current={current?.credential_id} onChange={onCredential} owners={owners} owner={owner}
          none="None: from its groups, the template, team or organization" />
      </FormGroup>
      <FormGroup label="Gateway" fieldId={`${prefix}-gateway`} labelHelp={<FieldHelp label="Gateway">
        The jump host jobs reach it through; without any, they connect directly.</FieldHelp>}>
        <MenuSelect id={`${prefix}-gateway`} value={gatewayId} onChange={onGateway} filter={gws.length > 10}
          options={[{ value: "", label: "None: from its groups, else a direct connection" },
            ...gws.map((g) => ({ value: g.id, label: `${g.name}: ${g.address} (${owners.ownerLabel(g)})` }))]} />
      </FormGroup>
    </div>
  );
}

/** Above the form of a host or group a source reports: what comes from git, and what changes here. */
export function SourcedNote({ fromGit, here, sources }: { fromGit: string; here: string; sources: { name: string }[] }) {
  return (
    <Alert variant="info" isInline isPlain title={`From the source${sources.length === 1 ? "" : "s"} ${sources.map((x) => x.name).join(", ")}`}>
      Its {fromGit} come from git and come back with the next sync: change them there. Its {here} change here.
    </Alert>
  );
}

function HostForm({ inventory, host, groups, owners }: { inventory: Inventory; host?: Host; groups: Group[]; owners: Owners }) {
  const navigate = useNavigate();
  const sourced = !!host?.sources.length;
  const [form, setForm] = useState({
    name: host?.name ?? "", address: host && host.address !== host.name ? host.address : "", port: String(host?.port ?? 22),
    vars: varsText(host?.vars), credential_id: host?.credential_id ?? "", gateway_id: host?.gateway_id ?? "",
  });
  // The groups it's in by hand; those a source put it in are locked.
  const lockedIn = new Set(groups.filter((g) => host && g.sourced_hosts.includes(host.name)).map((g) => g.id));
  const initial = groups.filter((g) => host && g.hosts.includes(host.name) && !lockedIn.has(g.id)).map((g) => g.id);
  const [groupIds, setGroupIds] = useState<string[]>(initial);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = useConnectionChoices(inventory.organization_id);

  const vars = parseVars(form.vars);
  const port = Number(form.port);
  const portOk = Number.isInteger(port) && port >= 1 && port <= 65535;
  const valid = !!form.name.trim() && vars !== null && portOk;
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const back = host ? `/inventories/${inventory.id}/hosts/${host.id}` : `/inventories/${inventory.id}?tab=hosts`;
  useBreadcrumb([{ label: inventory.name, to: `/inventories/${inventory.id}` },
    ...(host ? [{ label: host.name, to: back }, { label: "Edit" }] : [{ label: "New host" }])]);
  const byId = Object.fromEntries(groups.map((g) => [g.id, g]));
  const shownGroups = [...lockedIn, ...groupIds];

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const name = form.name.trim();
    const connection = { credential_id: form.credential_id || null, gateway_id: form.gateway_id || null };
    const body = sourced ? connection : {
      name, address: form.address.trim() || name, port, vars: vars!, ...connection,
    };
    setBusy(true);
    setError(null);
    try {
      const base = `/inventories/${inventory.id}/hosts`;
      const saved = host ? await api.patch<Host>(`${base}/${host.id}`, body) : await api.post<Host>(base, body);
      // Memberships are the groups' (by host name): the hand-made members of each group that changed.
      const handMade = (g: Group) => g.hosts.filter((h) => !g.sourced_hosts.includes(h) && h !== host?.name);
      for (const g of groups) {
        const was = initial.includes(g.id);
        const now = groupIds.includes(g.id);
        if (was === now) continue;
        await api.patch(`/inventories/${inventory.id}/groups/${g.id}`,
          { hosts: now ? [...handMade(g), saved.name] : handMade(g) });
      }
      navigate(`/inventories/${inventory.id}/hosts/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="host">{host ? "Edit host" : "New host"}</KindTitle>
          <span className="glodrik-muted"><span className="glodrik-required">*</span> Required</span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="host-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || choices.error) && <Alert variant="danger" isInline title={error ?? choices.error} />}
          {host && sourced && <SourcedNote fromGit="name, address, port and variables" here="credential, gateway and hand-made groups"
            sources={host.sources} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="h-name" labelHelp={<FieldHelp label="Name">
                As playbooks and limits name it; unique in the inventory.</FieldHelp>}>
                <TextInput id="h-name" value={form.name} onChange={set("name")} isRequired maxLength={253}
                  isDisabled={sourced} autoFocus={!host} className="glodrik-mono" />
              </FormGroup>
              <FormGroup label="Address" fieldId="h-address" labelHelp={<FieldHelp label="Address">
                A name or IP address jobs connect to (ansible_host). Empty: the name.</FieldHelp>}>
                <TextInput id="h-address" value={form.address} onChange={set("address")} maxLength={253}
                  isDisabled={sourced} className="glodrik-mono" />
              </FormGroup>
              <FormGroup label="Port" fieldId="h-port" labelHelp={<FieldHelp label="Port">The SSH port (ansible_port).</FieldHelp>}>
                <TextInput id="h-port" type="number" min={1} max={65535} value={form.port} onChange={set("port")}
                  isDisabled={sourced} validated={portOk ? "default" : "error"} />
              </FormGroup>
              <div className="glodrik-form-wide">
                <PickList id="h-add-group" label="Groups" columns={["Group"]}
                  items={shownGroups.map((gid) => ({ id: gid, label: byId[gid]?.name ?? gid,
                    locked: lockedIn.has(gid) ? "A source put it there: change it in git" : undefined }))}
                  options={groups.filter((g) => !shownGroups.includes(g.id)).map((g) => ({ id: g.id, label: g.name }))}
                  onAdd={(v) => setGroupIds((ids) => [...ids, v])}
                  onRemove={(v) => setGroupIds((ids) => ids.filter((x) => x !== v))} />
              </div>
            </div>
          </Section>

          <Section title="Connection">
            <ConnectionFields prefix="h" credentialId={form.credential_id} gatewayId={form.gateway_id}
              onCredential={(v) => setForm((f) => ({ ...f, credential_id: v }))}
              onGateway={(v) => setForm((f) => ({ ...f, gateway_id: v }))}
              choices={choices} owners={owners} owner={inventory.team_id} current={host} />
          </Section>

          <Section title="Variables">
            <VarsField id="h-vars" value={form.vars} onChange={(v) => setForm((f) => ({ ...f, vars: v }))} disabled={sourced} />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>{host ? "Save changes" : "Add host"}</Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
