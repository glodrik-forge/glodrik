// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { useEffect, useState } from "react";
import { useSearchParams } from "react-router";

/** A list's search text, starting from the URL's ?q= (the search dialog's "Open list" links there) and following
 * it when the URL changes; typing doesn't change the URL. */
export function useUrlSearch(): [string, (v: string) => void] {
  const [params] = useSearchParams();
  const q = params.get("q") ?? "";
  const [search, setSearch] = useState(q);
  useEffect(() => setSearch(q), [q]);
  return [search, setSearch];
}
