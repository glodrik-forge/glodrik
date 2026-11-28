// A template's credentials: its machine credential (docs: design/credentials-and-jump-hosts.md), its vault
// credentials and its application credentials, each a link to it in the credentials' list.
import { api, type Credential, type Template } from "../api";
import { Card, KindLink, Row } from "./DetailCard";
import { useLoad } from "./useLoad";

export function CredentialsCard({ t, organizationId, onEdit }: {
  t: Template; organizationId: string; onEdit?: () => void;
}) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s), [organizationId]);
  const none = <span className="glodrik-muted">none</span>;
  const link = (id: string) => {
    const c = creds.data?.find((x) => x.id === id);
    return c ? <KindLink key={id} kind="credential" to={`/credentials?q=${encodeURIComponent(c.name)}`}>{c.name}</KindLink>
      : <span key={id} className="glodrik-muted">{creds.data ? "not visible to you" : "…"}</span>;
  };
  const links = (ids: string[]) => (ids.length ? <div className="glodrik-card-list">{ids.map(link)}</div> : none);

  return (
    <Card title="Credentials" onEdit={onEdit}>
      <Row term="Machine">{t.credential_id ? link(t.credential_id) : none}</Row>
      <Row term="Vault">{links(t.vault_credential_ids)}</Row>
      <Row term="Application">{links(t.application_credential_ids)}</Row>
    </Card>
  );
}
