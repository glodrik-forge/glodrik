// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Creating and editing a namespace of the Library (docs: design/library.md#namespaces-and-ownership), on the
// environment form's blueprint. The name can't change once created: installs and requirements files name it.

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
import { api, type Namespace } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { OwnerSelect, ownerFields, useOwner } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { GALAXY_NAME, linksText, parseLinks } from "../library";
import { type Owners, useOwners } from "../owners";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

export function NamespaceFormPage() {
  const { id } = useParams();
  const owners = useOwners();
  const ns = useLoad(
    (s) => (id ? api.get<Namespace>(`/namespaces/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(ns);
  if (failed) return <ErrorPage {...failed} />;
  if (id && !ns.data) {
    return (
      <PageSection>
        {ns.error ? (
          <Alert variant="danger" isInline title={ns.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  return <NamespaceForm key={ns.data?.id ?? "new"} ns={ns.data} owners={owners} />;
}

function NamespaceForm({ ns, owners }: { ns?: Namespace; owners: Owners }) {
  const navigate = useNavigate();
  const [owner, setOwner] = useOwner(owners, ns);
  const [name, setName] = useState(ns?.name ?? "");
  const [description, setDescription] = useState(ns?.description ?? "");
  const [links, setLinks] = useState(linksText(ns?.links ?? []));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const back = ns ? `/library/namespaces/${ns.id}` : "/library/namespaces";
  useBreadcrumb(
    ns ? [{ label: ns.name, to: back }, { label: "Edit" }] : [{ label: "New namespace" }],
  );
  const nameOk = GALAXY_NAME.test(name);
  const parsed = parseLinks(links);
  const valid = Boolean((ns || nameOk) && owner && !parsed.bad);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    setBusy(true);
    setError(null);
    const body: Record<string, unknown> = {
      description: description.trim(),
      links: parsed.links,
      ...ownerFields(owner),
    };
    try {
      const saved = ns
        ? await api.patch<Namespace>(`/namespaces/${ns.id}`, {
            ...body,
            organization_id: undefined,
          })
        : await api.post<Namespace>("/namespaces", { ...body, name });
      navigate(`/library/namespaces/${saved.id}`);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="namespace">{ns ? "Edit namespace" : "New namespace"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="namespace-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {error && <Alert variant="danger" isInline title={error} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup
                label="Name"
                isRequired
                fieldId="ns-name"
                labelHelp={
                  <FieldHelp label="Name">
                    The first part of its collections' names (acme in acme.tools): lowercase
                    letters, digits and _, starting with a letter. It can't change later.
                  </FieldHelp>
                }
              >
                <TextInput
                  id="ns-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  isRequired
                  isDisabled={!!ns}
                  maxLength={64}
                  autoFocus={!ns}
                  className="glodrik-mono"
                  validated={name && !nameOk && !ns ? "error" : "default"}
                />
                {name && !nameOk && !ns && (
                  <FormHelperText>
                    <HelperText>
                      <HelperTextItem variant="error">
                        Lowercase letters, digits and _, starting with a letter; at least two.
                      </HelperTextItem>
                    </HelperText>
                  </FormHelperText>
                )}
              </FormGroup>
              <FormGroup
                label="Owner"
                isRequired
                fieldId="ns-owner"
                labelHelp={
                  <FieldHelp label="Owner">
                    The team (or the whole organization) whose editors publish into it. Everyone in
                    the organization sees and installs an organization's namespace.
                  </FieldHelp>
                }
              >
                <OwnerSelect id="ns-owner" owners={owners} value={owner} onChange={setOwner} />
              </FormGroup>
              <FormGroup label="Description" fieldId="ns-description" className="glodrik-form-wide">
                <TextArea
                  id="ns-description"
                  value={description}
                  onChange={(_e, v) => setDescription(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
              <FormGroup
                label="Links"
                fieldId="ns-links"
                className="glodrik-form-wide"
                labelHelp={
                  <FieldHelp label="Links">One per line: a name, then the URL. Up to 10.</FieldHelp>
                }
              >
                <TextArea
                  id="ns-links"
                  value={links}
                  onChange={(_e, v) => setLinks(v)}
                  resizeOrientation="vertical"
                  rows={3}
                  className="glodrik-mono"
                  validated={parsed.bad ? "error" : "default"}
                />
                {parsed.bad && (
                  <FormHelperText>
                    <HelperText>
                      <HelperTextItem variant="error">
                        Not a name and an http(s) URL: {parsed.bad}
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
              {ns ? "Save changes" : "Create namespace"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
