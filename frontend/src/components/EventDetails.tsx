import { useState } from "react";
import { Link, useLocation } from "react-router";
import { Button, Title, Tooltip } from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import CopyIcon from "@patternfly/react-icons/dist/esm/icons/copy-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import type { AuditEntry } from "../api";
import { eventChange, eventFailed, eventResource, eventSource, eventTitle, objectLink } from "../audit";
import "./event-details.css";

const TIME_ZONE = Intl.DateTimeFormat().resolvedOptions().timeZone;

/** An event's result, as the project page's status badge. */
export function Result({ e }: { e: Pick<AuditEntry, "action"> }) {
  return eventFailed(e)
    ? <span className="sindri-badge sindri-badge-danger sindri-result"><ExclamationCircleIcon />Failed</span>
    : <span className="sindri-badge sindri-badge-success sindri-result"><CheckCircleIcon />Success</span>;
}

function Copy({ text, label, children }: { text: string; label: string; children?: React.ReactNode }) {
  const [done, setDone] = useState(false);
  const copy = () => void navigator.clipboard?.writeText(text).then(() => {
    setDone(true);
    setTimeout(() => setDone(false), 1500);
  });
  return children ? (
    <Button variant="secondary" icon={<CopyIcon />} onClick={copy}>{done ? "Copied" : children}</Button>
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
  const link = objectLink(e)?.split("?")[0] === here ? null : objectLink(e);  // not the page it's shown on
  const reason = typeof e.changes.reason === "string" ? e.changes.reason : null;
  const time = new Date(e.time).toLocaleString(undefined, {
    day: "2-digit", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", timeZoneName: "short",
  });
  return (
    <section className="sindri-panel sindri-event" aria-label="Event details">
      <header className="sindri-event-head">
        <Title headingLevel="h2" size="lg">Event details</Title>
        <Button variant="plain" aria-label="Close the details" icon={<TimesIcon />} onClick={onClose} />
      </header>
      <div className="sindri-event-body">
        <div className="sindri-event-title">
          <Title headingLevel="h3" size="xl">{eventTitle(e.action)}</Title>
          <Result e={e} />
        </div>
        <dl className="sindri-event-facts">
          <div><dt>Event</dt><dd><span className="sindri-mono">#{e.id}</span><Copy text={String(e.id)} label="Copy the event number" /></dd></div>
          <div><dt>Time</dt><dd><span title={TIME_ZONE}>{time}</span></dd></div>
          <div><dt>Actor</dt><dd>{e.actor_name}{e.actor_type === "anonymous" && <span className="sindri-muted"> (not signed in)</span>}</dd></div>
          <div><dt>Source</dt><dd>{eventSource(e)}</dd></div>
          <div><dt>Address</dt><dd>{e.source ?? "–"}{e.forwarded_for ? <span className="sindri-muted"> (forwarded for {e.forwarded_for})</span> : null}</dd></div>
          <div><dt>Resource</dt><dd>{resource.name} <span className="sindri-muted">({resource.type})</span></dd></div>
          <div><dt>Request</dt><dd><span className="sindri-mono">{e.request_id ?? "–"}</span></dd></div>
        </dl>
        {(change.rows.length > 0 || reason) && (
          <div className="sindri-event-change">
            <Title headingLevel="h3" size="lg">{reason ? "Reason" : "Change"}</Title>
            {reason && <p>{reason.charAt(0).toUpperCase() + reason.slice(1)}</p>}
            {change.principal && (
              <dl className="sindri-event-facts"><div><dt>Principal</dt><dd>{change.principal}</dd></div></dl>
            )}
            {!reason && (
              <table className="sindri-event-diff" aria-label="Change">
                <tbody>
                  {change.rows.map((r) => (
                    <ChangeRows key={r.field} row={r} single={change.rows.length === 1 && !!change.principal} />
                  ))}
                </tbody>
              </table>
            )}
          </div>
        )}
      </div>
      <footer className="sindri-event-foot">
        {link ? (
          <Link to={link} className="pf-v6-c-button pf-m-secondary sindri-event-view">
            View {resource.type.toLowerCase()} <ExternalLinkAltIcon />
          </Link>
        ) : <span />}
        <Copy text={JSON.stringify(e, null, 2)} label="Copy event JSON">Copy event JSON</Copy>
      </footer>
    </section>
  );
}

/** A changed field: before and after on two rows, as the mockup has it; one field of many with its name. */
function ChangeRows({ row, single }: { row: { field: string; before: string | null; after: string | null }; single: boolean }) {
  return (
    <>
      {!single && <tr className="sindri-event-field"><th colSpan={2} scope="rowgroup">{row.field}</th></tr>}
      {row.before !== null && <tr><th scope="row">Before</th><td>{row.before}</td></tr>}
      {row.after !== null && <tr className="sindri-event-after"><th scope="row">After</th><td>{row.after}</td></tr>}
    </>
  );
}

