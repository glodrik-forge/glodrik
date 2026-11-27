import { useState } from "react";
import { Alert, Button, Title, Tooltip } from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import { api, type AuditEntry, type AuditPage } from "../api";
import { historySentence, historyTone } from "../audit";
import { formatStart } from "../pages/JobRuns";
import { EventDetails } from "./EventDetails";
import { OpenListLink } from "./OpenListLink";
import { formatTime } from "./format";
import { useLoad } from "./useLoad";
import "./history.css";

const PAGE = 5;

function Entry({ e, owner, selected, onSelect }: {
  e: AuditEntry; owner: string; selected: boolean; onSelect: (e: AuditEntry) => void;
}) {
  const sentence = historySentence(e, owner).map((p, i) => (p.strong ? <strong key={i}>{p.text}</strong> : <span key={i}>{p.text}</span>));
  return (
    <li>
      <button type="button" className="glodrik-history-row" aria-pressed={selected} onClick={() => onSelect(e)}>
        <span className={`glodrik-history-dot glodrik-history-${historyTone(e)}`} aria-hidden />
        <span className="glodrik-history-text">{sentence}</span>
        <span className="glodrik-history-meta">
          {e.actor_name} · <Tooltip content={formatTime(e.time)}><span>{formatStart(e.time)}</span></Tooltip>
        </span>
        <AngleRightIcon className="glodrik-history-chevron" aria-hidden />
      </button>
    </li>
  );
}

/** An object's recent entries in the audit log (path: its history endpoint), newest first, one sentence
 * each; one opens in full (EventDetails) beside the list, as on the audit log page. The audit log page is linked for those who may open
 * it; others page through here. */
export function History({ title, path, owner, auditLink, note, refresh }: {
  title: string; path: string; owner: string; auditLink?: string | null; note: string; refresh?: number;
}) {
  const [limit, setLimit] = useState(PAGE);
  const [selected, setSelected] = useState<AuditEntry | null>(null);
  const onSelect = (e: AuditEntry) => setSelected((cur) => (cur?.id === e.id ? null : e));
  const sep = path.includes("?") ? "&" : "?";
  const log = useLoad((s) => api.get<AuditPage>(`${path}${sep}limit=${limit}`, s), [path, limit, refresh]);
  const items = log.data?.items ?? [];
  const more = (log.data?.total ?? 0) > items.length;
  return (
    <div className={`glodrik-history-wrap${selected ? " glodrik-history-split" : ""}`}>
      <div>
      <section className="glodrik-panel glodrik-history" aria-label={title}>
        <header className="glodrik-history-head">
          <Title headingLevel="h2" size="lg">{title}</Title>
          {auditLink && <OpenListLink to={auditLink} list="audit log" />}
        </header>
        {log.error && <Alert variant="danger" isInline isPlain title={log.error} className="glodrik-history-empty" />}
        {log.data && !items.length && <p className="glodrik-history-empty glodrik-muted">Nothing recorded yet.</p>}
        <ol className="glodrik-history-list">
          {items.map((e) => <Entry key={e.id} e={e} owner={owner} selected={e.id === selected?.id} onSelect={onSelect} />)}
        </ol>
        {more && !auditLink && (
          <div className="glodrik-history-more">
            <Button variant="link" isInline onClick={() => setLimit((l) => l + PAGE * 2)}>Show more</Button>
          </div>
        )}
      </section>
      <p className="glodrik-history-note glodrik-muted glodrik-small">{note}</p>
      </div>
      {selected && <EventDetails e={selected} onClose={() => setSelected(null)} />}
    </div>
  );
}
