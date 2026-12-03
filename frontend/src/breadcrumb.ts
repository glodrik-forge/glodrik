// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The shell's breadcrumb (AGENTS.md, "Pages"): the navigation group, the page's section and, on object and form
 * pages, the way there: every step but the last a link. It is the only way back; pages have no back link. */
import { createContext, useContext, useEffect, useRef } from "react";
import { useLocation } from "react-router";

/** A step: a link where it has `to` (or `onClick`), else the current page. */
export interface Crumb {
  label: string;
  to?: string;
  onClick?: () => void;
}
/** A page's steps after its section, for the path it was set on; `section` replaces the navigation's own
 * (a template's folder, or the template a schedule is made from). */
export interface Trail {
  pathname: string;
  items: Crumb[];
  section?: Crumb;
}
/** A view inside a page (granting access): one more step, the page's last becoming the way back. */
export interface Tail {
  pathname: string;
  label: string;
  onBack: () => void;
}

export const BreadcrumbContext = createContext<{
  setTrail: (t: Trail | null) => void;
  setTail: (t: Tail | null) => void;
}>({
  setTrail: () => {},
  setTail: () => {},
});

/** The page's steps after its section; a step's label is "…" while it loads. */
export function useBreadcrumb(items: Crumb[], section?: Crumb) {
  const { setTrail } = useContext(BreadcrumbContext);
  const { pathname } = useLocation();
  const key = JSON.stringify([items, section]);
  useEffect(() => {
    const [i, s] = JSON.parse(key) as [Crumb[], Crumb | undefined];
    setTrail({ pathname, items: i, section: s });
    return () => setTrail(null);
  }, [pathname, key, setTrail]);
}

/** One more step for a view inside the page; the page's last step goes back (onBack). */
export function useBreadcrumbTail(label: string, onBack: () => void) {
  const { setTail } = useContext(BreadcrumbContext);
  const { pathname } = useLocation();
  const back = useRef(onBack);
  back.current = onBack;
  useEffect(() => {
    setTail({ pathname, label, onBack: () => back.current() });
    return () => setTail(null);
  }, [pathname, label, setTail]);
}
