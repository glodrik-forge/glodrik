// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The user's personal API tokens, for the glodrik CLI and scripts (docs: design/cli-and-test-runs.md): with the
 * user's permissions, until they expire or are revoked. A new token is shown once, with how to sign in the CLI. */
import { useState } from "react";
import {
  Alert, Button, CodeBlock, CodeBlockAction, CodeBlockCode, Content, Form, FormGroup, FormSelect, FormSelectOption,
  Modal, ModalBody, ModalFooter, ModalHeader, TextInput,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api } from "../api";
import { CopyButton } from "./CopyButton";
import { formatTime } from "./format";
import { useLoad } from "./useLoad";
import { useSort } from "../components/useSort";

interface ApiToken {
  id: string; name: string; created_at: string; expires_at: string | null; last_used_at: string | null; token?: string;
}

const EXPIRY = [{ days: 30, label: "30 days" }, { days: 90, label: "90 days" }, { days: 365, label: "a year" },
  { days: 0, label: "never" }];

/** How a developer starts: the CLI from this Glodrik, signed in with the token. */
export function cliSnippet(origin: string): string {
  return [
    `curl -fsSLo ~/.local/bin/glodrik ${origin}/api/cli/glodrik.pyz && chmod +x ~/.local/bin/glodrik`,
    `glodrik login --url ${origin}`,
  ].join("\n");
}

export function ApiTokensModal({ onClose }: { onClose: () => void }) {
  const tokens = useLoad((s) => api.get<ApiToken[]>("/me/tokens", s), []);
  const { sorted, th } = useSort(tokens.data ?? [], {
    name: (t) => t.name, created: (t) => -new Date(t.created_at).getTime(),
    expires: (t) => (t.expires_at ? new Date(t.expires_at).getTime() : null),
    last: (t) => (t.last_used_at ? -new Date(t.last_used_at).getTime() : null),
  });
  const [name, setName] = useState("");
  const [days, setDays] = useState(90);
  const [made, setMade] = useState<ApiToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(await api.post<ApiToken>("/me/tokens", { name: name.trim(), expires_days: days || null }));
      setName("");
      tokens.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  async function revoke(t: ApiToken) {
    setError(null);
    try {
      await api.delete(`/me/tokens/${t.id}`);
      tokens.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const snippet = cliSnippet(window.location.origin);
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="tokens-title">
      <ModalHeader title="API tokens" labelId="tokens-title"
        description="For the glodrik CLI and your scripts: a token can do what you can, until it expires or you revoke it." />
      <ModalBody>
        {(error || tokens.error) && <Alert variant="danger" isInline isPlain title={error ?? tokens.error} className="pf-v6-u-mb-md" />}
        {made?.token && (
          <Alert variant="success" isInline title={`Token ${made.name}: copy it now, it isn't shown again`} className="pf-v6-u-mb-md">
            <CodeBlock actions={<CodeBlockAction><CopyButton text={made.token} label="token" /></CodeBlockAction>}>
              <CodeBlockCode>{made.token}</CodeBlockCode>
            </CodeBlock>
            <Content component="p" className="pf-v6-u-mt-sm">The CLI, from this Glodrik (Python 3.11 or later); login asks for the token:</Content>
            <CodeBlock actions={<CodeBlockAction><CopyButton text={snippet} label="commands" /></CodeBlockAction>}>
              <CodeBlockCode>{snippet}</CodeBlockCode>
            </CodeBlock>
          </Alert>
        )}
        <Table aria-label="API tokens" variant="compact">
          <Thead><Tr><Th sort={th("name")}>Name</Th><Th sort={th("created")}>Created</Th><Th sort={th("expires")}>Expires</Th><Th sort={th("last")}>Last used</Th><Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {sorted.map((t) => {
              const expired = t.expires_at !== null && new Date(t.expires_at) < new Date();
              return (
                <Tr key={t.id}>
                  <Td dataLabel="Name">{t.name}</Td>
                  <Td dataLabel="Created">{formatTime(t.created_at)}</Td>
                  <Td dataLabel="Expires">{t.expires_at ? formatTime(t.expires_at) : "never"}{expired && <span className="glodrik-danger-text"> (expired)</span>}</Td>
                  <Td dataLabel="Last used">{t.last_used_at ? formatTime(t.last_used_at) : "never"}</Td>
                  <Td isActionCell>
                    <Button variant="link" isDanger isInline aria-label={`Revoke ${t.name}`} onClick={() => void revoke(t)}>Revoke</Button>
                  </Td>
                </Tr>
              );
            })}
            {tokens.data && !tokens.data.length && <Tr><Td colSpan={5} className="glodrik-muted">No tokens yet.</Td></Tr>}
          </Tbody>
        </Table>
        <Form id="token-form" onSubmit={(e) => void create(e)} isHorizontal className="pf-v6-u-mt-lg">
          <FormGroup label="Name" fieldId="pat-name" isRequired>
            <TextInput id="pat-name" value={name} onChange={(_e, v) => setName(v)} maxLength={127}
              placeholder="e.g. laptop or ci-pipeline" />
          </FormGroup>
          <FormGroup label="Expires after" fieldId="pat-expiry">
            <FormSelect id="pat-expiry" value={String(days)} onChange={(_e, v) => setDays(Number(v))}>
              {EXPIRY.map((x) => <FormSelectOption key={x.days} value={String(x.days)} label={x.label} />)}
            </FormSelect>
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="token-form" isLoading={busy} isDisabled={busy || !name.trim()}>Create token</Button>
        <Button variant="link" onClick={onClose}>Close</Button>
      </ModalFooter>
    </Modal>
  );
}
