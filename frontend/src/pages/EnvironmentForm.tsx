// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing an execution environment: a page of its own, on the project form's blueprint (AGENTS.md,
// "Page frame"; docs: design/execution-environments.md). A new image, pull policy or registry is inspected again.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  PageSection,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type ExecutionEnvironment,
  type PullPolicy,
  usableBy,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { credentialOption } from "../components/CredentialIcon";
import { FieldHelp, MenuSelect, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, ownerTeam, useOwner } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { IMAGE, PULL_HELP, PULL_OPTIONS, registryHost, registryOf } from "../environments";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function EnvironmentFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const env = useLoad(
    (s) =>
      id
        ? api.get<ExecutionEnvironment>(`/execution-environments/${id}`, s)
        : Promise.resolve(undefined),
    [id],
  );
  const failed = failedLoad(env);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !env.data) {
    return (
      <PageSection>
        {env.error ? (
          <Alert variant="danger" isInline title={env.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <EnvironmentForm key={env.data?.id ?? "new"} ee={env.data} owners={owners} />;
}

function EnvironmentForm({ ee, owners }: { ee?: ExecutionEnvironment; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, ee);
  const [form, setForm] = useState({
    name: ee?.name ?? "",
    description: ee?.description ?? "",
    image: ee?.image ?? "",
    pull: (ee?.pull ?? "missing") as PullPolicy,
    registry: ee?.registry_credential_id ?? "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = ee ? `/environments/${ee.id}` : "/environments";
  useBreadcrumb(
    ee ? [{ label: ee.name, to: back }, { label: "Edit" }] : [{ label: "New environment" }],
  );

  const organizationId = owner
    ? owner.startsWith("org:")
      ? owner.slice(4)
      : owners.team(owner.slice(5))?.organization_id
    : ee?.organization_id;
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const registries = (creds.data ?? []).filter(
    (c) =>
      c.kind === "registry" &&
      ((can(c, "use") && usableBy(c, ownerTeam(owner))) || c.id === ee?.registry_credential_id),
  );
  const image = form.image.trim();
  const imageOk = IMAGE.test(image);
  const registry = registries.find((c) => c.id === form.registry);
  const registryMismatch = registry && imageOk && registryHost(registry.url) !== registryOf(image);
  const valid = Boolean(form.name.trim() && owner && imageOk && !registryMismatch);
  const set = (k: keyof typeof form) => (v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim(),
      image,
      pull: form.pull,
      registry_credential_id: form.registry || null,
      ...ownerFields(owner),
    };
    setBusy(true);
    setError(null);
    try {
      if (ee) delete body.organization_id;
      const saved = ee
        ? await api.patch<ExecutionEnvironment>(`/execution-environments/${ee.id}`, body)
        : await api.post<ExecutionEnvironment>("/execution-environments", body);
      navigate(`/environments/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="execution_environment">
            {ee ? "Edit environment" : "New environment"}
          </KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form
          id="environment-form"
          onSubmit={save}
          className="glodrik-form-main glodrik-form-narrow"
        >
          {(error || creds.error) && (
            <Alert variant="danger" isInline title={error ?? creds.error} />
          )}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="ee-name">
                <TextInput
                  id="ee-name"
                  value={form.name}
                  onChange={(_e, v) => set("name")(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!ee}
                />
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="ee-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) it belongs to; its templates and inventory
                    sources may run in it.
                  </FieldHelp>
                }
              >
                <OwnerSelect
                  id="ee-owner"
                  owners={owners}
                  value={owner}
                  onChange={(v) => {
                    setOwner(v);
                    set("registry")("");
                  }}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="ee-description" className="glodrik-form-wide">
                <TextArea
                  id="ee-description"
                  value={form.description}
                  onChange={(_e, v) => set("description")(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>
          <Section title="Image">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Image"
                isRequired
                fieldId="ee-image"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Image">
                    As podman pulls it: registry, path and tag (or @sha256: digest). It needs
                    ansible-core, ansible-runner and ssh, as AAP's execution environments have.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="ee-image"
                  value={form.image}
                  onChange={(_e, v) => set("image")(v)}
                  isRequired
                  className="glodrik-mono"
                  validated={form.image && !imageOk ? "error" : "default"}
                />
                {form.image && !imageOk && (
                  <FormHelperText>
                    <HelperText>
                      <HelperTextItem variant="error">
                        Not an image reference: lowercase registry and path, then a tag or digest.
                      </HelperTextItem>
                    </HelperText>
                  </FormHelperText>
                )}
              </FormGroup>
              <FormGroup
                label="Pull"
                fieldId="ee-pull"
                labelHelp={
                  <FieldHelp label="Pull">
                    {PULL_OPTIONS.map((o) => (
                      <p key={o.value}>
                        <strong>{o.label}:</strong> {PULL_HELP[o.value]}
                      </p>
                    ))}
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="ee-pull"
                  value={form.pull}
                  onChange={set("pull")}
                  options={PULL_OPTIONS}
                />
              </FormGroup>
              <FormGroup
                label="Registry credential"
                fieldId="ee-registry"
                labelHelp={
                  <FieldHelp label="Registry credential">
                    The login for a private registry: workers pull with it, the environment never
                    sees it.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="ee-registry"
                  value={form.registry}
                  onChange={set("registry")}
                  isDisabled={!organizationId}
                  options={[
                    { value: "", label: "None: a public image" },
                    ...registries.map((c) =>
                      credentialOption(c, `${c.name} (${registryHost(c.url)})`),
                    ),
                  ]}
                />
                {registryMismatch && (
                  <FormHelperText>
                    <HelperText>
                      <HelperTextItem variant="error">
                        {registry!.name} logs in to {registryHost(registry!.url)}; the image comes
                        from {registryOf(image)}.
                      </HelperTextItem>
                    </HelperText>
                  </FormHelperText>
                )}
              </FormGroup>
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {ee ? "Save changes" : "Create environment"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
