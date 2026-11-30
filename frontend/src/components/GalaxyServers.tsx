import { useState } from "react";
import { Alert, Button, Content, Flex, FlexItem } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, usableBy, type Credential, type Organization } from "../api";
import { useLoad } from "./useLoad";
import { CredentialLink, credentialOption } from "./CredentialIcon";
import { MenuSelect } from "./FormCard";

/** The organization's Galaxy and Automation Hub servers, in order: credentials of kind galaxy. Syncs install
 * projects' requirements from them (docs: design/projects.md). Organization admins edit the list. */
export function GalaxyServers({ org, onChange }: { org: Organization; onChange: () => void }) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s), [org.id]);
  const [adding, setAdding] = useState("");
  const [error, setError] = useState<string | null>(null);
  const admin = can(org, "admin");
  const galaxy = (creds.data ?? []).filter((c) => c.kind === "galaxy");
  const byId = Object.fromEntries(galaxy.map((c) => [c.id, c]));
  const ids = org.galaxy_credential_ids;

  async function save(next: string[]) {
    setError(null);
    try {
      await api.patch(`/organizations/${org.id}`, { galaxy_credential_ids: next });
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const move = (i: number, d: number) => {
    const next = [...ids];
    [next[i], next[i + d]] = [next[i + d], next[i]];
    void save(next);
  };
  const addable = galaxy.filter((c) => !ids.includes(c.id) && can(c, "use") && usableBy(c, null));

  return (
    <>
      <Content component="p" className="glodrik-muted">
        Syncs install the collections and roles of projects' requirements files from these servers, in this order.
        Without any, ansible-galaxy uses galaxy.ansible.com. Servers are credentials of the type Galaxy.
      </Content>
      {(error || creds.error) && <Alert variant="danger" isInline title={error ?? creds.error} />}
      {ids.length > 0 && (
        <Table aria-label="Galaxy servers" variant="compact">
          <Thead><Tr><Th>#</Th><Th>Credential</Th><Th>URL</Th><Th>Token</Th><Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {ids.map((id, i) => {
              const c = byId[id];
              return (
                <Tr key={id}>
                  <Td dataLabel="#">{i + 1}</Td>
                  <Td dataLabel="Credential">{c ? <CredentialLink c={c} /> : "not visible to you"}</Td>
                  <Td dataLabel="URL" className="glodrik-mono">{c?.url ?? "–"}</Td>
                  <Td dataLabel="Token">{c ? (c.has_password ? "stored" : "none") : "–"}</Td>
                  <Td isActionCell>
                    {admin && (
                      <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                        <Button variant="link" isInline isDisabled={i === 0} onClick={() => move(i, -1)}>Up</Button>
                        <Button variant="link" isInline isDisabled={i === ids.length - 1} onClick={() => move(i, 1)}>Down</Button>
                        <Button variant="link" isInline isDanger onClick={() => void save(ids.filter((x) => x !== id))}>Remove</Button>
                      </Flex>
                    )}
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      )}
      {admin && (
        <div className="glodrik-narrow-field pf-v6-u-mt-md">
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
            <FlexItem grow={{ default: "grow" }}>
              <MenuSelect id="galaxy-add" ariaLabel="Add a Galaxy server" value={adding} onChange={setAdding} isDisabled={!addable.length}
                placeholder={addable.length ? "Add a Galaxy credential" : "No other Galaxy credentials"}
                options={addable.map((c) => credentialOption(c, `${c.name}: ${c.url}`))} />
            </FlexItem>
            <Button variant="secondary" isDisabled={!adding} onClick={() => { void save([...ids, adding]); setAdding(""); }}>Add</Button>
          </Flex>
        </div>
      )}
    </>
  );
}
