import { useCallback, useEffect, useState } from "react";
import { Modal, ModalBody, ModalHeader } from "@patternfly/react-core";

/** A key of a list page and what it does there, for the help (`?`). */
export interface KeyHelp { keys: string[]; label: string }

/** Keys every list has. */
const COMMON: KeyHelp[] = [
  { keys: ["j", "↓"], label: "Next row" },
  { keys: ["k", "↑"], label: "Previous row" },
  { keys: ["Enter"], label: "Open the row" },
  { keys: ["/"], label: "Search" },
  { keys: ["?"], label: "These keys" },
];

/** Typing in a field, or a dialog or menu open: the page's keys stay out of the way. */
function busy(e: KeyboardEvent): boolean {
  if (e.ctrlKey || e.metaKey || e.altKey) return true;
  const t = e.target as HTMLElement | null;
  if (t?.closest("input, textarea, select, [contenteditable='true'], [role='menu'], [role='listbox']")) return true;
  return !!document.querySelector(".pf-v6-c-modal-box, .pf-v6-c-menu[role='menu']");
}

/**
 * Keyboard navigation for a list (docs: design/ui-cli-and-tui.md, "Keyboard first"). The rows are the
 * table body's rows in `table`; moving focuses a row's first link (or its `[data-row-focus]`), so Enter
 * opens it as a click would and screen readers announce it, and the focused row is highlighted (app.css).
 * Further keys act on the focused row: `actions[key](index)`, with `index` into the rows as shown.
 * Returns the help dialog to render and a hint to put under the list (it opens the dialog too).
 */
export function useListKeys({ table, search, onNew, actions = {}, help = [] }: {
  table: string; search?: string; onNew?: () => void;
  actions?: Record<string, (index: number) => void>; help?: KeyHelp[];
}) {
  const [helpOpen, setHelpOpen] = useState(false);
  const rows = useCallback(() => [...document.querySelectorAll<HTMLTableRowElement>(`${table} tbody > tr`)], [table]);

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (e.key === "?" && !busy(e)) {
        e.preventDefault();
        setHelpOpen(true);
        return;
      }
      if (busy(e)) return;
      const list = rows();
      const current = list.findIndex((r) => r.contains(document.activeElement));
      const focus = (i: number) => {
        const row = list[Math.max(0, Math.min(i, list.length - 1))];
        const target = row?.querySelector<HTMLElement>("[data-row-focus]") ?? row?.querySelector<HTMLElement>("a[href], button");
        target?.focus();
        row?.scrollIntoView({ block: "nearest" });
      };
      if (e.key === "j" || e.key === "ArrowDown") {
        if (!list.length) return;
        e.preventDefault();
        focus(current + 1);
      } else if (e.key === "k" || e.key === "ArrowUp") {
        if (!list.length) return;
        e.preventDefault();
        focus(current < 0 ? 0 : current - 1);
      } else if (e.key === "/" && search) {
        const field = document.querySelector<HTMLInputElement>(search);
        if (!field) return;
        e.preventDefault();
        field.focus();
        field.select();
      } else if (e.key === "n" && onNew) {
        e.preventDefault();
        onNew();
      } else if (current >= 0 && actions[e.key]) {
        e.preventDefault();
        actions[e.key]!(current);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [rows, search, onNew, actions]);

  const all = [...COMMON.filter((k) => k.keys[0] !== "/" || search), ...help];
  // A small pointer to the keys under the list, opening the same help.
  const hint = (
    <button type="button" className="glodrik-keys-hint" onClick={() => setHelpOpen(true)}>
      Press <kbd>?</kbd> for keyboard keys
    </button>
  );
  const dialog = helpOpen ? (
    <Modal isOpen onClose={() => setHelpOpen(false)} variant="small" aria-labelledby="keys-title">
      <ModalHeader title="Keyboard" labelId="keys-title" />
      <ModalBody>
        <dl className="glodrik-keys">
          {all.map((k) => (
            <div key={k.label}>
              <dt>{k.keys.map((key, i) => <span key={key}>{i > 0 && " or "}<kbd>{key}</kbd></span>)}</dt>
              <dd>{k.label}</dd>
            </div>
          ))}
        </dl>
        <p className="glodrik-muted glodrik-small">Keys don't apply while you type in a field or a dialog is open.</p>
      </ModalBody>
    </Modal>
  ) : null;
  return { dialog, hint };
}
