// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useState } from "react";
import { useLocation, useNavigationType, useSearchParams } from "react-router";
import { useLatest } from "./useLatest";

/** A list's search text, kept in the URL's ?q=: going back to the list finds it again, and the search dialog's
 * "Open list" links there. Typing replaces the history's entry, so going back doesn't go letter by letter. */
export function useUrlSearch(): [string, (v: string) => void] {
  const [params, setParams] = useSearchParams();
  const typed = (useLocation().state as { typed?: boolean } | null)?.typed === true;
  const own = useLatest(useNavigationType() === "REPLACE" && typed);
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  // Follows the URL when something else changed it; the URL of the typing may lag behind the field.
  useEffect(() => {
    if (!own.current) setSearch(q);
  }, [q, own]);
  const change = (v: string) => {
    setSearch(v);
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        if (v) next.set("q", v);
        else next.delete("q");
        return next;
      },
      { replace: true, state: { typed: true }, preventScrollReset: true },
    );
  };
  return [search, change];
}
