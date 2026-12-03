// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useCallback, useEffect } from "react";
import { typing, usePageKeys, type KeyHelp } from "../keys";

/** Keys every list has. */
const COMMON: KeyHelp[] = [
  { keys: ["j", "↓"], label: "Next row" },
  { keys: ["k", "↑"], label: "Previous row" },
  { keys: ["Enter"], label: "Open the row" },
  { keys: ["/"], label: "Search the list" },
];

/**
 * Keyboard navigation for a list (docs: design/ui-cli-and-tui.md, "Keyboard first"). The rows are the
 * table body's rows in `table`; moving focuses a row's first link (or its `[data-row-focus]`), so Enter
 * opens it as a click would and screen readers announce it, and the focused row is highlighted (app.css).
 * Further keys act on the focused row: `actions[key](index)`, with `index` into the rows as shown.
 * The keys show in the app's keyboard help (keys.tsx: `?` or the footer's "Keyboard shortcuts") while the list is.
 */
export function useListKeys({
  table,
  search,
  onNew,
  actions = {},
  help = [],
}: {
  table: string;
  search?: string;
  onNew?: () => void;
  actions?: Record<string, (index: number) => void>;
  help?: KeyHelp[];
}) {
  const rows = useCallback(
    () => [...document.querySelectorAll<HTMLTableRowElement>(`${table} tbody > tr`)],
    [table],
  );

  useEffect(() => {
    function onKey(e: KeyboardEvent) {
      if (typing(e)) return;
      const list = rows();
      const current = list.findIndex((r) => r.contains(document.activeElement));
      const focus = (i: number) => {
        const row = list[Math.max(0, Math.min(i, list.length - 1))];
        const target =
          row?.querySelector<HTMLElement>("[data-row-focus]") ??
          row?.querySelector<HTMLElement>("a[href], button");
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

  usePageKeys([...COMMON.filter((k) => k.keys[0] !== "/" || search), ...help]);
}
