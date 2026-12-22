// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Webhook secrets of a project (sync on push) or a template (launch by webhook), on their Permissions tabs: the
// webhook's URL, the secrets' names and when they were last used, and the dialogs to make, edit and remove them. A
// template's secrets have fields of their own (extra: its source and status credential).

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
  Tooltip,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { type ReactNode, useState } from "react";
import { api, type WebhookSecret } from "../api";
import { toneClass } from "../kindIcons";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { CopyButton } from "./CopyButton";
import { Row } from "./DetailCard";
import { FieldHelp } from "./FormCard";
import { formatAgo, formatTime } from "./format";
import { RowActions } from "./RowActions";
import { useSort } from "./useSort";

/** A secret's fields beyond its name (a template's: source and status credential): their values for a new secret
 * or one being edited, their form fields, their table columns, and rows for the created dialog. */
export interface SecretExtra {
  initial: (w?: WebhookSecret) => Record<string, string | null>;
  fields: (
    values: Record<string, string | null>,
    set: (values: Record<string, string | null>) => void,
    w?: WebhookSecret,
  ) => ReactNode;
  valid?: (values: Record<string, string | null>) => boolean;
  columns: { title: string; cell: (w: WebhookSecret) => ReactNode }[];
  made?: (w: WebhookSecret) => ReactNode;
}

/** A webhook secret in its dialogs (New, Rename, Remove; the dialog blueprint): a bordered row, when it was last used
 * at the right. */
function SecretRow({ w }: { w: WebhookSecret }) {
  return (
    <DialogObject
      label="Webhook secret"
      icon={<KeyIcon className={toneClass("automation")} aria-hidden />}
      name={w.name}
      chip={w.last_used_at ? `used ${formatAgo(w.last_used_at)}` : "never used"}
    />
  );
}

/** A new webhook secret: a name, then the secret, shown once, with what the git server needs beside it. */
function NewSecretModal({
  base,
  url,
  who,
  extra,
  onClose,
  onMade,
}: {
  base: string;
  url: string;
  who: string;
  extra?: SecretExtra;
  onClose: () => void;
  onMade: () => void;
}) {
  const [name, setName] = useState("");
  const [values, setValues] = useState(() => extra?.initial() ?? {});
  const [made, setMade] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = !!name.trim() && (extra?.valid?.(values) ?? true);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(
        await api.post<WebhookSecret>(`${base}/webhook-secrets`, { name: name.trim(), ...values }),
      );
      onMade();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="secret-title"
    >
      <ModalHeader
        labelId="secret-title"
        title={made ? "Webhook secret created" : "New webhook secret"}
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {made?.secret ? (
          <>
            <Alert
              variant="warning"
              isInline
              isPlain
              title={`Enter it at the ${who} now: it isn't shown again.`}
            />
            <ul
              className="glodrik-panel glodrik-dialog-list glodrik-secret-values"
              aria-label={`Webhook for ${made.name}`}
            >
              <li>
                <span className="glodrik-muted">Payload URL</span>
                <span className="glodrik-mono glodrik-break">{url}</span>
                <CopyButton text={url} label="payload URL" />
              </li>
              <li>
                <span className="glodrik-muted">Secret</span>
                <span className="glodrik-mono glodrik-break">{made.secret}</span>
                <CopyButton text={made.secret} label="secret" />
              </li>
              <li>
                <span className="glodrik-muted">Content type</span>
                <span className="glodrik-mono">application/json</span>
                <span />
              </li>
              {extra?.made?.(made)}
            </ul>
          </>
        ) : (
          <Form id="secret-form" onSubmit={(e) => void create(e)}>
            <FormGroup
              label="Name"
              fieldId="w-name"
              isRequired
              labelHelp={<FieldHelp label="Name">Which {who} uses it.</FieldHelp>}
            >
              <TextInput
                id="w-name"
                value={name}
                onChange={(_e, v) => setName(v)}
                autoFocus
                maxLength={127}
              />
            </FormGroup>
            {extra?.fields(values, setValues)}
          </Form>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        {made ? (
          <Button onClick={onClose}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose} isDisabled={busy}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="secret-form"
              icon={<PlusIcon />}
              isLoading={busy}
              isDisabled={busy || !valid}
            >
              Create secret
            </Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}

/** A webhook secret's new name (and a template's other fields); the secret stays. */
function EditSecretModal({
  base,
  who,
  secret,
  extra,
  onClose,
  onDone,
}: {
  base: string;
  who: string;
  secret: WebhookSecret;
  extra?: SecretExtra;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState(secret.name);
  const [values, setValues] = useState(() => extra?.initial(secret) ?? {});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const initial = extra?.initial(secret) ?? {};
  const changed =
    name.trim() !== secret.name || Object.keys(values).some((k) => values[k] !== initial[k]);
  const valid = !!name.trim() && (extra?.valid?.(values) ?? true);
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.patch(`${base}/webhook-secrets/${secret.id}`, { name: name.trim(), ...values });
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
      variant="small"
      aria-labelledby="edit-secret-title"
    >
      <ModalHeader labelId="edit-secret-title" title="Edit webhook secret" />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <SecretRow w={secret} />
        <Form id="edit-secret-form" onSubmit={(e) => void save(e)}>
          <FormGroup
            label="Name"
            fieldId="w-edit-name"
            isRequired
            labelHelp={
              <FieldHelp label="Name">
                Which {who} uses it. The secret itself stays the same.
              </FieldHelp>
            }
          >
            <TextInput
              id="w-edit-name"
              value={name}
              onChange={(_e, v) => setName(v)}
              autoFocus
              maxLength={127}
            />
          </FormGroup>
          {extra?.fields(values, setValues, secret)}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="edit-secret-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !valid || !changed}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}

/** Webhook secrets: who may call a project's or a template's webhook, so they're with the roles. Several, to rotate
 * without a gap and for mirrors; each shown once, when it's made. Admins make and remove them. hooks: the webhook as
 * its page loads it (its URL's path and the secrets); off: why calls are refused now, if they are. */
export function WebhookSecrets({
  base,
  hooks,
  admin,
  kind,
  who,
  calls,
  off,
  extra,
  onChange,
  children,
}: {
  base: string;
  hooks: {
    data?: { path: string; secrets: WebhookSecret[] } | null;
    error: string | null;
    reload: () => void;
  };
  admin: boolean;
  kind: "project" | "template";
  who: string;
  calls: string;
  off: string | null;
  extra?: SecretExtra;
  onChange: () => void;
  children?: ReactNode;
}) {
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<WebhookSecret | null>(null);
  const h = hooks.data;
  const url = h ? `${window.location.origin}${h.path}` : "";
  const [removing, setRemoving] = useState<WebhookSecret | null>(null);
  const { sorted, th } = useSort(h?.secrets ?? [], {
    name: (w) => w.name,
    by: (w) => w.created_by,
    made: (w) => -new Date(w.created_at).getTime(),
    last: (w) => (w.last_used_at ? -new Date(w.last_used_at).getTime() : null),
  });
  return (
    <section className="glodrik-panel glodrik-card glodrik-webhooks" aria-label="Webhook secrets">
      <header className="glodrik-card-head glodrik-card-head-tall">
        <Title headingLevel="h2" size="lg">
          Webhook secrets
        </Title>
        {admin && h && (
          <Button variant="secondary" icon={<PlusIcon />} onClick={() => setCreating(true)}>
            New secret
          </Button>
        )}
      </header>
      <div className="glodrik-card-body">
        {hooks.error && <Alert variant="danger" isInline isPlain title={hooks.error} />}
        {h && off && <Alert variant="warning" isInline title={off} />}
        {children}
        {h && (
          <dl className="glodrik-card-rows glodrik-card-rows-flat">
            <Row term="Payload URL">
              <span className="glodrik-mono glodrik-break">{url}</span>
              <CopyButton text={url} label="payload URL" />
            </Row>
            <Row term="Content type">application/json</Row>
          </dl>
        )}
        {h &&
          (h.secrets.length ? (
            <div className="glodrik-panel">
              <Table aria-label="Webhook secrets" variant="compact">
                <Thead>
                  <Tr>
                    <Th sort={th("name")}>Name</Th>
                    {extra?.columns.map((c) => (
                      <Th key={c.title} modifier="nowrap">
                        {c.title}
                      </Th>
                    ))}
                    <Th sort={th("by")} modifier="nowrap">
                      Made by
                    </Th>
                    <Th sort={th("made")}>Made</Th>
                    <Th sort={th("last")} modifier="nowrap">
                      Last used
                    </Th>
                    <Th screenReaderText="Actions" />
                  </Tr>
                </Thead>
                <Tbody>
                  {sorted.map((w) => (
                    <Tr key={w.id}>
                      <Td dataLabel="Name" className="glodrik-mono glodrik-strong">
                        {w.name}
                      </Td>
                      {extra?.columns.map((c) => (
                        <Td key={c.title} dataLabel={c.title}>
                          {c.cell(w)}
                        </Td>
                      ))}
                      <Td dataLabel="Made by">
                        {w.created_by ?? <span className="glodrik-muted">–</span>}
                      </Td>
                      <Td dataLabel="Made">
                        <Tooltip content={formatTime(w.created_at)}>
                          <span tabIndex={0}>{formatAgo(w.created_at)}</span>
                        </Tooltip>
                      </Td>
                      <Td dataLabel="Last used">
                        {w.last_used_at ? (
                          <Tooltip content={formatTime(w.last_used_at)}>
                            <span tabIndex={0}>{formatAgo(w.last_used_at)}</span>
                          </Tooltip>
                        ) : (
                          <span className="glodrik-muted">never</span>
                        )}
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        {admin && (
                          <RowActions
                            name={w.name}
                            edit={() => setRenaming(w)}
                            more={[
                              {
                                label: "Remove secret",
                                danger: true,
                                onClick: () => setRemoving(w),
                              },
                            ]}
                          />
                        )}
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            </div>
          ) : (
            <p className="glodrik-muted">
              No webhook secrets yet
              {off ? "." : `: ${calls.toLowerCase()} are refused until one is made.`}
            </p>
          ))}
        {!admin && (
          <p className="glodrik-muted glodrik-small pf-v6-u-mt-sm">
            Admins of the {kind} make and remove webhook secrets.
          </p>
        )}
      </div>
      {renaming && (
        <EditSecretModal
          base={base}
          who={who}
          secret={renaming}
          extra={extra}
          onClose={() => setRenaming(null)}
          onDone={() => {
            setRenaming(null);
            hooks.reload();
            onChange();
          }}
        />
      )}
      {creating && (
        <NewSecretModal
          base={base}
          url={url}
          who={who}
          extra={extra}
          onClose={() => setCreating(false)}
          onMade={() => {
            hooks.reload();
            onChange();
          }}
        />
      )}
      {removing && (
        <ConfirmModal
          title="Remove webhook secret?"
          confirm="Remove secret"
          icon={<TrashIcon />}
          action={() => api.delete(`${base}/webhook-secrets/${removing.id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            hooks.reload();
            onChange();
          }}
        >
          <SecretRow w={removing} />
          <p>
            {calls} with it are refused from now on. Update the webhook at the {who} first if it
            still uses this secret.
          </p>
          {h && h.secrets.length === 1 && !off && (
            <Alert
              variant="warning"
              isInline
              isPlain
              title="It's the only one: the webhook stops working until a new secret is made."
            />
          )}
        </ConfirmModal>
      )}
    </section>
  );
}
