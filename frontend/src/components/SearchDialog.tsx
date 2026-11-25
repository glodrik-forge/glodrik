/** Search anything (docs: design/search.md): the dialog behind the header's search button and Ctrl/Cmd+K. Pages
 * whose name matches, then the API's hits by kind (GET /api/search), each kind with a link to its whole list where
 * there are more. The arrow keys move through the options, Enter opens one, Escape closes. */
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useNavigate } from "react-router";
import { Alert, Modal, ModalBody, SearchInput, Spinner } from "@patternfly/react-core";
import { api, CREDENTIAL_KINDS, type CredentialKind, type JobStatus, type SearchResult } from "../api";
import { useOrg } from "../org";
import { allLink, hitLink, KIND_LABELS, matchingPages, options, searchable, type Page } from "../search";
import { formatTime } from "./format";
import { StatusLabel } from "./StatusLabel";
import "./search-dialog.css";

const DEBOUNCE_MS = 150;

export function SearchDialog({ pages, onClose }: { pages: Page[]; onClose: () => void }) {
  const { current: org } = useOrg();
  const navigate = useNavigate();
  const [q, setQ] = useState("");
  const [result, setResult] = useState<SearchResult | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [active, setActive] = useState(0);
  const list = useRef<HTMLDivElement>(null);

  useEffect(() => {
    if (!searchable(q)) {
      setResult(null);
      setLoading(false);
      setError(null);
      return;
    }
    const abort = new AbortController();
    setLoading(true);
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ q: q.trim() });
      if (org) params.set("organization", org.id);
      api.get<SearchResult>(`/search?${params}`, abort.signal)
        .then((r) => { setResult(r); setError(null); })
        .catch((e) => { if (!abort.signal.aborted) setError(String(e.message ?? e)); })
        .finally(() => { if (!abort.signal.aborted) setLoading(false); });
    }, DEBOUNCE_MS);
    return () => { clearTimeout(timer); abort.abort(); };
  }, [q, org]);

  const shownPages = useMemo(() => matchingPages(pages, q), [pages, q]);
  const groups = useMemo(() => (searchable(q) ? result?.groups ?? [] : []), [result, q]);
  const all = useMemo(() => options(shownPages, groups, q), [shownPages, groups, q]);
  useEffect(() => setActive(0), [all.length, q]);
  useEffect(() => {
    list.current?.querySelector('[aria-selected="true"]')?.scrollIntoView({ block: "nearest" });
  }, [active]);

  function open(to: string) {
    onClose();
    navigate(to);
  }

  function onKeyDown(e: React.KeyboardEvent) {
    if (!all.length) return;
    if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setActive((i) => (i + (e.key === "ArrowDown" ? 1 : all.length - 1)) % all.length);
    } else if (e.key === "Enter") {
      e.preventDefault();
      open(all[active]!.to);
    }
  }

  // Each option's index in `all`, so a row knows whether it's the active one.
  const index = new Map(all.map((o, i) => [o.key, i]));
  const option = (key: string, to: string, children: React.ReactNode, className = "") => {
    const i = index.get(key)!;
    return (
      <Link key={key} to={to} id={`glodrik-search-${i}`} role="option" aria-selected={i === active}
        className={`glodrik-search-option ${className}`} tabIndex={-1}
        onMouseMove={() => i !== active && setActive(i)} onClick={(e) => { e.preventDefault(); open(to); }}>
        {children}
      </Link>
    );
  };
  const nothing = searchable(q) && !loading && !error && result && !groups.length && !shownPages.length;

  return (
    <Modal isOpen onClose={onClose} variant="medium" position="top" aria-label="Search Glodrik"
      className="glodrik-search-dialog" elementToFocus="#glodrik-search-input">
      <ModalBody>
        <div onKeyDown={onKeyDown}>
          <SearchInput value={q} onChange={(_, v) => setQ(v)} onClear={() => setQ("")}
            placeholder="Search templates, hosts, jobs and more…"
            aria-label="Search Glodrik"
            inputProps={{ id: "glodrik-search-input", role: "combobox", "aria-expanded": all.length > 0, "aria-controls": "glodrik-search-results",
              "aria-activedescendant": all.length ? `glodrik-search-${active}` : undefined, "aria-autocomplete": "list" }} />
          <div className="glodrik-search-results" id="glodrik-search-results" role="listbox" aria-label="Results"
            ref={list}>
            {shownPages.length > 0 && (
              <section role="group" aria-label="Pages">
                <h3 className="glodrik-search-kind">Pages</h3>
                {shownPages.map((p) => option(`page:${p.to}`, p.to, <span className="glodrik-strong">{p.label}</span>))}
              </section>
            )}
            {groups.map((g) => {
              const more = allLink(g.kind, q);
              return (
                <section key={g.kind} role="group" aria-label={KIND_LABELS[g.kind]}>
                  <h3 className="glodrik-search-kind">{KIND_LABELS[g.kind]} <span className="glodrik-muted">{g.total}</span></h3>
                  {g.hits.map((h) => option(`${g.kind}:${h.id}`, hitLink(g.kind, h), (
                    <>
                      <span className="glodrik-search-name">
                        <span className="glodrik-strong">{h.name}</span>
                        {h.number != null && <span className="glodrik-muted"> #{h.number}</span>}
                      </span>
                      <span className="glodrik-search-detail glodrik-muted glodrik-small">
                        {g.kind === "credential" && h.type ? `${CREDENTIAL_KINDS[h.type as CredentialKind] ?? h.type} · ` : ""}
                        {h.detail}
                        {h.time && `${h.detail ? " · " : ""}${formatTime(h.time)}`}
                      </span>
                      {g.kind === "job" && h.type && <StatusLabel status={h.type as JobStatus} />}
                    </>
                  )))}
                  {more && g.total > g.hits.length && option(`all:${g.kind}`, more,
                    <span>View all {g.total} {KIND_LABELS[g.kind].toLowerCase()}</span>, "glodrik-search-all")}
                </section>
              );
            })}
          </div>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <p className="glodrik-search-foot glodrik-muted glodrik-small">
            {loading ? <><Spinner size="sm" aria-label="Searching" /> Searching…</>
              : nothing ? <>Nothing found for “{q.trim()}”.</>
                : !searchable(q) ? <>Type two letters or more; #123 finds job 123.</>
                  : <>↑ ↓ to move · Enter to open · Esc to close</>}
          </p>
        </div>
      </ModalBody>
    </Modal>
  );
}
