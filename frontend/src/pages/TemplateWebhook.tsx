// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Launch by webhook, on the template's Permissions tab (docs: design/templates.md, "Launch by webhook"): the secrets
// (WebhookSecrets, as a project's sync on push), each with its source and, for a git server, the credential that
// reports each job's result to the commit. Its jobs run for the template's team.

import { FormGroup } from "@patternfly/react-core";
import {
  api,
  type Credential,
  can,
  type Project,
  type Template,
  type TemplateWebhook,
  type WebhookSecret,
  type WebhookSource,
} from "../api";
import { CredentialLink, credentialOption } from "../components/CredentialIcon";
import { Row } from "../components/DetailCard";
import { FieldHelp, MenuSelect } from "../components/FormCard";
import { useLoad } from "../components/useLoad";
import { type SecretExtra, WebhookSecrets } from "../components/WebhookSecrets";
import { useOwners } from "../owners";
import { GIT_SOURCES, SECRET_USE, WEBHOOK_SOURCES } from "../webhooks";

const isGit = (source: string | null | undefined) => GIT_SOURCES.includes(source as WebhookSource);

export function TemplateWebhookCard({
  t,
  project,
  onChange,
}: {
  t: Template;
  project: Project | null | undefined;
  onChange: () => void;
}) {
  const owners = useOwners();
  const organizationId = owners.team(t.team_id)?.organization_id;
  const hooks = useLoad(
    (s) => api.get<TemplateWebhook>(`/templates/${t.id}/webhook-secrets`, s),
    [t.id, t.webhook_enabled],
  );
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const h = hooks.data;
  const byId = new Map((creds.data ?? []).map((c) => [c.id, c]));
  const sources = (Object.keys(WEBHOOK_SOURCES) as WebhookSource[]).filter(
    (k) => k === "generic" || project?.kind === "git",
  );
  const reports = (w: WebhookSecret) => {
    if (!isGit(w.source)) return <span className="glodrik-muted">–</span>;
    if (!w.credential_id) return <span className="glodrik-muted">No</span>;
    const c = byId.get(w.credential_id);
    return c ? (
      <CredentialLink c={c} />
    ) : (
      <span className="glodrik-muted">a credential not visible to you</span>
    );
  };
  const extra: SecretExtra = {
    initial: (w) => ({ source: w?.source ?? "generic", credential_id: w?.credential_id ?? null }),
    fields: (v, set, w) => {
      const scm = (creds.data ?? []).filter(
        (c) => c.kind === "scm" && (can(c, "use") || c.id === w?.credential_id),
      );
      return (
        <>
          <FormGroup
            label="Source"
            fieldId="w-source"
            labelHelp={
              <FieldHelp label="Source">
                Who calls with this secret. Any system, such as NetBox or Satellite: each call
                launches the template; its JSON body's keys answer the survey and, if the template
                prompts for them, give extra variables. A git server: a push to the template's
                branch, or an opened or updated pull request from the same repository, launches it
                at that commit.
              </FieldHelp>
            }
          >
            <MenuSelect
              id="w-source"
              value={v.source ?? "generic"}
              onChange={(source) =>
                set({ source, credential_id: isGit(source) ? v.credential_id : null })
              }
              options={sources.map((k) => ({ value: k, label: WEBHOOK_SOURCES[k] }))}
            />
          </FormGroup>
          {isGit(v.source) && (
            <FormGroup
              label="Report result to git server"
              fieldId="w-credential"
              labelHelp={
                <FieldHelp label="Report result to git server">
                  A source control credential whose token may set commit statuses: the git server
                  shows the job as pending, then passed or failed, at the commit, with a link to it.
                </FieldHelp>
              }
            >
              <MenuSelect
                id="w-credential"
                value={v.credential_id ?? ""}
                onChange={(id) => set({ ...v, credential_id: id || null })}
                options={[
                  { value: "", label: "No" },
                  ...scm.map((c) =>
                    credentialOption(
                      c,
                      c.name,
                      c.id === w?.credential_id ? undefined : owners.whyNot(c, t.team_id),
                      owners.ownerTag(c),
                    ),
                  ),
                ]}
              />
            </FormGroup>
          )}
        </>
      );
    },
    columns: [
      { title: "Source", cell: (w) => WEBHOOK_SOURCES[w.source ?? "generic"] },
      { title: "Reports result", cell: reports },
    ],
    made: (w) => (
      <li>
        <span className="glodrik-muted">Send it</span>
        <span className="glodrik-break">{SECRET_USE[w.source ?? "generic"]}</span>
        <span />
      </li>
    ),
  };
  return (
    <WebhookSecrets
      base={`/templates/${t.id}`}
      hooks={hooks}
      admin={can(t, "admin")}
      kind="template"
      who="calling system"
      calls="Calls"
      off={
        h && !h.webhook_enabled
          ? "Webhooks are off: calls are refused. Turn them on with Edit template."
          : null
      }
      extra={extra}
      onChange={onChange}
    >
      {h && (
        <dl className="glodrik-card-rows glodrik-card-rows-flat">
          <Row term="Runs as">
            <span className="glodrik-tag">{owners.teamLabel(t.team_id)}</span>
          </Row>
        </dl>
      )}
    </WebhookSecrets>
  );
}
