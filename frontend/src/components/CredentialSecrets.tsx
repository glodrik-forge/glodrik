// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Machine credentials' secrets asked at launch: the fields the launch wizard's Secrets step shows, and the dialog a
// relaunch opens for them (useRelaunch, the one way to relaunch a job). A job never keeps them after it ends, so a
// relaunch asks again; laid out like the dialog blueprint (AGENTS.md, "Dialogs").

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
} from "@patternfly/react-core";
import RedoIcon from "@patternfly/react-icons/dist/esm/icons/redo-icon";
import { useState } from "react";
import { type AskedCredential, api, type Job } from "../api";
import { SECRETS, type SecretField } from "../credentials";

/** What was entered: {credential id: {secret: value}}. */
export type SecretValues = Record<string, Record<string, string>>;

export function secretsProblem(asked: AskedCredential[], v: SecretValues): string | null {
  return asked.some((c) => c.ask_at_launch.some((f) => !v[c.id]?.[f]))
    ? "Enter each secret asked at launch."
    : null;
}

/** The launch's credential_secrets: those asked now, nothing else. */
export function secretsBody(asked: AskedCredential[], v: SecretValues): SecretValues {
  return Object.fromEntries(
    asked.map((c) => [
      c.id,
      Object.fromEntries(c.ask_at_launch.map((f) => [f, v[c.id]?.[f] ?? ""])),
    ]),
  );
}

export function CredentialSecretFields({
  asked,
  value,
  onChange,
  idPrefix,
}: {
  asked: AskedCredential[];
  value: SecretValues;
  onChange: (v: SecretValues) => void;
  idPrefix: string;
}) {
  return (
    <>
      {asked.flatMap((c) =>
        c.ask_at_launch.map((f) => {
          const id = `${idPrefix}-${c.id}-${f}`;
          const label = `${c.name}: ${SECRETS[f as SecretField] ?? f}`;
          return (
            <FormGroup key={id} label={label} isRequired fieldId={id}>
              <TextInput
                id={id}
                type="password"
                autoComplete="new-password"
                value={value[c.id]?.[f] ?? ""}
                onChange={(_e, x) => onChange({ ...value, [c.id]: { ...value[c.id], [f]: x } })}
              />
            </FormGroup>
          );
        }),
      )}
    </>
  );
}

/** Relaunches a job with body ({revision, hosts}); a template's job whose credentials ask secrets at launch opens a
 * dialog for them first. */
export function useRelaunch(onDone: (job: Job) => void, onError: (message: string) => void) {
  const [asking, setAsking] = useState<{ job: Job; body: object; asked: AskedCredential[] } | null>(
    null,
  );
  const message = (e: unknown) => (e instanceof Error ? e.message : String(e));
  async function relaunch(job: Job, body: object) {
    try {
      const asked =
        job.kind === "playbook" && job.trigger !== "cli"
          ? await api.get<AskedCredential[]>(`/jobs/${job.id}/asked-credentials`)
          : [];
      if (asked.length) {
        setAsking({ job, body, asked });
        return;
      }
      onDone(await api.post<Job>(`/jobs/${job.id}/relaunch`, body));
    } catch (e) {
      onError(message(e));
    }
  }
  const dialog = asking ? (
    <RelaunchSecrets
      {...asking}
      onClose={() => setAsking(null)}
      onDone={(job) => {
        setAsking(null);
        onDone(job);
      }}
    />
  ) : null;
  return { relaunch, dialog };
}

function RelaunchSecrets({
  job,
  body,
  asked,
  onClose,
  onDone,
}: {
  job: Job;
  body: object;
  asked: AskedCredential[];
  onClose: () => void;
  onDone: (job: Job) => void;
}) {
  const [values, setValues] = useState<SecretValues>({});
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const problem = secretsProblem(asked, values);
  async function save() {
    setBusy(true);
    setError(null);
    try {
      onDone(
        await api.post<Job>(`/jobs/${job.id}/relaunch`, {
          ...body,
          credential_secrets: secretsBody(asked, values),
        }),
      );
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="relaunch-title"
    >
      <ModalHeader
        title={`Relaunch ${job.template_name} #${job.number}`}
        labelId="relaunch-title"
      />
      <ModalBody className="glodrik-dialog-body">
        <Form
          id="relaunch-form"
          onSubmit={(e) => {
            e.preventDefault();
            if (!problem) void save();
          }}
        >
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <CredentialSecretFields
            asked={asked}
            value={values}
            onChange={setValues}
            idPrefix="relaunch"
          />
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="relaunch-form"
          icon={<RedoIcon />}
          isLoading={busy}
          isDisabled={busy || !!problem}
        >
          Relaunch
        </Button>
      </ModalFooter>
    </Modal>
  );
}
