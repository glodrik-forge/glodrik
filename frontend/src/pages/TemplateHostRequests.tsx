// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Host requests, on the template's Permissions tab beside its webhook (docs: design/host-requests.md): where hosts
// send them, how they prove who they are (admins change it, as webhook secrets), and where their jobs connect. Its
// jobs run for the template's team. Turned on and off in the template's form.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  TextInput,
  Title,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import {
  api,
  type Credential,
  can,
  type HostMatchRule,
  type Template,
  type TemplateHostRequests,
} from "../api";
import { CopyButton } from "../components/CopyButton";
import { CredentialLink, credentialOption } from "../components/CredentialIcon";
import { Row } from "../components/DetailCard";
import { FieldHelp, HelpCheckbox, Helper, MenuSelect } from "../components/FormCard";
import { useLoad } from "../components/useLoad";
import { DEFAULT_RULE, MATCH_FIELDS, MAX_RULES, ruleValueProblem } from "../hostRequests";
import { useOwners } from "../owners";

type Auth = TemplateHostRequests["auth"];

export function TemplateHostRequestsCard({ t, onChange }: { t: Template; onChange: () => void }) {
  const owners = useOwners();
  const [editing, setEditing] = useState(false);
  const info = useLoad(
    (s) => api.get<TemplateHostRequests>(`/templates/${t.id}/host-requests`, s),
    [t.id, t.host_requests_enabled],
  );
  const h = info.data;
  const ca = useLoad(
    (s) =>
      h?.ca_id
        ? api.get<Credential>(`/credentials/${h.ca_id}`, s).catch(() => null)
        : Promise.resolve(null),
    [h?.ca_id],
  );
  return (
    <section className="glodrik-panel glodrik-card glodrik-webhooks" aria-label="Host requests">
      <header className="glodrik-card-head glodrik-card-head-tall">
        <Title headingLevel="h2" size="lg">
          Host requests
        </Title>
        {can(t, "admin") && h && (
          <Button variant="secondary" icon={<PencilAltIcon />} onClick={() => setEditing(true)}>
            Edit
          </Button>
        )}
      </header>
      <div className="glodrik-card-body">
        {info.error && <Alert variant="danger" isInline isPlain title={info.error} />}
        {h && !h.enabled && (
          <Alert
            variant="warning"
            isInline
            title="Host requests are off: requests are refused. Turn them on with Edit template."
          />
        )}
        {h?.enabled && !h.url && (
          <Alert
            variant="warning"
            isInline
            title="No host request address yet: set it on the Settings page."
          />
        )}
        {h?.enabled && h.url && !h.ready && (
          <Alert
            variant="warning"
            isInline
            title="The API has no GLODRIK_HOST_REQUEST_SECRET, so it refuses host requests: the host request port isn't set up."
          />
        )}
        {h && (
          <dl className="glodrik-card-rows glodrik-card-rows-flat">
            {h.url && (
              <Row term="Request URL">
                <span className="glodrik-mono glodrik-break">{h.url}</span>
                <CopyButton text={h.url} label="request URL" />
              </Row>
            )}
            <Row term="Runs as">
              <span className="glodrik-tag">{owners.teamLabel(t.team_id)}</span>
            </Row>
            <Row term="Host authentication">
              {h.auth === "certificate" ? (
                <>
                  Client certificate from{" "}
                  {ca.data ? (
                    <CredentialLink c={ca.data} />
                  ) : (
                    <span className="glodrik-muted">a CA credential not visible to you</span>
                  )}
                </>
              ) : (
                <>
                  Token, the host's own: shown once on its page, or handed to it by this template's
                  jobs as <span className="glodrik-mono">glodrik_host_request_token</span>
                </>
              )}
            </Row>
            {h.auth === "certificate" && (
              <Row term="Certificate names the host">
                <ul className="glodrik-plain-list" aria-label="Certificate rules">
                  {h.match.map((r) => (
                    <li key={`${r.field}:${r.value}`}>
                      {MATCH_FIELDS[r.field]}: <span className="glodrik-mono">{r.value}</span>
                    </li>
                  ))}
                </ul>
              </Row>
            )}
            <Row term="Connects to">
              {h.reported_address
                ? "The address the host reports, else the request's"
                : "The inventory's address"}
            </Row>
          </dl>
        )}
      </div>
      {editing && h && (
        <HostRequestsModal
          t={t}
          h={h}
          onClose={() => setEditing(false)}
          onDone={() => {
            setEditing(false);
            info.reload();
            onChange();
          }}
        />
      )}
    </section>
  );
}

/** A template's host request settings: how hosts prove who they are and where their jobs connect. */
function HostRequestsModal({
  t,
  h,
  onClose,
  onDone,
}: {
  t: Template;
  h: TemplateHostRequests;
  onClose: () => void;
  onDone: () => void;
}) {
  const owners = useOwners();
  const organizationId = owners.team(t.team_id)?.organization_id;
  const creds = useLoad(
    (s) =>
      organizationId
        ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
        : Promise.resolve([]),
    [organizationId],
  );
  const [auth, setAuth] = useState<Auth>(h.auth);
  const [caId, setCaId] = useState(h.ca_id ?? "");
  const [rules, setRules] = useState<(HostMatchRule & { key: number })[]>(() =>
    (h.match.length ? h.match : [DEFAULT_RULE]).map((r, key) => ({ ...r, key })),
  );
  const [reported, setReported] = useState(h.reported_address);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const cert = auth === "certificate";
  const valid =
    !cert || (!!caId && rules.length > 0 && rules.every((r) => !ruleValueProblem(r.value)));
  const cas = (creds.data ?? []).filter(
    (c) => c.kind === "ca" && (can(c, "use") || c.id === h.ca_id),
  );
  const setRule = (key: number, patch: Partial<HostMatchRule>) =>
    setRules((rs) => rs.map((r) => (r.key === key ? { ...r, ...patch } : r)));
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.patch(`/templates/${t.id}/host-requests`, {
        auth,
        reported_address: reported,
        ...(cert
          ? {
              ca_id: caId,
              match: rules.map(({ field, value }) => ({ field, value: value.trim() })),
            }
          : {}),
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="medium"
      aria-labelledby="host-requests-title"
    >
      <ModalHeader labelId="host-requests-title" title="Edit host requests" />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <Form id="host-requests-form" onSubmit={(e) => void save(e)}>
          <FormGroup
            label="Host authentication"
            fieldId="hr-auth"
            labelHelp={
              <FieldHelp label="Host authentication">
                How a host proves who it is. Token: its own, shown once on the host's page or handed
                to it by this template's jobs as glodrik_host_request_token. Client certificate: one
                the certificate authority signed, naming the host as a rule below says, such as a
                machine certificate from Active Directory.
              </FieldHelp>
            }
          >
            <MenuSelect
              id="hr-auth"
              value={auth}
              onChange={(v) => setAuth(v as Auth)}
              options={[
                { value: "token", label: "Token" },
                { value: "certificate", label: "Client certificate" },
              ]}
            />
          </FormGroup>
          {cert && (
            <>
              <FormGroup
                label="Certificate authority"
                fieldId="hr-ca"
                isRequired
                labelHelp={
                  <FieldHelp label="Certificate authority">
                    The CA that signs the hosts' client certificates, with its intermediate CAs.
                  </FieldHelp>
                }
              >
                <MenuSelect
                  id="hr-ca"
                  value={caId}
                  onChange={setCaId}
                  options={[
                    { value: "", label: "Choose a CA credential" },
                    ...cas.map((c) =>
                      credentialOption(
                        c,
                        c.name,
                        c.id === h.ca_id ? undefined : owners.whyNot(c, t.team_id),
                        owners.ownerTag(c),
                      ),
                    ),
                  ]}
                />
              </FormGroup>
              <FormGroup
                label="Certificate names the host"
                fieldId="hr-rules"
                isRequired
                labelHelp={
                  <FieldHelp label="Certificate names the host">
                    Where the certificate names the host and what it must say there, with the host's
                    variables as {"{{ name }}"}: inventory_hostname, or one of its own such as{" "}
                    {"{{ glodrik_fqdn }}"} for hosts with short names in the inventory. One matching
                    rule is enough. Names compare in any case.
                  </FieldHelp>
                }
              >
                <Table aria-label="Certificate rules" variant="compact">
                  <Thead>
                    <Tr>
                      <Th>Field</Th>
                      <Th>Must be</Th>
                      <Th screenReaderText="Actions" />
                    </Tr>
                  </Thead>
                  <Tbody>
                    {rules.map((r, i) => {
                      const problem = r.value ? ruleValueProblem(r.value) : null;
                      return (
                        <Tr key={r.key}>
                          <Td dataLabel="Field">
                            <MenuSelect
                              id={`hr-rule-${r.key}-field`}
                              ariaLabel={`Field of rule ${i + 1}`}
                              value={r.field}
                              onChange={(v) =>
                                setRule(r.key, { field: v as HostMatchRule["field"] })
                              }
                              options={Object.entries(MATCH_FIELDS).map(([value, label]) => ({
                                value,
                                label,
                              }))}
                            />
                          </Td>
                          <Td dataLabel="Must be">
                            <TextInput
                              aria-label={`Value of rule ${i + 1}`}
                              className="glodrik-mono"
                              value={r.value}
                              maxLength={253}
                              validated={problem ? "error" : "default"}
                              onChange={(_e, v) => setRule(r.key, { value: v })}
                            />
                            {problem && <Helper variant="error">{problem}</Helper>}
                          </Td>
                          <Td isActionCell>
                            <Button
                              variant="plain"
                              icon={<TrashIcon />}
                              aria-label={`Remove rule ${i + 1}`}
                              isDisabled={rules.length === 1}
                              onClick={() => setRules((rs) => rs.filter((x) => x.key !== r.key))}
                            />
                          </Td>
                        </Tr>
                      );
                    })}
                  </Tbody>
                </Table>
                {rules.length < MAX_RULES && (
                  <Button
                    variant="link"
                    isInline
                    icon={<PlusIcon />}
                    onClick={() =>
                      setRules((rs) => [
                        ...rs,
                        { ...DEFAULT_RULE, key: Math.max(0, ...rs.map((x) => x.key)) + 1 },
                      ])
                    }
                  >
                    Add rule
                  </Button>
                )}
              </FormGroup>
            </>
          )}
          <HelpCheckbox
            id="hr-address"
            label="Use the address the host reports"
            isChecked={reported}
            onChange={(_e, on) => setReported(on)}
            help="The job connects to the IP address the host sends, else to the address its request came from, such as a changing office or VPN address. Only for that job: the inventory keeps its address."
          />
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="host-requests-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !valid}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}
