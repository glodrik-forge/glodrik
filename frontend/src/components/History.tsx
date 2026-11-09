import { Link } from "react-router";
import { Alert, Title, Tooltip } from "@patternfly/react-core";
import { api, type AuditEntry, type AuditPage } from "../api";
import { actionLabel, isChange, show, typeLabel } from "../audit";
import { formatAgo, formatTime } from "./format";
import { useLoad } from "./useLoad";
import "./history.css";

const MAX_FIELDS = 4;
const cut = (v: string, n = 60) => (v.length > n ? `${v.slice(0, n - 1)}…` : v);

/** What an entry changed, a few fields: "description: – → for the lab". */
function Changes({ e }: { e: AuditEntry }) {
  const fields = Object.entries(e.changes);
  if (!fields.length) return null;
  const updated = e.action.endsWith(".updated");
  const shown = fields.slice(0, MAX_FIELDS);
  return (
    <ul className="sindri-history-changes">
      {shown.map(([k, v]) => (
        <li key={k}>
          <span className="sindri-history-field">{k}</span>{" "}
          {updated && isChange(v) ? <><code>{cut(show(v.old))}</code> → <code>{cut(show(v.new))}</code></>
            : <code>{cut(show(v))}</code>}
        </li>
      ))}
      {fields.length > shown.length && <li className="sindri-muted">and {fields.length - shown.length} more</li>}
    </ul>
  );
}

/** An object's recent entries in the audit log (path: its history endpoint), newest first, with a link
 * to all of them on the audit log page for those who may open it. */
export function History({ title, description, path, owner, auditLink }: {
  title: string; description: string; path: string; owner: string; auditLink?: string | null;
}) {
  const log = useLoad((s) => api.get<AuditPage>(path, s), [path]);
  const items = log.data?.items ?? [];
  return (
    <section className="sindri-panel sindri-card sindri-history" aria-label={title}>
      <header className="sindri-card-head sindri-card-head-tall">
        <div>
          <Title headingLevel="h2" size="lg">{title}</Title>
          <div className="sindri-muted sindri-small">{description}</div>
        </div>
        {auditLink && log.data && log.data.total > items.length && (
          <Link to={auditLink} className="sindri-history-all">All {log.data.total} in the audit log</Link>
        )}
      </header>
      <div className="sindri-card-body">
        {log.error && <Alert variant="danger" isInline isPlain title={log.error} />}
        {log.data && !items.length && <p className="sindri-muted">Nothing recorded yet.</p>}
        <ol className="sindri-history-list">
          {items.map((e) => {
            const [type] = e.action.split(".", 1);
            return (
              <li key={e.id}>
                <Tooltip content={formatTime(e.time)}>
                  <span className="sindri-history-time" tabIndex={0}>{formatAgo(e.time)}</span>
                </Tooltip>
                <div>
                  <div>
                    <strong>{actionLabel(e.action)}</strong>
                    {type !== owner && <> {typeLabel(e.object_type).toLowerCase()} <strong>{e.object_name}</strong></>}
                    <span className="sindri-muted"> by {e.actor_name}</span>
                  </div>
                  <Changes e={e} />
                </div>
              </li>
            );
          })}
        </ol>
        {auditLink && log.data && log.data.total > 0 && log.data.total <= items.length && (
          <Link to={auditLink} className="sindri-history-all">Open in the audit log</Link>
        )}
      </div>
    </section>
  );
}
