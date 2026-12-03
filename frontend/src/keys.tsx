// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The keyboard help (docs: design/ui-cli-and-tui.md, "Keyboard first"): one dialog for the whole app, opened by
 * `?` anywhere or the footer's "Keyboard shortcuts". It lists the keys that work everywhere and, on a page with
 * keys of its own (a list's `useListKeys`), those too. Pages don't show a hint of their own. */

import { Modal, ModalBody, ModalHeader } from "@patternfly/react-core";
import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";

/** A key and what it does, for the help. */
export interface KeyHelp {
  keys: string[];
  label: string;
}

const EVERYWHERE: KeyHelp[] = [
  { keys: ["Ctrl K", "⌘ K"], label: "Search" },
  { keys: ["?"], label: "These keys" },
];

/** Typing in a field, or a dialog or menu open: the page's keys stay out of the way. */
export function typing(e: KeyboardEvent): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return true;
  const t = e.target as HTMLElement | null;
  if (
    t?.closest("input, textarea, select, [contenteditable='true'], [role='menu'], [role='listbox']")
  )
    return true;
  return !!document.querySelector(".pf-v6-c-modal-box, .pf-v6-c-menu[role='menu']");
}

const KeysContext = createContext<{
  openHelp: () => void;
  setPageKeys: (keys: KeyHelp[] | null) => void;
}>({
  openHelp: () => {},
  setPageKeys: () => {},
});

/** Opens the keyboard help (the footer's "Keyboard shortcuts"). */
export function useKeyboardHelp(): () => void {
  return useContext(KeysContext).openHelp;
}

/** A page's own keys for the help, while the page is shown. */
export function usePageKeys(keys: KeyHelp[]) {
  const { setPageKeys } = useContext(KeysContext);
  const id = JSON.stringify(keys);
  useEffect(() => {
    setPageKeys(JSON.parse(id) as KeyHelp[]);
    return () => setPageKeys(null);
  }, [id, setPageKeys]);
}

export function KeysProvider({ children }: { children: React.ReactNode }) {
  const [open, setOpen] = useState(false);
  const [pageKeys, setPageKeys] = useState<KeyHelp[] | null>(null);
  const openHelp = useCallback(() => setOpen(true), []);
  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "?" && !typing(e)) {
        e.preventDefault();
        setOpen(true);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
  const value = useMemo(() => ({ openHelp, setPageKeys }), [openHelp]);
  return (
    <KeysContext.Provider value={value}>
      {children}
      {open && (
        <Modal isOpen onClose={() => setOpen(false)} variant="small" aria-labelledby="keys-title">
          <ModalHeader title="Keyboard shortcuts" labelId="keys-title" />
          <ModalBody>
            {pageKeys && (
              <>
                <h3 className="glodrik-sidebar-label glodrik-keys-group">On this page</h3>
                <Keys keys={pageKeys} />
              </>
            )}
            <h3 className="glodrik-sidebar-label glodrik-keys-group">Everywhere</h3>
            <Keys keys={EVERYWHERE} />
            <p className="glodrik-muted glodrik-small">
              Keys don't apply while you type in a field or a dialog is open.
            </p>
          </ModalBody>
        </Modal>
      )}
    </KeysContext.Provider>
  );
}

function Keys({ keys }: { keys: KeyHelp[] }) {
  return (
    <dl className="glodrik-keys">
      {keys.map((k) => (
        <div key={k.label}>
          <dt>
            {k.keys.map((key, i) => (
              <span key={key}>
                {i > 0 && " or "}
                <kbd>{key}</kbd>
              </span>
            ))}
          </dt>
          <dd>{k.label}</dd>
        </div>
      ))}
    </dl>
  );
}
