import { useState } from "react";
import { Alert, Button, Modal, ModalBody, ModalFooter, ModalHeader } from "@patternfly/react-core";

/**
 * Asks before something that can't be undone (delete, remove, forget). The action runs from the dialog,
 * which stays open with the API's error if it fails; onDone runs after it succeeded.
 */
export function ConfirmModal({ title, children, confirm, action, onClose, onDone, disabled = false }: {
  title: string; children?: React.ReactNode; confirm: string; action: () => Promise<unknown>;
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
      <ModalBody id="confirm-body">
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-sm" />}
        {children}
      </ModalBody>
      <ModalFooter>
        <Button variant="danger" isLoading={busy} isDisabled={busy || disabled} onClick={() => void run()}>{confirm}</Button>
        <Button variant="link" onClick={onClose} isDisabled={busy}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}
