// A template's credentials: its machine credential (docs: design/credentials-and-jump-hosts.md), the default its
// hosts fall back to, and where each host of the inventory gets its credential from, each source in its own colour
// (the template is below hosts and groups, unlike in AAP, so this is worth seeing); and its vault credentials.
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { ExpandableSection, Label } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, type Credential, type Group, type Host, type Template } from "../api";
import { defaultCredential, FROM_LABEL, resolveCredential, type CredentialFrom } from "../credentials";
import type { Owners } from "../owners";
import { Card, Row } from "./DetailCard";
import { useLoad } from "./useLoad";

const ORDER: CredentialFrom[] = ["host", "group", "template", "team", "organization", "none"];
const COLOR: Record<CredentialFrom, "blue" | "teal" | "orange" | "grey" | "red"> = {
  host: "blue", group: "teal", template: "orange", team: "grey", organization: "grey", none: "red",
};

export function FromLabel({ from, group }: { from: CredentialFrom; group?: string }) {
  return <Label color={COLOR[from]} isCompact>{from === "group" && group ? `group ${group}` : FROM_LABEL[from]}</Label>;
}

export function CredentialsCard({ t, organizationId, owners, onEdit }: {
  t: Template; organizationId: string; owners: Owners; onEdit?: () => void;
}) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${organizationId}`, s), [organizationId]);
  // Hosts and groups of an inventory the user may not see: then only the defaults show.
  const hosts = useLoad((s) => api.get<Host[]>(`/inventories/${t.inventory_id}/hosts`, s).catch(() => null), [t.inventory_id]);
  const groups = useLoad((s) => api.get<Group[]>(`/inventories/${t.inventory_id}/groups`, s).catch(() => null), [t.inventory_id]);
  const [open, setOpen] = useState(false);
  const team = owners.team(t.team_id);
  const org = owners.organizations.find((o) => o.id === organizationId);
  const name = (id: string | null) => (id ? creds.data?.find((c) => c.id === id)?.name ?? "not visible to you" : null);
  const fallback = defaultCredential(t.credential_id, team?.default_credential_id ?? null, org?.default_credential_id ?? null);
  const resolved = useMemo(() => (hosts.data && groups.data
    ? hosts.data.map((h) => ({ host: h, ...resolveCredential(h, groups.data!, fallback) })) : null),
  [hosts.data, groups.data, fallback.credentialId, fallback.from]); // eslint-disable-line react-hooks/exhaustive-deps
  const counts = ORDER.map((from) => ({ from, n: resolved?.filter((r) => r.from === from).length ?? 0 })).filter((c) => c.n > 0);
  const none = <span className="glodrik-muted">none</span>;

  return (
    <Card title="Credentials" onEdit={onEdit} after={resolved && resolved.length > 0 && (
      <ExpandableSection toggleText={open ? "Hide hosts" : `Show the ${resolved.length} host${resolved.length === 1 ? "" : "s"}`}
        isExpanded={open} onToggle={(_e, v) => setOpen(v)}>
        <Table aria-label="Credential per host" variant="compact">
          <Thead><Tr><Th>Host</Th><Th>Credential</Th><Th>From</Th></Tr></Thead>
          <Tbody>
            {resolved.map((r) => (
              <Tr key={r.host.id}>
                <Td dataLabel="Host"><Link to={`/inventories/${t.inventory_id}/hosts/${r.host.id}`}>{r.host.name}</Link></Td>
                <Td dataLabel="Credential">{name(r.credentialId) ?? none}</Td>
                <Td dataLabel="From"><FromLabel from={r.from} group={r.group} /></Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        <p className="glodrik-muted glodrik-small">
          Every host of the inventory; the limit and the plays decide which a job reaches. The first set wins: host,
          groups, template, team, organization.
        </p>
      </ExpandableSection>
    )}>
      <Row term="Template">{name(t.credential_id) ?? none}</Row>
      <Row term="Otherwise">
        {fallback.from === "team" || fallback.from === "organization"
          ? <>{name(fallback.credentialId)} <span className="glodrik-muted glodrik-small">the {FROM_LABEL[fallback.from]}</span></>
          : fallback.from === "template" ? <span className="glodrik-muted">the template's, before any default</span>
            : <span className="glodrik-muted">no default: hosts without a credential can't be reached</span>}
      </Row>
      <Row term="Hosts">
        {resolved === null ? (hosts.data === null || groups.data === null
          ? <span className="glodrik-muted">the inventory isn't visible to you</span> : "…")
          : !resolved.length ? <span className="glodrik-muted">the inventory has no hosts</span> : (
            <span className="glodrik-tags">
              {counts.map((c) => <span key={c.from} className="glodrik-tag-count"><FromLabel from={c.from} /> {c.n}</span>)}
            </span>
          )}
      </Row>
      <Row term="Vault">
        {t.vault_credential_ids.length ? (
          <span className="glodrik-tags">
            {t.vault_credential_ids.map((id) => {
              const c = creds.data?.find((x) => x.id === id);
              return <span key={id}>{c ? <>{c.name} <span className="glodrik-muted glodrik-small">{c.username || "default"}</span></>
                : "not visible to you"}</span>;
            })}
          </span>
        ) : none}
      </Row>
    </Card>
  );
}
