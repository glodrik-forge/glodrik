// The Organization page's default machine credentials: the organization's, and each team's (docs:
// design/credentials-and-jump-hosts.md). Hosts that get no credential from their host, groups or template get
// their template's team's default, else the organization's. Organization and team admins change them here.
import { useState } from "react";
import { Alert, Content, FormGroup } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, type Credential, type Organization, type Team } from "../api";
import type { Owners } from "../owners";
import { MachineCredentialSelect } from "./MachineCredentialSelect";
import { CredentialLink } from "./CredentialIcon";
import { useLoad } from "./useLoad";

export function DefaultCredentials({ org, teams, owners, onChange }: {
  org: Organization; teams: Team[]; owners: Owners; onChange: () => void;
}) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s), [org.id]);
  const [error, setError] = useState<string | null>(null);
  const shown = (id: string | null) => {
    if (!id) return null;
    const c = creds.data?.find((x) => x.id === id);
    return c ? <CredentialLink c={c} /> : "not visible to you";
  };

  async function save(path: string, id: string) {
    setError(null);
    try {
      await api.patch(path, { default_credential_id: id || null });
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }

  return (
    <>
      <Content component="p" className="glodrik-muted">
        A job's hosts get their machine credential from the host, else from their groups, else from the template.
        Hosts without any get the template's team's default, else the organization's. Changes apply to the next jobs.
      </Content>
      {(error || creds.error) && <Alert variant="danger" isInline title={error ?? creds.error} />}
      <FormGroup label="The organization's default" fieldId="org-default-credential" className="glodrik-narrow-field">
        <MachineCredentialSelect id="org-default-credential" creds={creds.data} value={org.default_credential_id ?? ""}
          current={org.default_credential_id} owners={owners} owner={null} none="None" isDisabled={!can(org, "admin")}
          onChange={(v) => void save(`/organizations/${org.id}`, v)} />
      </FormGroup>
      <div className="glodrik-panel">
        <Table aria-label="Teams' default credentials" variant="compact">
          <Thead><Tr><Th>Team</Th><Th>Default credential</Th><Th>Its hosts without one get</Th></Tr></Thead>
          <Tbody>
            {teams.map((t) => (
              <Tr key={t.id}>
                <Td dataLabel="Team">{t.name}</Td>
                <Td dataLabel="Default credential">
                  <MachineCredentialSelect id={`team-default-${t.id}`} creds={creds.data} value={t.default_credential_id ?? ""}
                    current={t.default_credential_id} owners={owners} owner={t.id} none="None: the organization's"
                    isDisabled={!can(t, "admin")} label={`Default credential of ${t.name}`}
                    onChange={(v) => void save(`/teams/${t.id}`, v)} />
                </Td>
                <Td dataLabel="Its hosts without one get">
                  {shown(t.default_credential_id ?? org.default_credential_id)
                    ?? <span className="glodrik-muted">nothing: they can't be reached</span>}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      </div>
    </>
  );
}
