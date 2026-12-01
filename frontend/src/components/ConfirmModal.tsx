// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useState } from "react";
import { Alert, Button, Modal, ModalBody, ModalFooter, ModalHeader } from "@patternfly/react-core";

/**
 * Asks before something that can't be undone (delete, remove, forget). The action runs from the dialog,
 * which stays open with the API's error if it fails; onDone runs after it succeeded. Laid out like the dialog
 * blueprint (SyncAllModal): buttons at the right, Cancel then the action.
 */
export function ConfirmModal({ title, children, confirm, icon, dismiss = "Cancel", action, onClose, onDone, disabled = false }: {
  title: React.ReactNode; children?: React.ReactNode; confirm: string; icon?: React.ReactNode; action: () => Promise<unknown>;
  /** The other button, when "Cancel" would be ambiguous (cancelling a job: "Keep running"). */
  dismiss?: string;
  onClose: () => void; onDone: () => void; disabled?: boolean;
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
    <Modal isOpen onClose={busy ? undefined : onClose} variant="small" aria-labelledby="confirm-title"
      aria-describedby="confirm-body">
      <ModalHeader title={title} labelId="confirm-title" titleIconVariant="warning" />
      <ModalBody id="confirm-body" className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {children}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>{dismiss}</Button>
        <Button variant="danger" icon={icon} isLoading={busy} isDisabled={busy || disabled} onClick={() => void run()}>{confirm}</Button>
      </ModalFooter>
    </Modal>
  );
}
