// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { Alert, Button, Modal, ModalBody, ModalFooter, ModalHeader } from "@patternfly/react-core";
import { useState } from "react";
import { type IconKind, KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";

/** The one object a dialog is about, as the dialog blueprint's bordered list (AGENTS.md, "Dialogs"): its kind's icon
 * (or `icon`: a credential's type, a user's initials), its name, a muted `detail` after a "·" (an image, a username)
 * and a `chip` at the right (a notifier's type, a schedule's template). Lists of several things write the list. */
export function DialogObject({
  kind,
  icon,
  label,
  name,
  detail,
  chip,
}: {
  kind?: IconKind;
  icon?: React.ReactNode;
  label: string;
  name: string;
  detail?: React.ReactNode;
  chip?: React.ReactNode;
}) {
  const Icon = kind ? KIND_ICONS[kind] : null;
  return (
    <ul className="glodrik-panel glodrik-dialog-list" aria-label={label}>
      <li>
        {icon ?? (Icon && kind && <Icon className={toneClass(KIND_TONES[kind])} aria-hidden />)}
        {detail ? (
          <span className="glodrik-break">
            <span className="glodrik-strong">{name}</span>
            <span className="glodrik-muted"> · {detail}</span>
          </span>
        ) : (
          <span className="glodrik-strong glodrik-break">{name}</span>
        )}
        {chip && <span className="glodrik-dialog-chip glodrik-chip glodrik-break">{chip}</span>}
      </li>
    </ul>
  );
}

/**
 * Asks before something that can't be undone (delete, remove, forget). The action runs from the dialog,
 * which stays open with the API's error if it fails; onDone runs after it succeeded. Laid out like the dialog
 * blueprint (SyncAllModal): buttons at the right, Cancel then the action.
 */
export function ConfirmModal({
  title,
  children,
  confirm,
  icon,
  dismiss = "Cancel",
  action,
  onClose,
  onDone,
  disabled = false,
}: {
  title: React.ReactNode;
  children?: React.ReactNode;
  confirm: string;
  icon?: React.ReactNode;
  action: () => Promise<unknown>;
  /** The other button, when "Cancel" would be ambiguous (cancelling a job: "Keep running"). */
  dismiss?: string;
  onClose: () => void;
  onDone: () => void;
  disabled?: boolean;
}) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function run() {
    setBusy(true);
    setError(null);
    try {
      await action();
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
      aria-labelledby="confirm-title"
      aria-describedby="confirm-body"
    >
      <ModalHeader title={title} labelId="confirm-title" titleIconVariant="warning" />
      <ModalBody id="confirm-body" className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {children}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          {dismiss}
        </Button>
        <Button
          variant="danger"
          icon={icon}
          isLoading={busy}
          isDisabled={busy || disabled}
          onClick={() => void run()}
        >
          {confirm}
        </Button>
      </ModalFooter>
    </Modal>
  );
}
