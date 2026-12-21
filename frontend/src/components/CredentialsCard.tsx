// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A template's credentials: its machine credential (docs: design/credentials-and-jump-hosts.md), its vault
// credentials with the team's and organization's defaults its jobs also get (design/vault.md) and its application
// credentials, each a link to it in the credentials' list.
import { api, type Credential, type Template } from "../api";
import { vaultDefaults } from "../credentials";
import { useOwners } from "../owners";
import { CredentialLink } from "./CredentialIcon";
import { Card, Row } from "./DetailCard";
import { useLoad } from "./useLoad";
import { VaultCredentialList } from "./VaultCredentialsPick";

export function CredentialsCard({
  t,
  organizationId,
  onEdit,
}: {
  t: Template;
  organizationId: string;
  onEdit?: () => void;
}) {
  const creds = useLoad(
    (s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s),
    [organizationId],
  );
  const owners = useOwners();
  const none = <span className="glodrik-muted">none</span>;
  const link = (id: string) => {
    const c = creds.data?.find((x) => x.id === id);
    return c ? (
      <CredentialLink key={id} c={c} />
    ) : (
      <span key={id} className="glodrik-muted">
        {creds.data ? "not visible to you" : "…"}
      </span>
    );
  };
  const links = (ids: string[]) =>
    ids.length ? <div className="glodrik-card-list">{ids.map(link)}</div> : none;

  return (
    <Card title="Credentials" onEdit={onEdit}>
      <Row term="Machine">{t.credential_id ? link(t.credential_id) : none}</Row>
      <Row term="Vault">
        <VaultCredentialList
          own={t.vault_credential_ids}
          creds={creds.data}
          none="none"
          defaults={vaultDefaults(
            owners.team(t.team_id),
            owners.organizations.find((o) => o.id === organizationId),
          )}
          fromTag={(from) => owners.inheritedTag(from, t.team_id, organizationId)}
        />
      </Row>
      <Row term="Application">{links(t.application_credential_ids)}</Row>
    </Card>
  );
}
