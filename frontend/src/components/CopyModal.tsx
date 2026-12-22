// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Copying an object (copies.ts): its name (a template's also its folder), laid out like the dialog blueprint
// (AGENTS.md, "Dialogs"): what's copied as a list, Cancel then the action at the right. The server makes the copy
// with the same owner; then the copy opens, and a Git project's copy syncs, as a new one does.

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
import CopyIcon from "@patternfly/react-icons/dist/esm/icons/copy-icon";
import { type ReactNode, useState } from "react";
import { useNavigate } from "react-router";
import { api } from "../api";
import { COPIES, type CopyKind, copyName } from "../copies";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";

export function CopyModal({
  kind,
  item,
  extra,
  children,
  onClose,
}: {
  kind: CopyKind;
  item: { id: string; name: string };
  /** More of the request's fields (a template's folder_id). */
  extra?: object;
  /** Their fields, below the name. */
  children?: ReactNode;
  onClose: () => void;
}) {
  const copy = COPIES[kind];
  const Icon = KIND_ICONS[kind];
  const navigate = useNavigate();
  const [name, setName] = useState(copyName(item.name));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function save() {
    setBusy(true);
    setError(null);
    try {
      const made = await api.post<{ id: string; kind?: string }>(`${copy.api}/${item.id}/copy`, {
        name: name.trim(),
        ...extra,
      });
      if (kind === "project" && made.kind === "git") {
        // The copy is made: its page shows how its first sync went.
        await api.post(`/projects/${made.id}/sync`, {}).catch(() => undefined);
      }
      onClose();
      navigate(copy.page(made.id));
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }
  return (
    <Modal isOpen onClose={busy ? undefined : onClose} variant="small" aria-labelledby="copy-title">
      <ModalHeader title={`Copy ${copy.label}`} labelId="copy-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form
          id="copy-form"
          onSubmit={(e) => {
            e.preventDefault();
            void save();
          }}
        >
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <ul className="glodrik-panel glodrik-dialog-list" aria-label={`The ${copy.label}`}>
            <li>
              <Icon className={toneClass(KIND_TONES[kind])} aria-hidden />
              <span className="glodrik-break">{item.name}</span>
            </li>
          </ul>
          <p className="glodrik-muted">{copy.note}</p>
          <FormGroup label="Name of the copy" isRequired fieldId="copy-name">
            <TextInput
              id="copy-name"
              value={name}
              onChange={(_e, v) => setName(v)}
              isRequired
              autoFocus
              maxLength={127}
            />
          </FormGroup>
          {children}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="copy-form"
          icon={<CopyIcon />}
          isLoading={busy}
          isDisabled={busy || !name.trim()}
        >
          Copy {copy.label}
        </Button>
      </ModalFooter>
    </Modal>
  );
}
