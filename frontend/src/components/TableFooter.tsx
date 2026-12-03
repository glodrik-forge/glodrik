// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The one footer under every list table (AGENTS.md, "Tables"): on the left notes about the list (if any), on the
 * right PatternFly's compact pagination, which also gives the count, "1 - 20 of 27" with the rows per page in its menu, and the arrows.
 * It shows once there is a row, also when everything fits on one page. Lists that page in the API keep page and
 * rows in the URL (JobRuns, AuditLog); lists the API returns whole page here with usePaging. */
import { Flex, Pagination } from "@patternfly/react-core";
import { useEffect, useMemo, useState } from "react";

export const PER_PAGE = [10, 20, 50, 100];
export const DEFAULT_PER_PAGE = 20;

export function TableFooter({
  total,
  page,
  perPage,
  onPage,
  onPerPage,
  notes,
}: {
  total: number;
  page: number;
  perPage: number;
  onPage: (page: number) => void;
  onPerPage: (perPage: number) => void;
  notes?: React.ReactNode;
}) {
  return (
    <Flex
      className="glodrik-table-footer"
      justifyContent={{ default: "justifyContentSpaceBetween" }}
      alignItems={{ default: "alignItemsCenter" }}
      flexWrap={{ default: "wrap" }}
      gap={{ default: "gapMd" }}
    >
      <div className="glodrik-muted glodrik-small">{notes}</div>
      {total > 0 && (
        <Pagination
          itemCount={total}
          perPage={perPage}
          page={page}
          isCompact
          perPageOptions={PER_PAGE.map((n) => ({ title: String(n), value: n }))}
          onSetPage={(_e, n) => onPage(n)}
          onPerPageSelect={(_e, n) => onPerPage(n)}
        />
      )}
    </Flex>
  );
}

/** Paging for a list the API returns whole: the rows of the current page and the footer's props. Back to the first
 * page when the list changes length or `reset` changes (a filter, a search), and never past the last page. */
export function usePaging<T>(rows: T[], reset?: string) {
  const [page, setPage] = useState(1);
  const [perPage, setPerPage] = useState(DEFAULT_PER_PAGE);
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => setPage(1), [rows.length, reset]);
  const last = Math.max(1, Math.ceil(rows.length / perPage));
  const current = Math.min(page, last);
  const shown = useMemo(
    () => rows.slice((current - 1) * perPage, current * perPage),
    [rows, current, perPage],
  );
  return {
    shown,
    footer: {
      total: rows.length,
      page: current,
      perPage,
      onPage: setPage,
      onPerPage: (n: number) => {
        setPerPage(n);
        setPage(1);
      },
    },
  };
}
