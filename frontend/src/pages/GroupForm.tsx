// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Adding and editing a group of an inventory: a page of its own, like the host form. A group a source reports
// changes only its credential and gateway. Its hosts, parents and children are
// on the group page's Hosts and Groups tabs (InventoryGroup.tsx).

import { Alert, Button, Form, FormGroup, PageSection, TextInput } from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, type Group, type Inventory } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { useLoad } from "../components/useLoad";
import { parseVars, plainVars, VarsField, varsText } from "../components/VarsField";
import { type Owners, useOwners } from "../owners";
import { ConnectionFields, SourcedNote, useConnectionChoices, useZones } from "./HostForm";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function GroupFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${inv}/groups`, s), [inv]);
  const group = groups.data?.find((g) => g.id === id);
  const failed = failedLoad(inventory, groups, {
    status: id && groups.data && !group ? 404 : null,
    error: null,
    reload: groups.reload,
  });
  if (failed) return <ErrorPage {...failed} />;
  if (!inventory.data || !groups.data || (id && !group)) {
    const error =
      inventory.error ?? groups.error ?? (id && groups.data && !group ? "group not found" : null);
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
    <GroupForm key={group?.id ?? "new"} inventory={inventory.data} group={group} owners={owners} />
  );
}

function GroupForm({
  inventory,
  group,
  owners,
}: {
  inventory: Inventory;
  group?: Group;
  owners: Owners;
}) {
  const navigate = useNavigate();
  const sourced = !!group?.sources.length;
  const [form, setForm] = useState({
    name: group?.name ?? "",
    priority:
      group?.priority === null || group?.priority === undefined ? "" : String(group.priority),
    vars: varsText(sourced ? plainVars(group?.vars) : group?.vars),
    credential_id: group?.credential_id ?? "",
    gateway_id: group?.gateway_id ?? "",
    zone_id: group?.zone_id ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = useConnectionChoices(inventory.organization_id);
  const zones = useZones();

  const vars = parseVars(form.vars, "inventory");
  const priorityOk = form.priority.trim() === "" || /^-?\d+$/.test(form.priority.trim());
  const valid = !!form.name.trim() && vars !== null && priorityOk;
  const set = (field: keyof typeof form) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const back = group
    ? `/inventories/${inventory.id}/groups/${group.id}`
    : `/inventories/${inventory.id}?tab=groups`;
  useBreadcrumb([
    { label: inventory.name, to: `/inventories/${inventory.id}?tab=groups` },
    ...(group ? [{ label: group.name, to: back }, { label: "Edit" }] : [{ label: "New group" }]),
  ]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const connection = {
      credential_id: form.credential_id || null,
      gateway_id: form.gateway_id || null,
      zone_id: form.zone_id || null,
    };
    const body = sourced
      ? connection
      : {
          name: form.name.trim(),
          priority: form.priority.trim() === "" ? null : Number(form.priority),
          vars: vars!,
          ...connection,
        };
    setBusy(true);
    setError(null);
    try {
      const base = `/inventories/${inventory.id}/groups`;
      const saved = group
        ? await api.patch<Group>(`${base}/${group.id}`, body)
        : await api.post<Group>(base, body);
      navigate(`${base}/${saved.id}`);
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
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="group-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || choices.error) && (
            <Alert variant="danger" isInline title={error ?? choices.error} />
          )}
          {group && sourced && (
            <SourcedNote
              fromGit="name, priority and variables"
              here="credential, gateway and worker zone"
              sources={group.sources}
            />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Name"
                isRequired
                fieldId="g-name"
                labelHelp={
                  <FieldHelp label="Name">
                    As templates, playbooks and limits name it: letters, digits, _ and -.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="g-name"
                  value={form.name}
                  onChange={set("name")}
                  isRequired
                  maxLength={255}
                  isDisabled={sourced}
                  autoFocus={!group}
                  className="glodrik-mono"
                />
              </FormGroup>
              <FormGroup
                label="Priority"
                fieldId="g-priority"
                labelHelp={
                  <FieldHelp label="Priority">
                    ansible_group_priority. A host gets the variables of every group it's in: the
                    inventory's first, then parents before children, groups of one level by priority
                    (the higher wins), then the host's own. Empty: 1, Ansible's default.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="g-priority"
                  type="number"
                  value={form.priority}
                  onChange={set("priority")}
                  isDisabled={sourced}
                  validated={priorityOk ? "default" : "error"}
                />
              </FormGroup>
            </div>
          </Section>

          <Section title="Connection">
            <ConnectionFields
              prefix="g"
              credentialId={form.credential_id}
              gatewayId={form.gateway_id}
              onCredential={(v) => setForm((f) => ({ ...f, credential_id: v }))}
              onGateway={(v) => setForm((f) => ({ ...f, gateway_id: v }))}
              choices={choices}
              owners={owners}
              owner={inventory.team_id}
              current={group}
              sourced={group}
              zone={{
                value: form.zone_id,
                onChange: (v) => setForm((f) => ({ ...f, zone_id: v })),
                zones: zones.data,
                sourced: group?.sourced_zone,
              }}
            />
          </Section>

          <Section title="Variables">
            <VarsField
              id="g-vars"
              of="inventory"
              value={form.vars}
              onChange={(v) => setForm((f) => ({ ...f, vars: v }))}
              disabled={sourced}
            />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {group ? "Save changes" : "Add group"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
