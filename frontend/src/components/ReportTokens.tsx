/** Reporting tokens: the teams' tokens for external runs, which the glodrik.report collection's callback plugin
 * reports with (docs: design/external-runs.md). Team admins (and organization admins) create and revoke them; a
 * token's value is shown once, with how to set up a controller. */
import { useState } from "react";
import {
  Alert, Button, CodeBlock, CodeBlockAction, CodeBlockCode, Content, Form, FormGroup, FormSelect, FormSelectOption,
  Modal, ModalBody, ModalFooter, ModalHeader, TextInput, Toolbar, ToolbarContent, ToolbarItem,
} from "@patternfly/react-core";
import { ActionsColumn, Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, type Organization, type ReportToken, type Team } from "../api";
import { ConfirmModal } from "./ConfirmModal";
import { CopyButton } from "./CopyButton";
import { formatTime } from "./format";
import { useLoad } from "./useLoad";

/** What a controller needs: the collection from this Glodrik, and the environment the plugin reads. */
export function setupSnippet(origin: string, token: string): string {
  return [
    `ansible-galaxy collection install ${origin}/api/external/collection`,
    `export GLODRIK_REPORT_URL=${origin}`,
    `export GLODRIK_REPORT_TOKEN=${token}`,
    "export ANSIBLE_CALLBACKS_ENABLED=glodrik.report.report",
  ].join("\n");
}

export function ReportTokens({ org, teams }: { org: Organization; teams: Team[] }) {
  const tokens = useLoad((s) => api.get<ReportToken[]>(`/report-tokens?organization=${org.id}`, s), [org.id]);
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<ReportToken | null>(null);
  const adminTeams = teams.filter((t) => can(t, "admin"));
  const teamName = (id: string) => teams.find((t) => t.id === id)?.name ?? "–";
  return (
    <>
      <Content component="p" className="glodrik-muted">
        Playbooks run elsewhere, with ansible-playbook on a controller of your own, show up as external runs when the
        glodrik.report collection reports them: with their full output, host results and notifications, in the
        token's team. A token can only report runs. Team admins create them here.
      </Content>
      {tokens.error && <Alert variant="danger" isInline title={tokens.error} />}
      {adminTeams.length > 0 && (
        <Toolbar><ToolbarContent><ToolbarItem>
          <Button onClick={() => setCreating(true)}>New reporting token</Button>
        </ToolbarItem></ToolbarContent></Toolbar>
      )}
      <div className="glodrik-panel">
        <Table aria-label="Reporting tokens" variant="compact">
          <Thead><Tr><Th>Name</Th><Th>Team</Th><Th>Created</Th><Th>Last used</Th><Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {(tokens.data ?? []).map((t) => (
              <Tr key={t.id}>
                <Td dataLabel="Name">{t.name}</Td>
                <Td dataLabel="Team">{teamName(t.team_id)}</Td>
                <Td dataLabel="Created">{formatTime(t.created_at)}{t.created_by && <span className="glodrik-muted"> by {t.created_by}</span>}</Td>
                <Td dataLabel="Last used">{t.last_used_at ? formatTime(t.last_used_at) : "never"}</Td>
                <Td isActionCell>
                  <ActionsColumn items={[{ title: "Revoke", isDanger: true, onClick: () => setRevoking(t) }]} />
                </Td>
              </Tr>
            ))}
            {tokens.data && !tokens.data.length && (
              <Tr><Td colSpan={5} className="glodrik-muted">No reporting tokens{adminTeams.length ? " yet" : " of teams you're an admin of"}.</Td></Tr>
            )}
          </Tbody>
        </Table>
      </div>
      {creating && <NewTokenModal teams={adminTeams} onClose={() => setCreating(false)} onMade={tokens.reload} />}
      {revoking && (
        <ConfirmModal title={`Revoke ${revoking.name}?`} confirm="Revoke"
          action={() => api.delete(`/report-tokens/${revoking.id}`)}
          onClose={() => setRevoking(null)} onDone={() => { setRevoking(null); tokens.reload(); }}>
          Controllers using it can't report any more; a run that's reporting now ends as stopped reporting. Its
          runs stay.
        </ConfirmModal>
      )}
    </>
  );
}

function NewTokenModal({ teams, onClose, onMade }: { teams: Team[]; onClose: () => void; onMade: () => void }) {
  const [teamId, setTeamId] = useState(teams[0]?.id ?? "");
  const [name, setName] = useState("");
  const [made, setMade] = useState<ReportToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(await api.post<ReportToken>("/report-tokens", { team_id: teamId, name: name.trim() }));
      onMade();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  const snippet = made?.token ? setupSnippet(window.location.origin, made.token) : "";
  return (
    <Modal isOpen onClose={onClose} variant={made ? "medium" : "small"} aria-labelledby="token-title">
      <ModalHeader labelId="token-title" title={made ? `Reporting token ${made.name}` : "New reporting token"}
        description={made ? "Copy it now: it isn't shown again. Keep it like a password, out of ansible.cfg and git." : undefined} />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
        {made?.token ? (
          <>
            <Content component="p">On the controller, install the collection and set the plugin's environment:</Content>
            <CodeBlock actions={<CodeBlockAction><CopyButton text={snippet} label="setup" /></CodeBlockAction>}>
              <CodeBlockCode>{snippet}</CodeBlockCode>
            </CodeBlock>
            <Content component="p" className="glodrik-muted pf-v6-u-mt-md">
              Or in ansible.cfg: <span className="glodrik-mono">callbacks_enabled = glodrik.report.report</span> under
              [defaults], and <span className="glodrik-mono">url = …</span> under [callback_glodrik_report]; the token
              stays in the environment.
            </Content>
          </>
        ) : (
          <Form id="token-form" onSubmit={(e) => void create(e)}>
            <FormGroup label="Team" fieldId="t-team" isRequired>
              <FormSelect id="t-team" value={teamId} onChange={(_e, v) => setTeamId(v)}>
                {teams.map((t) => <FormSelectOption key={t.id} value={t.id} label={t.name} />)}
              </FormSelect>
            </FormGroup>
            <FormGroup label="Name" fieldId="t-name" isRequired>
              <TextInput id="t-name" value={name} onChange={(_e, v) => setName(v)} maxLength={127} autoFocus
                placeholder="e.g. the controller's name" />
            </FormGroup>
          </Form>
        )}
      </ModalBody>
      <ModalFooter>
        {made ? <Button onClick={onClose}>Done</Button> : (
          <>
            <Button type="submit" form="token-form" isLoading={busy} isDisabled={busy || !teamId || !name.trim()}>Create token</Button>
            <Button variant="link" onClick={onClose}>Cancel</Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
