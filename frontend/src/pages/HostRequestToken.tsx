// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A host's token for host requests (docs: design/host-requests.md), made on its page and shown once, as webhook
// secrets are, to put on the host by an image, device management or IaC. Jobs of templates with token
// authentication hand the same token to the host.

import { Alert, Button, Modal, ModalBody, ModalFooter, ModalHeader } from "@patternfly/react-core";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import { useState } from "react";
import { api, type Host } from "../api";
import { DialogObject } from "../components/ConfirmModal";
import { CopyButton } from "../components/CopyButton";

export function HostRequestTokenModal({
  inventoryId,
  host,
  onClose,
  onMade,
}: {
  inventoryId: string;
  host: Host;
  onClose: () => void;
  onMade: () => void;
}) {
  const [token, setToken] = useState<string | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function create() {
    setError(null);
    setBusy(true);
    try {
      const made = await api.post<{ token: string }>(
        `/inventories/${inventoryId}/hosts/${host.id}/host-request-token`,
        {},
      );
      setToken(made.token);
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
      aria-labelledby="hr-token-title"
    >
      <ModalHeader
        labelId="hr-token-title"
        title={token ? "Host request token created" : "New host request token?"}
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {token ? (
          <>
            <Alert
              variant="warning"
              isInline
              isPlain
              title="Put it on the host now: it isn't shown again."
            />
            <ul
              className="glodrik-panel glodrik-dialog-list glodrik-secret-values"
              aria-label={`Host request token for ${host.name}`}
            >
              <li>
                <span className="glodrik-muted">Host</span>
                <span className="glodrik-mono glodrik-break">{host.name}</span>
                <CopyButton text={host.name} label="host name" />
              </li>
              <li>
                <span className="glodrik-muted">Token</span>
                <span className="glodrik-mono glodrik-break">{token}</span>
                <CopyButton text={token} label="token" />
              </li>
              <li>
                <span className="glodrik-muted">Send it</span>
                <span className="glodrik-break">Authorization: Bearer &lt;token&gt;</span>
                <span />
              </li>
            </ul>
          </>
        ) : (
          <>
            <DialogObject kind="host" label="Host" name={host.name} />
            {host.host_request_token && <p>Its current token stops working.</p>}
          </>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        {token ? (
          <Button onClick={onClose}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose} isDisabled={busy}>
              Cancel
            </Button>
            <Button
              icon={<KeyIcon />}
              isLoading={busy}
              isDisabled={busy}
              onClick={() => void create()}
            >
              Create token
            </Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
