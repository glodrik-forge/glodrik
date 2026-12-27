// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Adding and editing a host: a page of its own, like the other object forms (AGENTS.md, "Page frame"). A host a
// source reports changes only its credential, gateway and enabled. Its groups are on
// the host page's Groups tab (HostTabs.tsx).

import {
  Alert,
  Button,
  Form,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  PageSection,
  Switch,
  TextInput,
} from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import {
  api,
  type Credential,
  type Gateway,
  type Host,
  type Inventory,
  type SourcedRef,
  type SourceRef,
  type Zone,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, MenuSelect, Section, SmallTag } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { MachineCredentialSelect } from "../components/MachineCredentialSelect";
import { useLoad } from "../components/useLoad";
import { parseVars, plainVars, VarsField, varsText } from "../components/VarsField";
import { choosableGateways, gatewayOption, validPort } from "../gateways";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function HostFormPage() {
  const { inv = "", id } = useParams();
  const owners = useOwners();
  const inventory = useLoad((s) => api.get<Inventory>(`/inventories/${inv}`, s), [inv]);
  const host = useLoad(
    (s) => (id ? api.get<Host>(`/inventories/${inv}/hosts/${id}`, s) : Promise.resolve(undefined)),
    [inv, id],
  );
  const failed = failedLoad(inventory, host);
  if (failed) return <ErrorPage {...failed} />;
  if (!inventory.data || (id && !host.data)) {
    const error = inventory.error ?? host.error;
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
    <HostForm
      key={host.data?.id ?? "new"}
      inventory={inventory.data}
      host={host.data}
      owners={owners}
    />
  );
}

/** The connection a host or group gets: a machine credential and a gateway of the inventory's organization. */
export function useConnectionChoices(organizationId: string) {
  const creds = useLoad(
    (s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s),
    [organizationId],
  );
  const gateways = useLoad(
    (s) => api.get<Gateway[]>(`/gateways?organization=${organizationId}`, s),
    [organizationId],
  );
  return { creds, gateways, error: creds.error ?? gateways.error };
}

/** The worker zones (Topology › Zones), global: any inventory may use any of them. */
export function useZones() {
  return useLoad((s) => api.get<Zone[]>("/zones", s), []);
}

/** A worker zone's name; none: the main zone. */
export const zoneName = (zones: Zone[] | undefined, id: string | null | undefined) =>
  id ? (zones?.find((z) => z.id === id)?.name ?? "…") : "Main";

/** A worker zone select; none while there are no zones (and none is set). One a source sets (glodrik_zone) shows
 * instead, fixed, with the source, as for gateways. */
export function ZoneField({
  id,
  value,
  onChange,
  zones,
  sourced,
  none,
  help,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  zones: Zone[] | undefined;
  sourced?: SourcedRef | null;
  /** What no zone means here. */
  none: string;
  help: string;
}) {
  const list = zones ?? [];
  if (!list.length && !value && !sourced) return null;
  return (
    <FormGroup
      label="Worker zone"
      fieldId={id}
      labelHelp={<FieldHelp label="Worker zone">{help}</FieldHelp>}
    >
      <MenuSelect
        id={id}
        value={sourced?.id ?? value}
        onChange={onChange}
        filter={list.length > 10}
        isDisabled={!!sourced}
        options={[{ value: "", label: none }, ...list.map((z) => ({ value: z.id, label: z.name }))]}
      />
      {sourced && <SourcedTag source={sourced.source} />}
    </FormGroup>
  );
}

const ZONE_HELP =
  "The workers that run its jobs. The first set wins: host, groups, inventory, else the main zone. A job's hosts must all be in one zone.";

/** Credential and gateway selects; what's set now stays choosable even without use on it. One a source sets
 * (glodrik_credential, glodrik_gateway) shows instead, fixed, with the source: it wins over the one set here, which
 * stays for when the source no longer sets it. */
export function ConnectionFields({
  prefix,
  credentialId,
  gatewayId,
  onCredential,
  onGateway,
  choices,
  owners,
  owner,
  current,
  sourced,
  zone,
  help = {
    credential:
      "The first set wins: host, groups, its sources' defaults, inventory, template, team, organization.",
    gateway: "The jump host jobs reach it through.",
  },
}: {
  prefix: string;
  credentialId: string;
  gatewayId: string;
  onCredential: (v: string) => void;
  onGateway: (v: string) => void;
  choices: ReturnType<typeof useConnectionChoices>;
  owners: Owners;
  current?: { credential_id: string | null; gateway_id: string | null };
  /** The inventory's team (null: the organization's): only what it may use is offered. */
  owner: string | null;
  sourced?: { sourced_credential: SourcedRef | null; sourced_gateway: SourcedRef | null };
  /** A host's or group's worker zone. */
  zone?: {
    value: string;
    onChange: (v: string) => void;
    zones: Zone[] | undefined;
    sourced?: SourcedRef | null;
  };
  help?: { credential: string; gateway: string };
}) {
  const fromCred = sourced?.sourced_credential;
  const fromGw = sourced?.sourced_gateway;
  const gws = choosableGateways(
    choices.gateways.data ?? [],
    owner,
    fromGw?.id ?? current?.gateway_id,
  );
  return (
    <div className="glodrik-form-grid">
      <FormGroup
        label="Machine credential"
        fieldId={`${prefix}-credential`}
        labelHelp={<FieldHelp label="Machine credential">{help.credential}</FieldHelp>}
      >
        <MachineCredentialSelect
          id={`${prefix}-credential`}
          creds={choices.creds.data}
          value={fromCred?.id ?? credentialId}
          current={fromCred?.id ?? current?.credential_id}
          onChange={onCredential}
          owners={owners}
          owner={owner}
          none="None"
          isDisabled={!!fromCred}
        />
        {fromCred && <SourcedTag source={fromCred.source} />}
      </FormGroup>
      <FormGroup
        label="Gateway"
        fieldId={`${prefix}-gateway`}
        labelHelp={<FieldHelp label="Gateway">{help.gateway}</FieldHelp>}
      >
        <MenuSelect
          id={`${prefix}-gateway`}
          value={fromGw?.id ?? gatewayId}
          onChange={onGateway}
          filter={gws.length > 10}
          isDisabled={!!fromGw}
          options={[
            { value: "", label: "None" },
            ...gws.map((g) => gatewayOption(g, owners.ownerTag)),
          ]}
        />
        {fromGw && <SourcedTag source={fromGw.source} />}
      </FormGroup>
      {zone && <ZoneField id={`${prefix}-zone`} none="None" help={ZONE_HELP} {...zone} />}
    </div>
  );
}

/** Below a credential or gateway a source sets: which source. */
function SourcedTag({ source }: { source: SourceRef }) {
  return (
    <FormHelperText>
      <HelperText>
        <HelperTextItem>
          <SmallTag>from {source.name}</SmallTag>
        </HelperTextItem>
      </HelperText>
    </FormHelperText>
  );
}

/** Above the form of a host or group a source reports: what comes from git, and what changes here. */
export function SourcedNote({
  fromGit,
  here,
  sources,
}: {
  fromGit: string;
  here: string;
  sources: { name: string }[];
}) {
  return (
    <Alert
      variant="info"
      isInline
      isPlain
      title={`From the source${sources.length === 1 ? "" : "s"} ${sources.map((x) => x.name).join(", ")}`}
    >
      Its {fromGit} come from git and come back with the next sync: change them there. Its {here}{" "}
      change here.
    </Alert>
  );
}

function HostForm({
  inventory,
  host,
  owners,
}: {
  inventory: Inventory;
  host?: Host;
  owners: Owners;
}) {
  const navigate = useNavigate();
  const sourced = !!host?.sources.length;
  const [form, setForm] = useState({
    name: host?.name ?? "",
    address: host && host.address !== host.name ? host.address : "",
    port: host?.port ? String(host.port) : "",
    vars: varsText(sourced ? plainVars(host?.vars) : host?.vars),
    credential_id: host?.credential_id ?? "",
    gateway_id: host?.gateway_id ?? "",
    zone_id: host?.zone_id ?? "",
    enabled: host?.enabled ?? true,
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const choices = useConnectionChoices(inventory.organization_id);
  const zones = useZones();

  const vars = parseVars(form.vars, "host");
  const portOk = !form.port.trim() || validPort(form.port);
  const valid = !!form.name.trim() && vars !== null && portOk;
  const set = (field: Exclude<keyof typeof form, "enabled">) => (_e: unknown, v: string) =>
    setForm((f) => ({ ...f, [field]: v }));
  const back = host
    ? `/inventories/${inventory.id}/hosts/${host.id}`
    : `/inventories/${inventory.id}?tab=hosts`;
  useBreadcrumb([
    { label: inventory.name, to: `/inventories/${inventory.id}` },
    ...(host ? [{ label: host.name, to: back }, { label: "Edit" }] : [{ label: "New host" }]),
  ]);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const name = form.name.trim();
    const connection = {
      credential_id: form.credential_id || null,
      gateway_id: form.gateway_id || null,
      zone_id: form.zone_id || null,
      enabled: form.enabled,
    };
    const body = sourced
      ? connection
      : {
          name,
          address: form.address.trim() || name,
          port: form.port.trim() ? Number(form.port) : null,
          vars: vars!,
          ...connection,
        };
    setBusy(true);
    setError(null);
    try {
      const base = `/inventories/${inventory.id}/hosts`;
      const saved = host
        ? await api.patch<Host>(`${base}/${host.id}`, body)
        : await api.post<Host>(base, body);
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
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="host-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(error || choices.error) && (
            <Alert variant="danger" isInline title={error ?? choices.error} />
          )}
          {host && sourced && (
            <SourcedNote
              fromGit="name, address, port and variables"
              here="credential, gateway, worker zone and whether it's enabled"
              sources={host.sources}
            />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Name"
                isRequired
                fieldId="h-name"
                labelHelp={
                  <FieldHelp label="Name">
                    As playbooks and limits name it; unique in the inventory.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="h-name"
                  value={form.name}
                  onChange={set("name")}
                  isRequired
                  maxLength={253}
                  isDisabled={sourced}
                  autoFocus={!host}
                  className="glodrik-mono"
                />
              </FormGroup>
              <FormGroup
                label="Address"
                fieldId="h-address"
                labelHelp={
                  <FieldHelp label="Address">
                    A name or IP address jobs connect to (ansible_host). Empty: the name.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="h-address"
                  value={form.address}
                  onChange={set("address")}
                  maxLength={253}
                  isDisabled={sourced}
                  className="glodrik-mono"
                />
              </FormGroup>
              <FormGroup
                label="Port"
                fieldId="h-port"
                labelHelp={
                  <FieldHelp label="Port">
                    The port jobs connect to (ansible_port). Empty: the groups' or the credential's,
                    else the connection's default: 22 for SSH, 5986 for WinRM.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="h-port"
                  type="number"
                  min={1}
                  max={65535}
                  value={form.port}
                  onChange={set("port")}
                  isDisabled={sourced}
                  validated={portOk ? "default" : "error"}
                />
              </FormGroup>
              <FormGroup
                label="Enabled"
                fieldId="h-enabled"
                labelHelp={
                  <FieldHelp label="Enabled">
                    Jobs leave a disabled host out, as if it weren't in the inventory. It keeps its
                    variables, groups and results.
                    {host?.disabled_by.length
                      ? ` Also off while ${host.disabled_by.map((x) => x.name).join(", ")} says so.`
                      : ""}
                  </FieldHelp>
                }
              >
                <Switch
                  id="h-enabled"
                  aria-label="Enabled"
                  isChecked={form.enabled}
                  onChange={(_e, on) => setForm((f) => ({ ...f, enabled: on }))}
                />
              </FormGroup>
            </div>
          </Section>

          <Section title="Connection">
            <ConnectionFields
              prefix="h"
              credentialId={form.credential_id}
              gatewayId={form.gateway_id}
              onCredential={(v) => setForm((f) => ({ ...f, credential_id: v }))}
              onGateway={(v) => setForm((f) => ({ ...f, gateway_id: v }))}
              choices={choices}
              owners={owners}
              owner={inventory.team_id}
              current={host}
              sourced={host}
              zone={{
                value: form.zone_id,
                onChange: (v) => setForm((f) => ({ ...f, zone_id: v })),
                zones: zones.data,
                sourced: host?.sourced_zone,
              }}
            />
          </Section>

          <Section title="Variables">
            <VarsField
              id="h-vars"
              of="host"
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
              {host ? "Save changes" : "Add host"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
