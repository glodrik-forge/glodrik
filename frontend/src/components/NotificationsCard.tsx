/** Which notifiers a place sends to, and for which events (docs: design/notifications.md): a tab of its own on the
 * template, project, inventory and organization pages, beside Schedules (NotificationsTab), and a dialog for teams
 * and folders (NotificationsModal). Attaching
 * needs edit on the place and use on the notifier. */
import { useState } from "react";
import { Link } from "react-router";
import {
  Alert, Button, Checkbox, EmptyState, EmptyStateBody, MenuToggle, Modal, ModalBody, ModalFooter, ModalHeader, SearchInput,
  Select, SelectList, SelectOption, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import EnvelopeIcon from "@patternfly/react-icons/dist/esm/icons/envelope-icon";
import HashtagIcon from "@patternfly/react-icons/dist/esm/icons/hashtag-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import BellIcon from "@patternfly/react-icons/dist/esm/icons/bell-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { api, can, usableBy, type Notifier, type NotifyEvent, type Subscription, type SubscriptionScope } from "../api";
import { toneClass } from "../kindIcons";
import { FilterSelect } from "./FilterSelect";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";
import { History, type TabHistory } from "./History";
import "./notifications-card.css";

export const EVENT_LABELS: Record<NotifyEvent, string> = {
  started: "Started", succeeded: "Succeeded", failed: "Failed", not_started: "Didn't start",
};
const EVENT_HELP: Record<NotifyEvent, string> = {
  started: "A job started", succeeded: "A job succeeded", failed: "A job failed or couldn't run",
  not_started: "A scheduled run didn't start (skipped, missed, refused)",
};

/** What a place's events are, in words, for the card's note. */
const SCOPE_NOTES: Record<SubscriptionScope, string> = {
  organization: "Every job and sync of the organization; attach notifiers closer (a template, folder, project or inventory) for less.",
  team: "Every job and sync of the team.",
  folder: "Jobs of the templates in this folder and its subfolders.",
  template: "This template's jobs, and its schedules' runs that didn't start.",
  project: "The project's syncs.",
  inventory: "Its sources' syncs.",
};

const EVENTS = Object.keys(EVENT_LABELS) as NotifyEvent[];
const EVENT_OPTIONS = EVENTS.map((e) => ({ value: e, label: EVENT_LABELS[e] }));
/** An event's icon in the colour of the state it reports (theme.css): started runs, didn't start is grey. */
const EVENT_ICONS: Record<NotifyEvent, React.ReactNode> = {
  started: <InProgressIcon className="glodrik-event-started" />, succeeded: <CheckCircleIcon className="glodrik-event-succeeded" />,
  failed: <ExclamationCircleIcon className="glodrik-event-failed" />, not_started: <BanIcon className="glodrik-event-not-started" />,
};
/** A notifier's type: generic icons, not the services' logos (their brand rules forbid recolouring them). */
const KIND_ICONS: Record<Notifier["kind"], typeof BellIcon> = { email: EnvelopeIcon, teams: UsersIcon, slack: HashtagIcon };
const KIND_LABELS: Record<Notifier["kind"], string> = { email: "E-mail", teams: "Microsoft Teams", slack: "Slack" };

/** A place's notifiers as a list: search, an Event filter and Add notifier, one column per event (a checkbox
 * each), Remove in the row's menu. tiles: the events' counts above it, choosing the Event filter (the tab). */
export function NotificationsTable({ scope, organizationId, ownerTeam, canEdit, note = true, tiles = false, history }: {
  scope: { type: SubscriptionScope; id: string }; organizationId: string; canEdit: boolean; note?: boolean; tiles?: boolean;
  /** The place's team (null: the organization's): only notifiers it may use are offered (usableBy). */
  ownerTeam: string | null;
  /** Below the list on a tab: its notifiers' Recent changes. */
  history?: TabHistory;
}) {
  const subs = useLoad((s) => api.get<Subscription[]>(`/notification-subscriptions?scope_type=${scope.type}&scope_id=${scope.id}`, s),
    [scope.type, scope.id]);
  const notifiers = useLoad((s) => api.get<Notifier[]>(`/notifiers?organization=${organizationId}`, s), [organizationId]);
  const [addOpen, setAddOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [events, setEvents] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const all = subs.data ?? [];
  const byId = new Map((notifiers.data ?? []).map((n) => [n.id, n]));
  const attached = new Set(all.map((x) => x.notifier_id));
  const choices = (notifiers.data ?? []).filter((n) => can(n, "use") && usableBy(n, ownerTeam) && !attached.has(n.id));
  const q = search.trim().toLowerCase();
  const shown = all.filter((x) => (!q || (x.notifier_name ?? "").toLowerCase().includes(q))
    && (!events.length || events.some((e) => x.events.includes(e as NotifyEvent))));
  const paging = usePaging(shown, JSON.stringify([search, events]));
  const filtered = !!(q || events.length);
  const clearFilters = () => { setSearch(""); setEvents([]); };

  async function run(f: () => Promise<unknown>) {
    setError(null);
    try {
      await f();
      subs.reload();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    }
  }
  const toggle = (x: Subscription, ev: NotifyEvent, on: boolean) => {
    const next = on ? [...x.events, ev] : x.events.filter((e) => e !== ev);
    if (!next.length) return void run(() => api.delete(`/notification-subscriptions/${x.id}`));
    return void run(() => api.patch(`/notification-subscriptions/${x.id}`, { events: next }));
  };
  const add = (id: string) => void run(() => api.post("/notification-subscriptions",
    { notifier_id: id, scope_type: scope.type, scope_id: scope.id, events: ["failed"] }));

  return (
    <div className="glodrik-notify">
      {(error || subs.error) && <Alert variant="danger" isInline isPlain title={error ?? subs.error} />}
      {tiles && (
        <section className="glodrik-panel glodrik-tiles" aria-label="Notifiers per event">
          {EVENTS.map((e) => {
            const n = all.filter((x) => x.events.includes(e)).length;
            return (
              <Tooltip key={e} content={EVENT_HELP[e]}>
                <button type="button" className="glodrik-tile" aria-pressed={events.length === 1 && events[0] === e}
                  aria-label={`${EVENT_LABELS[e]}: ${n} notifier${n === 1 ? "" : "s"}`}
                  onClick={() => setEvents(events.length === 1 && events[0] === e ? [] : [e])}>
                  {EVENT_ICONS[e]}
                  <span className="glodrik-tile-count">{n}</span>
                  <span>{EVENT_LABELS[e]}</span>
                </button>
              </Tooltip>
            );
          })}
        </section>
      )}
      <div>
        <div className="glodrik-panel">
          <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
            <ToolbarContent>
              <ToolbarItem>
                <SearchInput aria-label="Find a notifier" placeholder="Find a notifier…" value={search}
                  onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect category="Event" options={EVENT_OPTIONS} chosen={events} onChange={setEvents} />
              </ToolbarGroup>
              {canEdit && (
                <ToolbarItem align={{ default: "alignEnd" }}>
                  <Select isOpen={addOpen} onOpenChange={setAddOpen} popperProps={{ position: "end" }}
                    onSelect={(_e, v) => { setAddOpen(false); if (v) add(String(v)); }}
                    toggle={(ref) => (
                      <MenuToggle ref={ref} variant="secondary" icon={<PlusIcon />} isExpanded={addOpen}
                        isDisabled={!choices.length} onClick={() => setAddOpen((o) => !o)}>Add notifier</MenuToggle>
                    )}>
                    <SelectList aria-label="Notifier to add">
                      {choices.map((n) => <SelectOption key={n.id} value={n.id} description={KIND_LABELS[n.kind]}>{n.name}</SelectOption>)}
                    </SelectList>
                  </Select>
                </ToolbarItem>
              )}
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Notifications" variant="compact">
            <Thead>
              <Tr>
                <Th>Notifier</Th>
                <Th modifier="nowrap">Type</Th>
                {EVENTS.map((e) => <Th key={e} modifier="nowrap" textCenter info={{ tooltip: EVENT_HELP[e] }}>{EVENT_LABELS[e]}</Th>)}
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((x) => {
                const n = byId.get(x.notifier_id);
                const Icon = n ? KIND_ICONS[n.kind] : BellIcon;
                return (
                  <Tr key={x.id}>
                    <Td dataLabel="Notifier">
                      <span className="glodrik-notify-name">
                        <Icon className={`glodrik-file-icon ${toneClass("automation")}`} aria-hidden />
                        <span>
                          {x.notifier_name ? <Link to={`/notifications?notifier=${x.notifier_id}`} className="glodrik-strong">{x.notifier_name}</Link>
                            : <span className="glodrik-muted">not visible to you</span>}
                        </span>
                      </span>
                    </Td>
                    <Td dataLabel="Type" modifier="nowrap">{n ? KIND_LABELS[n.kind] : <span className="glodrik-muted">–</span>}</Td>
                    {EVENTS.map((e) => (
                      <Td key={e} dataLabel={EVENT_LABELS[e]} textCenter>
                        <Checkbox id={`sub-${x.id}-${e}`} aria-label={`${EVENT_LABELS[e]} to ${x.notifier_name ?? "notifier"}`}
                          isChecked={x.events.includes(e)} isDisabled={!x.editable} onChange={(_ev, on) => toggle(x, e, on)} />
                      </Td>
                    ))}
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions name={x.notifier_name ?? "notifier"} more={[x.editable && {
                        label: "Remove", danger: true, onClick: () => void run(() => api.delete(`/notification-subscriptions/${x.id}`)),
                      }]} />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
          {subs.data && !shown.length && (
            <EmptyState titleText={all.length ? "No notifier matches" : "No notifiers attached"} headingLevel="h2" variant="sm">
              {filtered && (
                <EmptyStateBody><Button variant="link" isInline onClick={clearFilters}>Clear the filters</Button></EmptyStateBody>
              )}
            </EmptyState>
          )}
        </div>
        <TableFooter {...paging.footer} />
      </div>
      {note && <p className="glodrik-muted glodrik-small">{SCOPE_NOTES[scope.type]} Added notifiers start with "Failed".</p>}
      {history && <History title="Recent changes" {...history} path={`${history.path}?topic=notifications`} refresh={subs.data} />}
    </div>
  );
}

/** A details page's Notifications tab: the events' counts, then its notifiers. */
export function NotificationsTab({ scope, organizationId, ownerTeam, canEdit, history }: {
  scope: { type: SubscriptionScope; id: string }; organizationId: string; ownerTeam: string | null; canEdit: boolean;
  history?: TabHistory;
}) {
  return <NotificationsTable scope={scope} organizationId={organizationId} ownerTeam={ownerTeam} canEdit={canEdit}
    note={false} tiles history={history} />;
}

export function NotificationsModal({ scope, name, organizationId, ownerTeam, canEdit, onClose }: {
  scope: { type: SubscriptionScope; id: string }; name: string; organizationId: string; ownerTeam: string | null;
  canEdit: boolean; onClose: () => void;
}) {
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="notify-title">
      <ModalHeader title={`Notifications for ${name}`} labelId="notify-title" />
      <ModalBody><NotificationsTable scope={scope} organizationId={organizationId} ownerTeam={ownerTeam} canEdit={canEdit} /></ModalBody>
      <ModalFooter><Button variant="secondary" onClick={onClose}>Close</Button></ModalFooter>
    </Modal>
  );
}
