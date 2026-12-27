// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing an inventory: a page of its own, on the project form's blueprint (AGENTS.md, "Page frame").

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
import { useNavigate, useParams } from "react-router";
import { api, type Gateway, type Inventory } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, MenuSelect, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { parseVars, VarsField, varsText } from "../components/VarsField";
import { choosableGateways, gatewayOption } from "../gateways";
import { type Owners, useOwners } from "../owners";
import { useZones, ZoneField } from "./HostForm";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function InventoryFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const inventory = useLoad(
    (s) => (id ? api.get<Inventory>(`/inventories/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(inventory);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !inventory.data) {
    return (
      <PageSection>
        {inventory.error ? (
          <Alert variant="danger" isInline title={inventory.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return (
    <InventoryForm key={inventory.data?.id ?? "new"} inventory={inventory.data} owners={owners} />
  );
}

function InventoryForm({ inventory, owners }: { inventory?: Inventory; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, inventory);
  const [name, setName] = useState(inventory?.name ?? "");
  const [description, setDescription] = useState(inventory?.description ?? "");
  const [varsInput, setVarsInput] = useState(varsText(inventory?.vars));
  const vars = parseVars(varsInput, "inventory");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const [gatewayId, setGatewayId] = useState(inventory?.gateway_id ?? "");
  const [zoneId, setZoneId] = useState(inventory?.zone_id ?? "");
  const zones = useZones();
  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : inventory?.organization_id;
  const gateways = useLoad(
    (s) =>
      organizationId
        ? api.get<Gateway[]>(`/gateways?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const gws = choosableGateways(gateways.data ?? [], ownerTeam(owner), inventory?.gateway_id);
  const valid = !!name.trim() && !!owner && vars !== null;
  const back = inventory ? `/inventories/${inventory.id}` : "/inventories";
  useBreadcrumb(
    inventory
      ? [{ label: inventory.name, to: back }, { label: "Edit" }]
      : [{ label: "New inventory" }],
  );

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: name.trim(),
      description: description.trim(),
      vars,
      gateway_id: gatewayId || null,
      zone_id: zoneId || null,
      ...ownerFields(owner),
    };
    setBusy(true);
    setError(null);
    try {
      let saved: Inventory;
      if (inventory) {
        delete body.organization_id;
        saved = await api.patch<Inventory>(`/inventories/${inventory.id}`, body);
      } else {
        saved = await api.post<Inventory>("/inventories", body);
      }
      navigate(`/inventories/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="inventory">{inventory ? "Edit inventory" : "New inventory"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="inventory-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || gateways.error) && (
            <Alert variant="danger" isInline title={error ?? gateways.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="i-name">
                <TextInput
                  id="i-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!inventory}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="i-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) it belongs to.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="i-owner"
                  owners={owners}
                  value={owner}
                  onChange={(v) => {
                    setOwner(v);
                    setGatewayId("");
                  }}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="i-description" className="glodrik-form-wide">
                <TextArea
                  id="i-description"
                  value={description}
                  onChange={(_e, v) => setDescription(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>
          <Section title="Connection">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Gateway"
                fieldId="i-gateway"
                labelHelp={
                  <FieldHelp label="Gateway">
                    For hosts that get none from themselves or their groups. A gateway group gives
                    each job one of its reachable members.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="i-gateway"
                  value={gatewayId}
                  onChange={setGatewayId}
                  isDisabled={!organizationId}
                  filter={gws.length > 10}
                  options={[
                    { value: "", label: "None" },
                    ...gws.map((g) => gatewayOption(g, owners.ownerTag)),
                  ]}
                />
              </FormGroup>
              <ZoneField
                id="i-zone"
                value={zoneId}
                onChange={setZoneId}
                zones={zones.data}
                none="Main zone"
                help="The workers that run the jobs of hosts that get no zone from themselves or their groups."
              />
            </div>
          </Section>
          <Section title="Variables">
            <VarsField
              id="i-vars"
              of="inventory"
              label="Variables"
              value={varsInput}
              onChange={setVarsInput}
              rows={8}
              help="YAML, for group_vars/all: the sources', groups' and hosts' variables win. Shown to everyone who sees the inventory: encrypt secrets with ansible-vault (!vault)."
            />
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {inventory ? "Save changes" : "Create inventory"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
