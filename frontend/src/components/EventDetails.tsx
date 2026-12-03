// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import { Button, Title, Tooltip } from "@patternfly/react-core";
import CopyIcon from "@patternfly/react-icons/dist/esm/icons/copy-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-check-circle-icon";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import type { AuditEntry } from "../api";
import {
  eventChange,
  eventFailed,
  eventResource,
  eventSource,
  eventTitle,
  objectLink,
} from "../audit";
import { DetailsPanel } from "./DetailsPanel";
import { formatDateTime, TIME_ZONE } from "./format";

/** An event's result, as the project page's status badge. */
export function Result({ e }: { e: Pick<AuditEntry, "action"> }) {
  return eventFailed(e) ? (
    <span className="glodrik-badge glodrik-badge-danger glodrik-result">
      <ExclamationCircleIcon />
      Failed
    </span>
  ) : (
    <span className="glodrik-badge glodrik-badge-success glodrik-result">
      <CheckCircleIcon />
      Success
    </span>
  );
}

function Copy({
  text,
  label,
  children,
}: {
  text: string;
  label: string;
  children?: React.ReactNode;
}) {
  const [done, setDone] = useState(false);
  const copy = () =>
    void navigator.clipboard?.writeText(text).then(() => {
      setDone(true);
      setTimeout(() => setDone(false), 1500);
    });
  return children ? (
    <Button variant="secondary" icon={<CopyIcon />} onClick={copy}>
      {done ? "Copied" : children}
    </Button>
  ) : (
    <Tooltip content={done ? "Copied" : label}>
      <Button variant="plain" size="sm" aria-label={label} icon={<CopyIcon />} onClick={copy} />
    </Tooltip>
  );
}

/** One audit log entry in full: what, when, who, from where, and what changed, before and after. The audit
 * log page shows it beside its list, object pages beside their history. */
export function EventDetails({ e, onClose }: { e: AuditEntry; onClose: () => void }) {
  const resource = eventResource(e);
  const change = eventChange(e);
  const here = useLocation().pathname;
  const link = objectLink(e)?.split("?")[0] === here ? null : objectLink(e); // not the page it's shown on
  const reason = typeof e.changes.reason === "string" ? e.changes.reason : null;
  const time = `${formatDateTime(e.time, { seconds: true })} ${TIME_ZONE}`;
  return (
    <DetailsPanel
      title="Event details"
      onClose={onClose}
      footer={
        <>
          {link ? (
            <Link to={link} className="pf-v6-c-button pf-m-secondary glodrik-event-view">
              View {resource.type.toLowerCase()} <ExternalLinkAltIcon />
            </Link>
          ) : (
            <span />
          )}
          <Copy text={JSON.stringify(e, null, 2)} label="Copy event JSON">
            Copy event JSON
          </Copy>
        </>
      }
    >
      <div className="glodrik-event-title">
        <Title headingLevel="h3" size="xl">
          {eventTitle(e.action)}
        </Title>
        <Result e={e} />
      </div>
      <dl className="glodrik-event-facts">
        <div>
          <dt>Event</dt>
          <dd>
            <span className="glodrik-mono">#{e.id}</span>
            <Copy text={String(e.id)} label="Copy the event number" />
          </dd>
        </div>
        <div>
          <dt>Time</dt>
          <dd>
            <span title={TIME_ZONE}>{time}</span>
          </dd>
        </div>
        <div>
          <dt>Actor</dt>
          <dd>
            {e.actor_name}
            {e.actor_type === "anonymous" && (
              <span className="glodrik-muted"> (not signed in)</span>
            )}
          </dd>
        </div>
        <div>
          <dt>Source</dt>
          <dd>{eventSource(e)}</dd>
        </div>
        <div>
          <dt>Address</dt>
          <dd>
            {e.source ?? "–"}
            {e.forwarded_for ? (
              <span className="glodrik-muted"> (forwarded for {e.forwarded_for})</span>
            ) : null}
          </dd>
        </div>
        <div>
          <dt>Resource</dt>
          <dd>
            {resource.name} <span className="glodrik-muted">({resource.type})</span>
          </dd>
        </div>
        <div>
          <dt>Request</dt>
          <dd>
            <span className="glodrik-mono">{e.request_id ?? "–"}</span>
          </dd>
        </div>
      </dl>
      {(change.rows.length > 0 || reason) && (
        <div className="glodrik-event-change">
          <Title headingLevel="h3" size="lg">
            {reason ? "Reason" : "Change"}
          </Title>
          {reason && <p>{reason.charAt(0).toUpperCase() + reason.slice(1)}</p>}
          {change.principal && (
            <dl className="glodrik-event-facts">
              <div>
                <dt>Principal</dt>
                <dd>{change.principal}</dd>
              </div>
            </dl>
          )}
          {!reason && (
            <table className="glodrik-event-diff" aria-label="Change">
              <tbody>
                {change.rows.map((r) => (
                  <ChangeRows
                    key={r.field}
                    row={r}
                    single={change.rows.length === 1 && !!change.principal}
                  />
                ))}
              </tbody>
            </table>
          )}
        </div>
      )}
    </DetailsPanel>
  );
}

/** A changed field: before and after on two rows, as the mockup has it; one field of many with its name. */
function ChangeRows({
  row,
  single,
}: {
  row: { field: string; before: string | null; after: string | null };
  single: boolean;
}) {
  return (
    <>
      {!single && (
        <tr className="glodrik-event-field">
          <th colSpan={2} scope="rowgroup">
            {row.field}
          </th>
        </tr>
      )}
      {row.before !== null && (
        <tr>
          <th scope="row">Before</th>
          <td>{row.before}</td>
        </tr>
      )}
      {row.after !== null && (
        <tr className="glodrik-event-after">
          <th scope="row">After</th>
          <td>{row.after}</td>
        </tr>
      )}
    </>
  );
}
