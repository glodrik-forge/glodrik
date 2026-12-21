// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a gateway (jump host) or a gateway group: a page of its own, on the project form's blueprint
// (AGENTS.md, "Page frame"; docs: design/credentials-and-jump-hosts.md). Gateways are listed on the topology's
// Gateways tab. The type is chosen when it's created.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  PageSection,
  TextInput,
} from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { api, type Gateway } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, MenuSelect, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { PickList } from "../components/PickList";
import { useLoad } from "../components/useLoad";
import {
  choosableGateways,
  choosableMembers,
  GATEWAY_ADDRESS,
  gatewayOption,
  gatewaysUrl,
  validPort,
} from "../gateways";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function GatewayFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const gw = useLoad(
    (s) => (id ? api.get<Gateway>(`/gateways/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(gw);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !gw.data) {
    return (
      <PageSection>
        {gw.error ? (
          <Alert variant="danger" isInline title={gw.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <GatewayForm key={gw.data?.id ?? "new"} gw={gw.data} owners={owners} />;
}

function GatewayForm({ gw, owners }: { gw?: Gateway; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, gw);
  const [form, setForm] = useState({
    kind: gw?.kind ?? "gateway",
    name: gw?.name ?? "",
    address: gw?.address ?? "",
    port: String(gw?.port ?? 2222),
    via: gw?.via_id ?? "",
  });
  const [members, setMembers] = useState<string[]>(gw?.member_ids ?? []);
  const isGroup = form.kind === "group";
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = gatewaysUrl(gw?.id);
  useBreadcrumb(
    gw
      ? [{ label: "Gateways", to: gatewaysUrl() }, { label: gw.name, to: back }, { label: "Edit" }]
      : [{ label: "Gateways", to: back }, { label: "New gateway" }],
  );

  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : gw?.organization_id;
  const all = useLoad(
    (s) =>
      organizationId
        ? api.get<Gateway[]>(`/gateways?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const through = choosableGateways(all.data ?? [], ownerTeam(owner), gw?.via_id, gw?.id);
  const memberChoices = choosableMembers(
    all.data ?? [],
    ownerTeam(owner),
    gw?.member_ids ?? [],
    gw?.id,
  );
  const byId = Object.fromEntries((all.data ?? []).map((g) => [g.id, g]));
  const address = form.address.trim();
  const addressOk = GATEWAY_ADDRESS.test(address);
  const portOk = validPort(form.port);
  const valid = Boolean(
    form.name.trim() && owner && (isGroup ? members.length > 0 : addressOk && portOk),
  );
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      ...(isGroup
        ? { member_ids: members }
        : { address, port: Number(form.port), via_id: form.via || null }),
      ...ownerFields(owner),
    };
    if (!gw) body.kind = form.kind;
    setBusy(true);
    setError(null);
    try {
      if (gw) delete body.organization_id;
      const saved = gw
        ? await api.patch<Gateway>(`/gateways/${gw.id}`, body)
        : await api.post<Gateway>("/gateways", body);
      navigate(gatewaysUrl(saved.id));
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="gateway">
            {gw ? (isGroup ? "Edit gateway group" : "Edit gateway") : "New gateway"}
          </KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="gateway-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || all.error) && <Alert variant="danger" isInline title={error ?? all.error} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="gw-name">
                <TextInput
                  id="gw-name"
                  value={form.name}
                  onChange={(_e, v) => set("name")(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!gw}
                />
              </FormGroup>
              <FormGroup
                label="Type"
                isRequired
                fieldId="gw-kind"
                labelHelp={
                  <FieldHelp label="Type">
                    A gateway group gives each job one of its members: one the job's worker reaches,
                    of those the one with the fewest running jobs.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="gw-kind"
                  value={form.kind}
                  onChange={(v) => setForm((f) => ({ ...f, kind: v as "gateway" | "group" }))}
                  isDisabled={Boolean(gw)}
                  options={[
                    { value: "gateway", label: "Gateway" },
                    { value: "group", label: "Gateway group" },
                  ]}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="gw-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) it belongs to; its hosts and groups may
                    connect through it.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="gw-owner"
                  owners={owners}
                  value={owner}
                  onChange={(v) => {
                    setOwner(v);
                    set("via")("");
                    setMembers([]);
                  }}
                />
              </FormGroup>
            </div>
          </Section>
          {isGroup && (
            <Section title="Members">
              <PickList
                id="gw-members"
                label="Gateways"
                columns={["Gateway", "Address"]}
                items={members.map((id) => ({
                  id,
                  label: byId[id]?.name ?? "…",
                  detail: byId[id] ? `${byId[id].address}:${byId[id].port}` : undefined,
                }))}
                options={memberChoices
                  .filter((g) => !members.includes(g.id))
                  .map((g) => {
                    const { value, ...o } = gatewayOption(g, owners.ownerTag);
                    return { id: value, ...o };
                  })}
                onAdd={(id) => setMembers((xs) => [...xs, id])}
                onRemove={(id) => setMembers((xs) => xs.filter((x) => x !== id))}
                disabled={!organizationId}
              />
            </Section>
          )}
          {!isGroup && (
            <Section title="Connection">
              <div className="glodrik-form-grid">
                <FormGroup
                  label="Address"
                  isRequired
                  fieldId="gw-address"
                  labelHelp={
                    <FieldHelp label="Address">
                      The gateway's host name or IP address, as the workers (or the gateway it's
                      reached through) connect to it.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="gw-address"
                    value={form.address}
                    onChange={(_e, v) => set("address")(v)}
                    isRequired
                    className="glodrik-mono"
                    validated={form.address && !addressOk ? "error" : "default"}
                  />
                  {form.address && !addressOk && (
                    <FormHelperText>
                      <HelperText>
                        <HelperTextItem variant="error">
                          A host name or IP address: letters, digits, dots, colons, hyphens.
                        </HelperTextItem>
                      </HelperText>
                    </FormHelperText>
                  )}
                </FormGroup>
                <FormGroup label="Port" isRequired fieldId="gw-port">
                  <TextInput
                    id="gw-port"
                    type="number"
                    min={1}
                    max={65535}
                    value={form.port}
                    onChange={(_e, v) => set("port")(v)}
                    isRequired
                    validated={portOk ? "default" : "error"}
                  />
                  {!portOk && (
                    <FormHelperText>
                      <HelperText>
                        <HelperTextItem variant="error">1 to 65535.</HelperTextItem>
                      </HelperText>
                    </FormHelperText>
                  )}
                </FormGroup>
                <FormGroup
                  label="Reached through"
                  fieldId="gw-via"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Reached through">
                      Another gateway the workers connect through to reach this one, when they can't
                      reach it directly.
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="gw-via"
                    value={form.via}
                    onChange={set("via")}
                    isDisabled={!organizationId}
                    filter={through.length > 10}
                    options={[
                      { value: "", label: "Directly" },
                      ...through.map((g) => gatewayOption(g, owners.ownerTag)),
                    ]}
                  />
                </FormGroup>
              </div>
            </Section>
          )}
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {gw ? "Save changes" : "Create gateway"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
