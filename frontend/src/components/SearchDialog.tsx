// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Search anything (docs: design/search.md): the header's search dialog (Ctrl/Cmd+K), over the navigation's pages
 * and GET /api/search. Three hits per kind, filter chips by kind, "Open list" in a kind's heading to its list
 * searched for the query, and "Show 10 more" in the footer: the next hits in the dialog's order (with one kind
 * chosen, that kind's), asked for kind by kind. */

import {
  Alert,
  Button,
  Modal,
  ModalBody,
  ModalFooter,
  SearchInput,
  Spinner,
  ToggleGroup,
  ToggleGroupItem,
} from "@patternfly/react-core";
import FileAltIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import { type KeyboardEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import {
  api,
  CREDENTIAL_KINDS,
  type CredentialKind,
  type JobStatus,
  type SearchGroup,
  type SearchKind,
  type SearchResult,
} from "../api";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { useOrg } from "../org";
import {
  addHits,
  allLink,
  hitLink,
  KIND_LABELS,
  matchingPages,
  morePlan,
  options,
  type Page,
  searchable,
} from "../search";
import { CredentialIcon } from "./CredentialIcon";
import { formatTime } from "./format";
import { OpenListLink } from "./OpenListLink";
import { StatusLabel } from "./StatusLabel";
import "./search-dialog.css";

const DEBOUNCE_MS = 150;
const PREVIEW_LIMIT = 3;
const MORE_LIMIT = 10;
const INPUT_ID = "glodrik-search-input";
const RESULTS_ID = "glodrik-search-results";

export function SearchDialog({ pages, onClose }: { pages: Page[]; onClose: () => void }) {
  const { current: org } = useOrg();
  // No key: the organizations load after the page, and a remount then would lose what was typed already.
  return <SearchPanel organization={org?.id} pages={pages} onClose={onClose} />;
}

function SearchPanel({
  organization,
  pages,
  onClose,
}: {
  organization?: string;
  pages: Page[];
  onClose: () => void;
}) {
  const [q, setQ] = useState("");
  // The hits of a query in an organization: those of another one are not shown.
  const [result, setResult] = useState<{
    query: string;
    organization?: string;
    groups: SearchGroup[];
  } | null>(null);
  const [attempt, setAttempt] = useState(0);
  const [loadingMore, setLoadingMore] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [kind, setKind] = useState<SearchKind | "all" | "pages">("all");
  const [selected, setSelected] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);
  const list = useRef<HTMLDivElement>(null);
  const moreRequest = useRef<AbortController | null>(null);
  const query = q.trim();

  // The first few hits of every kind, as the query is typed.
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (!searchable(query)) return;
    const abort = new AbortController();
    const timer = setTimeout(() => {
      const params = new URLSearchParams({ q: query, limit: String(PREVIEW_LIMIT) });
      if (organization) params.set("organization", organization);
      api
        .get<SearchResult>(`/search?${params}`, abort.signal)
        .then((page) => setResult({ query, organization, groups: page.groups }))
        .catch((e) => {
          if (!abort.signal.aborted) setError(e instanceof Error ? e.message : String(e));
        });
    }, DEBOUNCE_MS);
    return () => {
      clearTimeout(timer);
      abort.abort();
    };
  }, [query, organization, attempt]);

  function changeQuery(value: string) {
    setQ(value);
    if (value.trim() === query) return;
    moreRequest.current?.abort();
    setResult(null);
    setError(null);
    setLoadingMore(false);
    setKind("all");
    setSelected(null);
    if (list.current) list.current.scrollTop = 0;
  }

  const current = result?.query === query && result.organization === organization ? result : null;
  const loading = searchable(query) && !current && !error;
  const matchedPages = matchingPages(pages, query);
  const groups = current?.groups ?? [];
  const shownPages = kind === "all" || kind === "pages" ? matchedPages : [];
  const shownGroups = groups.filter((group) => kind === "all" || kind === group.kind);
  const all = options(shownPages, shownGroups, query);
  const activeIndex = all.findIndex(({ key }) => key === selected);
  const active =
    activeIndex >= 0 ? activeIndex : all.findIndex(({ key }) => !key.startsWith("list:"));
  const total = matchedPages.length + groups.reduce((sum, group) => sum + group.total, 0);
  const types = groups.length + Number(matchedPages.length > 0);
  const shownTotal = shownPages.length + shownGroups.reduce((sum, group) => sum + group.total, 0);
  const shownHits =
    shownPages.length + shownGroups.reduce((sum, group) => sum + group.hits.length, 0);
  // "Show more": the next hits of the kinds shown, in their order (with one kind chosen, only that kind's), until
  // all are shown.
  const plan = morePlan(shownGroups, MORE_LIMIT);
  const more = plan.reduce((sum, request) => sum + request.limit, 0);

  function changeKind(value: typeof kind) {
    setKind(value);
    setSelected(null);
    if (list.current) list.current.scrollTop = 0;
  }

  async function showMore() {
    if (!plan.length || loadingMore) return;
    const abort = new AbortController();
    moreRequest.current = abort;
    setLoadingMore(true);
    setError(null);
    input.current?.focus();
    try {
      const pages = await Promise.all(
        plan.map(({ kind, offset, limit }) => {
          const params = new URLSearchParams({
            q: query,
            kind,
            limit: String(limit),
            offset: String(offset),
          });
          if (organization) params.set("organization", organization);
          return api.get<SearchResult>(`/search?${params}`, abort.signal);
        }),
      );
      if (abort.signal.aborted) return;
      const found = pages.flatMap((page) => page.groups);
      setResult((previous) =>
        previous && previous.query === query && previous.organization === organization
          ? { query, organization, groups: addHits(previous.groups, found) }
          : previous,
      );
      // The first new hit becomes the active one, so the arrow keys go on from there.
      const first = found
        .find((group) => group.kind === plan[0]!.kind)
        ?.hits.find(({ id }) => !groups.some((group) => group.hits.some((hit) => hit.id === id)));
      if (first) setSelected(`${plan[0]!.kind}:${first.id}`);
    } catch (e) {
      if (!abort.signal.aborted) setError(e instanceof Error ? e.message : String(e));
    } finally {
      if (!abort.signal.aborted) setLoadingMore(false);
    }
  }

  useEffect(() => {
    if (selected)
      document.getElementById(`${RESULTS_ID}-${active}`)?.scrollIntoView({ block: "nearest" });
  }, [selected, active]);

  function onKeyDown(event: KeyboardEvent) {
    if (active < 0 || event.nativeEvent.isComposing) return;
    if (event.key === "ArrowDown" || event.key === "ArrowUp") {
      event.preventDefault();
      const next = (active + (event.key === "ArrowDown" ? 1 : all.length - 1)) % all.length;
      setSelected(all[next]!.key);
    } else if (event.key === "Enter") {
      event.preventDefault();
      document.getElementById(`${RESULTS_ID}-${active}`)?.click();
    }
  }

  const index = new Map(all.map(({ key }, i) => [key, i]));
  // An option of the listbox: a hit or a page, or with `list` a kind's "Open list".
  function option(key: string, to: string, children: ReactNode | null, list?: string) {
    const i = index.get(key)!;
    const props = {
      key,
      to,
      id: `${RESULTS_ID}-${i}`,
      role: "option",
      "aria-selected": i === active,
      tabIndex: -1,
      onMouseEnter: () => setSelected(key),
      onClick: (event: React.MouseEvent) => {
        if (!event.ctrlKey && !event.metaKey && !event.shiftKey && !event.altKey) onClose();
      },
    };
    return list ? (
      <OpenListLink {...props} list={list} className="glodrik-search-list" />
    ) : (
      <Link {...props} className="glodrik-search-option">
        {children}
      </Link>
    );
  }

  return (
    <Modal
      isOpen
      onEscapePress={onClose}
      position="top"
      positionOffset="clamp(0.75rem, 3vh, 2rem)"
      width="min(60rem, calc(100% - 1.5rem))"
      aria-label="Search Glodrik"
      className="glodrik-search-dialog"
      elementToFocus={`#${INPUT_ID}`}
    >
      <div className="glodrik-search-header">
        <div className="glodrik-search-field">
          <SearchInput
            ref={input}
            value={q}
            onChange={(_, value) => changeQuery(value)}
            onClear={() => changeQuery("")}
            placeholder="Search templates, hosts, jobs and more…"
            aria-label="Search Glodrik"
            resetButtonLabel="Clear search"
            inputProps={{
              id: INPUT_ID,
              maxLength: 200,
              role: "combobox",
              "aria-expanded": active >= 0,
              "aria-controls": RESULTS_ID,
              "aria-activedescendant": active >= 0 ? `${RESULTS_ID}-${active}` : undefined,
              "aria-autocomplete": "list",
              onKeyDown,
            }}
          />
        </div>
        <Button
          variant="secondary"
          size="sm"
          className="glodrik-search-close"
          icon={<TimesIcon />}
          onClick={onClose}
          aria-label="Close search"
        />
        {total > 0 && (
          <div className="glodrik-search-filters">
            <ToggleGroup
              aria-label="Filter search by type"
              className="glodrik-toggle-group-spaced"
              isCompact
            >
              <ToggleGroupItem
                text={`All ${total}`}
                isSelected={kind === "all"}
                onChange={() => changeKind("all")}
              />
              {matchedPages.length > 0 && (
                <ToggleGroupItem
                  text={`Pages ${matchedPages.length}`}
                  isSelected={kind === "pages"}
                  onChange={() => changeKind("pages")}
                />
              )}
              {groups.map((group) => (
                <ToggleGroupItem
                  key={group.kind}
                  text={`${KIND_LABELS[group.kind]} ${group.total}`}
                  isSelected={kind === group.kind}
                  onChange={() => changeKind(group.kind)}
                />
              ))}
            </ToggleGroup>
          </div>
        )}
        <p className="glodrik-search-count glodrik-muted glodrik-small" role="status">
          {loading ? (
            <>
              <Spinner size="sm" aria-hidden="true" /> Searching…
            </>
          ) : total > 0 ? (
            `${shownHits < shownTotal ? `${shownHits} of ` : ""}${shownTotal} ${shownTotal === 1 ? "result" : "results"}${
              kind === "all" ? ` across ${types} resource ${types === 1 ? "type" : "types"}` : ""
            }`
          ) : error ? null : current ? (
            <>Nothing found for “{query}”.</>
          ) : (
            <>Type two letters or more. #123 finds job 123.</>
          )}
        </p>
        {error && (
          <div className="glodrik-search-error">
            <Alert variant="danger" isInline isPlain title={error} />
          </div>
        )}
      </div>

      <ModalBody className="glodrik-search-body" hidden={!all.length}>
        <div
          className="glodrik-search-results"
          id={RESULTS_ID}
          role="listbox"
          aria-label="Results"
          ref={list}
        >
          {shownPages.length > 0 && (
            <section role="group" aria-label="Pages">
              <SearchHeading label="Pages" total={shownPages.length} icon={<FileAltIcon />} />
              {shownPages.map((page) =>
                option(
                  `page:${page.to}`,
                  page.to,
                  <>
                    <span className="glodrik-search-icon" aria-hidden="true">
                      {page.icon ?? <FileAltIcon />}
                    </span>
                    <span className="glodrik-search-text glodrik-strong">{page.label}</span>
                  </>,
                ),
              )}
            </section>
          )}
          {shownGroups.map((group) => {
            const label = KIND_LABELS[group.kind];
            const Icon = KIND_ICONS[group.kind];
            const tone = toneClass(KIND_TONES[group.kind]);
            const listTo = allLink(group.kind, query);
            return (
              <section key={group.kind} role="group" aria-label={label}>
                <SearchHeading label={label} total={group.total} icon={<Icon className={tone} />}>
                  {listTo && option(`list:${group.kind}`, listTo, null, label.toLowerCase())}
                </SearchHeading>
                {group.hits.map((hit) =>
                  option(
                    `${group.kind}:${hit.id}`,
                    hitLink(group.kind, hit),
                    <>
                      <span className="glodrik-search-icon" aria-hidden="true">
                        {group.kind === "credential" ? (
                          <CredentialIcon kind={hit.type} />
                        ) : (
                          <Icon className={tone} />
                        )}
                      </span>
                      <span className="glodrik-search-text">
                        <span className="glodrik-search-name">
                          <span className="glodrik-strong glodrik-ellipsis">{hit.name}</span>
                          {hit.number != null && (
                            <span className="glodrik-count-chip glodrik-small">#{hit.number}</span>
                          )}
                        </span>
                        {(hit.detail || hit.time || (group.kind === "credential" && hit.type)) && (
                          <span className="glodrik-ellipsis glodrik-muted glodrik-small">
                            {[
                              group.kind === "credential" &&
                                hit.type &&
                                (CREDENTIAL_KINDS[hit.type as CredentialKind] ?? hit.type),
                              hit.detail,
                              hit.time && formatTime(hit.time),
                            ]
                              .filter(Boolean)
                              .join(" · ")}
                          </span>
                        )}
                      </span>
                      {group.kind === "job" && hit.type && (
                        <StatusLabel status={hit.type as JobStatus} />
                      )}
                    </>,
                  ),
                )}
              </section>
            );
          })}
        </div>
      </ModalBody>

      {(more > 0 || (error && !current)) && (
        <ModalFooter className="glodrik-search-footer">
          {more > 0 ? (
            <Button
              variant="secondary"
              size="sm"
              isLoading={loadingMore}
              isDisabled={loadingMore}
              onClick={showMore}
            >
              Show {more} more {more === 1 ? "result" : "results"}
            </Button>
          ) : (
            <Button
              variant="secondary"
              size="sm"
              onClick={() => {
                setError(null);
                setAttempt((n) => n + 1);
              }}
            >
              Retry search
            </Button>
          )}
        </ModalFooter>
      )}
    </Modal>
  );
}

function SearchHeading({
  label,
  total,
  icon,
  children,
}: {
  label: string;
  total: number;
  icon: ReactNode;
  children?: ReactNode;
}) {
  return (
    <div className="glodrik-search-group-header">
      <h2>
        <span className="glodrik-search-icon" aria-hidden="true">
          {icon}
        </span>
        {label}
        <span className="glodrik-count-chip glodrik-small">{total}</span>
      </h2>
      {children}
    </div>
  );
}
