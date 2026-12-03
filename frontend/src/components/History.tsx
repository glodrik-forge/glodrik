// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { Alert, Button, Title, Tooltip } from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useContext, useState } from "react";
import { type AuditEntry, type AuditPage, api, can } from "../api";
import { auditCategory, historySentence } from "../audit";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { formatStart } from "../pages/JobRuns";
import { EventDetails } from "./EventDetails";
import { formatTime } from "./format";
import { OpenListLink } from "./OpenListLink";
import { useLoad } from "./useLoad";
import "./history.css";
import { useSort } from "../components/useSort";

const PAGE = 5;

/** The audit log page with an object's entries, for system and organization admins (who may open it); null
 * for everyone else, who page through its history here. */
export function useAuditLink(
  obj: { id: string; name: string; organization_id: string } | null | undefined,
): string | null {
  const me = useContext(MeContext);
  const { orgs } = useOrg();
  if (
    !obj ||
    !(
      me?.is_admin ||
      can(
        orgs.find((o) => o.id === obj.organization_id),
        "admin",
      )
    )
  )
    return null;
  return `/audit?${new URLSearchParams({ object: obj.id, object_name: obj.name, range: "all" })}`;
}
/** User, IP address and Date: hidden beside open details on smaller displays (app.css). */
const META = "glodrik-split-hide";

/** An object's recent configuration and access changes in the audit log (path: its history endpoint), newest
 * first: the change as a sentence, who, from where and when; one opens in full (EventDetails) beside the list,
 * as on the audit log page. The audit log page is linked for those who may open it; others page through here. */
/** A tab's Recent changes: its owner's history endpoint, limited to the tab's topic. */
export type TabHistory = { path: string; owner: string; auditLink?: string | null };

export function History({
  title,
  path,
  owner,
  auditLink,
  refresh,
}: {
  title: string;
  path: string;
  owner: string;
  auditLink?: string | null;
  refresh?: unknown;
}) {
  const [limit, setLimit] = useState(PAGE);
  const [selected, setSelected] = useState<AuditEntry | null>(null);
  const onSelect = (e: AuditEntry) => setSelected((cur) => (cur?.id === e.id ? null : e));
  const sep = path.includes("?") ? "&" : "?";
  const log = useLoad(
    (s) => api.get<AuditPage>(`${path}${sep}limit=${limit}`, s),
    [path, limit, refresh],
  );
  const items = log.data?.items ?? [];
  const { sorted, th } = useSort(items, {
    change: (e) =>
      historySentence(e, owner)
        .map((p) => p.text)
        .join(""),
    user: (e) => e.actor_name,
    ip: (e) => e.source,
    date: (e) => -new Date(e.time).getTime(),
  });
  const more = (log.data?.total ?? 0) > items.length;
  return (
    <div className={`glodrik-history-wrap${selected ? " glodrik-details-split" : ""}`}>
      <section className="glodrik-panel glodrik-history" aria-label={title}>
        <header className="glodrik-history-head">
          <Title headingLevel="h2" size="lg">
            {title}
          </Title>
          {auditLink && <OpenListLink to={auditLink} list="audit log" />}
        </header>
        {log.error && (
          <Alert
            variant="danger"
            isInline
            isPlain
            title={log.error}
            className="glodrik-history-empty"
          />
        )}
        {log.data && !items.length && (
          <p className="glodrik-history-empty glodrik-muted">Nothing recorded yet.</p>
        )}
        {items.length > 0 && (
          <Table aria-label={title} variant="compact" className="glodrik-history-table">
            <Thead>
              <Tr>
                <Th sort={th("change")}>Change</Th>
                <Th sort={th("user")} modifier="nowrap" className={META}>
                  User
                </Th>
                <Th sort={th("ip")} modifier="nowrap" className={META}>
                  IP address
                </Th>
                <Th sort={th("date")} modifier="nowrap" className={META}>
                  Date
                </Th>
                <Th screenReaderText="Details" />
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map((e) => {
                const chosen = e.id === selected?.id;
                const sentence = historySentence(e, owner).map((p, i) =>
                  p.strong ? <strong key={i}>{p.text}</strong> : <span key={i}>{p.text}</span>,
                );
                return (
                  <Tr
                    key={e.id}
                    isClickable
                    isRowSelected={chosen}
                    onRowClick={() => onSelect(e)}
                    className={chosen ? "glodrik-row-chosen" : undefined}
                  >
                    <Td dataLabel="Change">
                      <span className="glodrik-history-change">
                        <span
                          className={`glodrik-history-dot glodrik-history-${auditCategory(e)}`}
                          aria-hidden
                        />
                        <button
                          type="button"
                          className="glodrik-row-button glodrik-history-text"
                          data-row-focus
                          aria-pressed={chosen}
                          onClick={(ev) => {
                            ev.stopPropagation();
                            onSelect(e);
                          }}
                        >
                          {sentence}
                        </button>
                      </span>
                    </Td>
                    <Td dataLabel="User" modifier="nowrap" className={META}>
                      {e.actor_name}
                    </Td>
                    <Td dataLabel="IP address" modifier="nowrap" className={META}>
                      {e.source ?? <span className="glodrik-muted">–</span>}
                    </Td>
                    <Td dataLabel="Date" modifier="nowrap" className={META}>
                      <Tooltip content={formatTime(e.time)}>
                        <span tabIndex={0}>{formatStart(e.time)}</span>
                      </Tooltip>
                    </Td>
                    <Td isActionCell>
                      <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
        )}
        {more && !auditLink && (
          <div className="glodrik-history-more">
            <Button variant="link" isInline onClick={() => setLimit((l) => l + PAGE * 2)}>
              Show more
            </Button>
          </div>
        )}
      </section>
      {selected && <EventDetails e={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
