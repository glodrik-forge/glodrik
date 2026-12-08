// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { Button, Modal, ModalBody, ModalFooter, ModalHeader } from "@patternfly/react-core";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import { useState } from "react";

/** "Sync all" and "Sync … selected" of a list of things that sync (projects, remote sources): those the user may
 * sync and that aren't syncing, listed before they start; skipped: those left out (syncing, or not the user's to
 * sync). The dialog blueprint (AGENTS.md, "Dialogs"): the count in the title only, buttons at the right, Cancel then
 * the action. */
export function SyncAllModal<T extends { id: string; name: string }>({
  title,
  items,
  skipped,
  icon,
  chip,
  start,
  onClose,
  onDone,
}: {
  /** What's synced, as the title and the list's name: "Projects to sync". */
  title: string;
  items: T[];
  skipped: number;
  icon: React.ReactNode;
  /** A detail beside each name (a project's branch). */
  chip?: (item: T) => React.ReactNode;
  start: (item: T) => Promise<unknown>;
  onClose: () => void;
  onDone: (failed: string[]) => void;
}) {
  const [busy, setBusy] = useState(false);
  async function run() {
    setBusy(true);
    const results = await Promise.allSettled(items.map(start));
    const failed = results.flatMap((r, i) =>
      r.status === "rejected"
        ? [`${items[i].name}: ${r.reason instanceof Error ? r.reason.message : String(r.reason)}`]
        : [],
    );
    onDone(failed);
  }
  return (
    <Modal variant="small" isOpen onClose={onClose} aria-labelledby="sync-all-title">
      <ModalHeader
        labelId="sync-all-title"
        title={
          <span className="glodrik-dialog-head">
            {title} <span className="glodrik-count-chip">{items.length}</span>
          </span>
        }
      />
      <ModalBody className="glodrik-dialog-body">
        <ul className="glodrik-panel glodrik-dialog-list" aria-label={title}>
          {items.map((x) => (
            <li key={x.id}>
              {icon}
              <span className="glodrik-strong glodrik-break">{x.name}</span>
              {chip && (
                <span className="glodrik-dialog-chip glodrik-chip glodrik-mono glodrik-break">
                  {chip(x)}
                </span>
              )}
            </li>
          ))}
        </ul>
        {skipped > 0 && (
          <p className="glodrik-muted">
            {skipped} more {skipped === 1 ? "is" : "are"} left out: already syncing or not yours to
            sync.
          </p>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button icon={<SyncIcon />} onClick={() => void run()} isLoading={busy} isDisabled={busy}>
          Sync all
        </Button>
      </ModalFooter>
    </Modal>
  );
}
