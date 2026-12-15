// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Editing the organization, and creating and editing its teams and groups: pages of their own on the project form's
// blueprint (AGENTS.md, "Page frame"; docs: design/users-and-permissions.md). One form: a name and a description;
// a group also its directory groups.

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
import { api, type Organization, type Team, type UserGroup } from "../api";
import { type Crumb, useBreadcrumb } from "../breadcrumb";
import { FieldHelp, Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { directoryGroups } from "../organization";
import "./project-form.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

interface Named {
  name: string;
  description: string;
  directory_groups?: string[];
}

/** The organization's name and description (/organization/edit). */
export function OrganizationFormPage() {
  const { current: org, reload } = useOrg();
  if (!org) return null;
  return (
    <NamedForm
      kind="organization"
      title="Edit organization"
      initial={org}
      back="/organization"
      crumbs={[{ label: org.name, to: "/organization" }, { label: "Edit" }]}
      save={async (v) => {
        await api.patch<Organization>(`/organizations/${org.id}`, v);
        reload();
        return "/organization";
      }}
    />
  );
}

/** A new organization (/organization/new), for system admins; it becomes the one shown. */
export function NewOrganizationPage() {
  const { reload, select } = useOrg();
  return (
    <NamedForm
      kind="organization"
      title="New organization"
      back="/organization"
      crumbs={[{ label: "New organization" }]}
      save={async (v) => {
        const saved = await api.post<Organization>("/organizations", v);
        select(saved.id);
        reload();
        return "/organization";
      }}
    />
  );
}

/** A team of the current organization (/teams/new, /teams/{id}/edit). */
export function TeamFormPage() {
  const { id } = useParams();
  const { current: org, reload } = useOrg();
  const team = useLoad(
    (s) => (id ? api.get<Team>(`/teams/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(team);
  if (failed) return <ErrorPage {...failed} />;
  if (!org || (id && !team.data)) return <Loading error={team.error} />;
  const t = team.data;
  return (
    <NamedForm
      key={t?.id ?? "new"}
      kind="team"
      title={t ? "Edit team" : "New team"}
      initial={t}
      back={t ? `/teams/${t.id}` : "/organization?tab=teams"}
      crumbs={
        t ? [{ label: t.name, to: `/teams/${t.id}` }, { label: "Edit" }] : [{ label: "New team" }]
      }
      save={async (v) => {
        const saved = t
          ? await api.patch<Team>(`/teams/${t.id}`, v)
          : await api.post<Team>("/teams", { ...v, organization_id: org.id });
        reload();
        return `/teams/${saved.id}`;
      }}
    />
  );
}

/** A group of the current organization (/groups/new, /groups/{id}/edit). */
export function UserGroupFormPage() {
  const { id } = useParams();
  const { current: org } = useOrg();
  const group = useLoad(
    (s) => (id ? api.get<UserGroup>(`/groups/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  const failed = failedLoad(group);
  if (failed) return <ErrorPage {...failed} />;
  if (!org || (id && !group.data)) return <Loading error={group.error} />;
  const g = group.data;
  return (
    <NamedForm
      key={g?.id ?? "new"}
      kind="group"
      title={g ? "Edit group" : "New group"}
      initial={g}
      directory
      back={g ? `/groups/${g.id}` : "/organization?tab=groups"}
      crumbs={
        g ? [{ label: g.name, to: `/groups/${g.id}` }, { label: "Edit" }] : [{ label: "New group" }]
      }
      save={async (v) => {
        const saved = g
          ? await api.patch<UserGroup>(`/groups/${g.id}`, v)
          : await api.post<UserGroup>("/groups", { ...v, organization_id: org.id });
        return `/groups/${saved.id}`;
      }}
    />
  );
}

function Loading({ error }: { error: string | null }) {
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

function NamedForm({
  kind,
  title,
  initial,
  directory,
  back,
  crumbs,
  save,
}: {
  kind: "organization" | "team" | "group";
  title: string;
  initial?: Named;
  directory?: boolean;
  back: string;
  crumbs: Crumb[];
  save: (v: Named) => Promise<string>;
}) {
  const navigate = useNavigate();
  const [name, setName] = useState(initial?.name ?? "");
  const [description, setDescription] = useState(initial?.description ?? "");
  const [dirs, setDirs] = useState((initial?.directory_groups ?? []).join("\n"));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  useBreadcrumb(crumbs);

  async function submit(e: React.FormEvent) {
    e.preventDefault();
    if (!name.trim() || busy) return;
    setBusy(true);
    setError(null);
    try {
      navigate(
        await save({
          name: name.trim(),
          description: description.trim(),
          ...(directory ? { directory_groups: directoryGroups(dirs) } : {}),
        }),
      );
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind={kind}>{title}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form
          id={`${kind}-form`}
          onSubmit={submit}
          className="glodrik-form-main glodrik-form-narrow"
        >
          {error && <Alert variant="danger" isInline title={error} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="o-name" className="glodrik-form-wide">
                <TextInput
                  id="o-name"
                  value={name}
                  onChange={(_e, v) => setName(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!initial}
                />
              </FormGroup>
              <FormGroup label="Description" fieldId="o-description" className="glodrik-form-wide">
                <TextArea
                  id="o-description"
                  value={description}
                  onChange={(_e, v) => setDescription(v)}
                  maxLength={500}
                  resizeOrientation="vertical"
                  rows={2}
                />
              </FormGroup>
            </div>
          </Section>
          {directory && (
            <Section title="Single sign-on">
              <div className="glodrik-form-grid">
                <FormGroup
                  label="Directory groups"
                  fieldId="o-directory"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Directory groups">
                      The single sign-on provider's groups, as in its groups claim (Keycloak's
                      linux-ops or /it/linux-ops), one per line: their members are in this group.
                      Updated at every sign-in; members added by hand stay.
                    </FieldHelp>
                  }
                >
                  <TextArea
                    id="o-directory"
                    value={dirs}
                    onChange={(_e, v) => setDirs(v)}
                    rows={3}
                    className="glodrik-mono"
                    resizeOrientation="vertical"
                    autoCapitalize="none"
                    spellCheck={false}
                  />
                </FormGroup>
              </div>
            </Section>
          )}
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !name.trim()}>
              {initial ? "Save changes" : `Create ${kind}`}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}
