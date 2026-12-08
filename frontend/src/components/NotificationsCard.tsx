// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Which notifiers a place sends to, and for which events (docs: design/notifications.md): a tab of its own on the
 * template, project, inventory, namespace, remote source and organization pages, beside Schedules (NotificationsTab),
 * and a dialog for teams and folders (NotificationsModal). Attaching needs edit on the place and use on the notifier. */

import {
  Alert,
  Button,
  Checkbox,
  EmptyState,
  EmptyStateBody,
  Flex,
  MenuToggle,
  Modal,
  ModalBody,
  ModalHeader,
  SearchInput,
  Select,
  SelectList,
  SelectOption,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { Link } from "react-router";
import {
  api,
  can,
  type Notifier,
  type NotifyEvent,
  type Subscription,
  type SubscriptionScope,
  usableBy,
} from "../api";
import { KIND_TONES, notifierIcon, toneClass } from "../kindIcons";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { KindLink } from "./DetailCard";
import { FilterSelect } from "./FilterSelect";
import { History, type TabHistory } from "./History";
import { SCOPE_LABELS } from "./Permissions";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";
import "./notifications-card.css";
import { useSort } from "../components/useSort";

export const EVENT_LABELS: Record<NotifyEvent, string> = {
  started: "Started",
  succeeded: "Succeeded",
  failed: "Failed",
  not_started: "Didn't start",
};
const EVENT_HELP: Record<NotifyEvent, string> = {
  started: "A job started",
  succeeded: "A job succeeded",
  failed: "A job failed or couldn't run",
  not_started: "A scheduled run didn't start (skipped, missed, refused)",
};

/** What a place's events are, in words, for the card's note. */
const SCOPE_NOTES: Record<SubscriptionScope, string> = {
  organization:
    "Every job and sync of the organization; attach notifiers closer (a template, folder, project or inventory) for less.",
  team: "Every job and sync of the team.",
  folder: "Jobs of the templates in this folder and its subfolders.",
  template: "This template's jobs, and its schedules' runs that didn't start.",
  project: "The project's syncs.",
  inventory: "Its sources' syncs.",
  namespace: "Imports into it: uploaded and published collections and roles.",
  remote_source: "The source's syncs, and its schedules' runs that didn't start.",
};

const EVENTS = Object.keys(EVENT_LABELS) as NotifyEvent[];
const EVENT_OPTIONS = EVENTS.map((e) => ({ value: e, label: EVENT_LABELS[e] }));
/** An event's icon in the colour of the state it reports (theme.css): started runs, didn't start is grey. */
const EVENT_ICONS: Record<NotifyEvent, React.ReactNode> = {
  started: <InProgressIcon className="glodrik-event-started" />,
  succeeded: <CheckCircleIcon className="glodrik-event-succeeded" />,
  failed: <ExclamationCircleIcon className="glodrik-event-failed" />,
  not_started: <BanIcon className="glodrik-event-not-started" />,
};
/** A notifier type's name, wherever a notifier shows (its icon: notifierIcon, kindIcons.ts). */
export const NOTIFIER_LABELS: Record<Notifier["kind"], string> = {
  email: "E-mail",
  teams: "Microsoft Teams",
  slack: "Slack",
};
export function NotifierIcon({ kind }: { kind?: Notifier["kind"] }) {
  const Icon = notifierIcon(kind);
  return <Icon className={toneClass(KIND_TONES.notifier)} aria-hidden />;
}

/** A place's notifiers as a list: search, an Event filter and Add notifier, one column per event (a checkbox
 * each), Remove in the row's menu. tiles: the events' counts above it, choosing the Event filter (the tab). */
export function NotificationsTable({
  scope,
  organizationId,
  ownerTeam,
  canEdit,
  note = true,
  tiles = false,
  history,
}: {
  scope: { type: SubscriptionScope; id: string };
  organizationId: string;
  canEdit: boolean;
  note?: boolean;
  tiles?: boolean;
  /** The place's team (null: the organization's): only notifiers it may use are offered (usableBy). */
  ownerTeam: string | null;
  /** Below the list on a tab: its notifiers' Recent changes. */
  history?: TabHistory;
}) {
  const subs = useLoad(
    (s) =>
      api.get<Subscription[]>(
        `/notification-subscriptions?scope_type=${scope.type}&scope_id=${scope.id}&inherited=true`,
        s,
      ),
    [scope.type, scope.id],
  );
  const notifiers = useLoad(
    (s) => api.get<Notifier[]>(`/notifiers?organization=${organizationId}`, s),
    [organizationId],
  );
  const [addOpen, setAddOpen] = useState(false);
  const [search, setSearch] = useState("");
  const [events, setEvents] = useState<string[]>([]);
  const [sources, setSources] = useState<string[]>([]);
  const [error, setError] = useState<string | null>(null);
  const [removing, setRemoving] = useState<Subscription | null>(null);
  const all = subs.data ?? [];
  const byId = new Map((notifiers.data ?? []).map((n) => [n.id, n]));
  const attached = new Set(all.filter((x) => !x.inherited).map((x) => x.notifier_id));
  // The organization has nothing above it; elsewhere notifiers set above show too, read-only, with where they're set.
  const inherits = scope.type !== "organization";
  const choices = (notifiers.data ?? []).filter(
    (n) => can(n, "use") && usableBy(n, ownerTeam) && !attached.has(n.id),
  );
  const q = search.trim().toLowerCase();
  const shown = all.filter(
    (x) =>
      (!q || (x.notifier_name ?? "").toLowerCase().includes(q)) &&
      (!events.length || events.some((e) => x.events.includes(e as NotifyEvent))) &&
      (!sources.length || sources.includes(x.inherited ? "inherited" : "direct")),
  );
  const { sorted, th } = useSort(
    shown,
    {
      name: (x) => x.notifier_name,
      type: (x) => {
        const n = byId.get(x.notifier_id);
        return n ? NOTIFIER_LABELS[n.kind] : null;
      },
      source: (x) => (x.inherited ? 1 : 0),
      ...Object.fromEntries(
        EVENTS.map((e) => [e, (x: Subscription) => (x.events.includes(e) ? 0 : 1)]),
      ),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, events, sources]));
  const filtered = !!(q || events.length || sources.length);
  const clearFilters = () => {
    setSearch("");
    setEvents([]);
    setSources([]);
  };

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
  const add = (id: string) =>
    void run(() =>
      api.post("/notification-subscriptions", {
        notifier_id: id,
        scope_type: scope.type,
        scope_id: scope.id,
        events: ["failed"],
      }),
    );

  return (
    <div className="glodrik-notify">
      {(error || subs.error) && (
        <Alert variant="danger" isInline isPlain title={error ?? subs.error} />
      )}
      {tiles && (
        <section className="glodrik-panel glodrik-tiles" aria-label="Notifiers per event">
          {EVENTS.map((e) => {
            const n = new Set(all.filter((x) => x.events.includes(e)).map((x) => x.notifier_id))
              .size; // once per notifier, as sent
            return (
              <Tooltip key={e} content={EVENT_HELP[e]}>
                <button
                  type="button"
                  className="glodrik-tile"
                  aria-pressed={events.length === 1 && events[0] === e}
                  aria-label={`${EVENT_LABELS[e]}: ${n} notifier${n === 1 ? "" : "s"}`}
                  onClick={() => setEvents(events.length === 1 && events[0] === e ? [] : [e])}
                >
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
                <SearchInput
                  aria-label="Find a notifier"
                  placeholder="Find a notifier…"
                  value={search}
                  onChange={(_e, v) => setSearch(v)}
                  onClear={() => setSearch("")}
                />
              </ToolbarItem>
              <ToolbarGroup variant="filter-group">
                <FilterSelect
                  category="Event"
                  options={EVENT_OPTIONS}
                  chosen={events}
                  onChange={setEvents}
                />
                {inherits && (
                  <FilterSelect
                    category="Source"
                    options={SOURCE_OPTIONS}
                    chosen={sources}
                    onChange={setSources}
                  />
                )}
              </ToolbarGroup>
              {canEdit && (
                <ToolbarItem align={{ default: "alignEnd" }}>
                  <Select
                    isOpen={addOpen}
                    onOpenChange={setAddOpen}
                    popperProps={{ position: "end" }}
                    onSelect={(_e, v) => {
                      setAddOpen(false);
                      if (v) add(String(v));
                    }}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="secondary"
                        icon={<PlusIcon />}
                        isExpanded={addOpen}
                        isDisabled={!choices.length}
                        onClick={() => setAddOpen((o) => !o)}
                      >
                        Add notifier
                      </MenuToggle>
                    )}
                  >
                    <SelectList aria-label="Notifier to add">
                      {choices.map((n) => (
                        <SelectOption key={n.id} value={n.id} description={NOTIFIER_LABELS[n.kind]}>
                          {n.name}
                        </SelectOption>
                      ))}
                    </SelectList>
                  </Select>
                </ToolbarItem>
              )}
            </ToolbarContent>
          </Toolbar>
          <Table aria-label="Notifications" variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("name")}>Notifier</Th>
                <Th sort={th("type")} modifier="nowrap">
                  Type
                </Th>
                {inherits && (
                  <Th sort={th("source")} modifier="nowrap">
                    Source
                  </Th>
                )}
                {EVENTS.map((e) => (
                  <Th
                    key={e}
                    sort={th(e)}
                    modifier="nowrap"
                    textCenter
                    info={{ tooltip: EVENT_HELP[e] }}
                  >
                    {EVENT_LABELS[e]}
                  </Th>
                ))}
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map((x) => {
                const n = byId.get(x.notifier_id);
                return (
                  <Tr key={x.id}>
                    <Td dataLabel="Notifier">
                      {x.notifier_name ? (
                        <KindLink
                          kind="notifier"
                          icon={notifierIcon(n?.kind)}
                          to={`/notifications/${x.notifier_id}`}
                        >
                          {x.notifier_name}
                        </KindLink>
                      ) : (
                        <span className="glodrik-muted">not visible to you</span>
                      )}
                    </Td>
                    <Td dataLabel="Type" modifier="nowrap">
                      {n ? NOTIFIER_LABELS[n.kind] : <span className="glodrik-muted">–</span>}
                    </Td>
                    {inherits && (
                      <Td dataLabel="Source" modifier="nowrap">
                        <Source x={x} />
                      </Td>
                    )}
                    {EVENTS.map((e) => (
                      <Td key={e} dataLabel={EVENT_LABELS[e]} textCenter>
                        <Checkbox
                          id={`sub-${x.id}-${e}`}
                          aria-label={`${EVENT_LABELS[e]} to ${x.notifier_name ?? "notifier"}`}
                          isChecked={x.events.includes(e)}
                          isDisabled={!x.editable || x.inherited}
                          onChange={(_ev, on) => toggle(x, e, on)}
                        />
                      </Td>
                    ))}
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={x.notifier_name ?? "notifier"}
                        more={[
                          x.editable &&
                            !x.inherited && {
                              label: "Remove",
                              danger: true,
                              onClick: () => setRemoving(x),
                            },
                        ]}
                      />
                    </Td>
                  </Tr>
                );
              })}
            </Tbody>
          </Table>
          {subs.data && !shown.length && (
            <EmptyState
              titleText={all.length ? "No notifier matches" : "No notifiers attached"}
              headingLevel="h2"
              variant="sm"
            >
              {filtered && (
                <EmptyStateBody>
                  <Button variant="link" isInline onClick={clearFilters}>
                    Clear the filters
                  </Button>
                </EmptyStateBody>
              )}
            </EmptyState>
          )}
        </div>
        <TableFooter {...paging.footer} />
        {removing && (
          <RemoveSubscription
            x={removing}
            notifier={byId.get(removing.notifier_id)}
            onClose={() => setRemoving(null)}
            onDone={() => {
              setRemoving(null);
              subs.reload();
            }}
          />
        )}
      </div>
      {note && (
        <p className="glodrik-muted glodrik-small">
          {SCOPE_NOTES[scope.type]} Added notifiers start with "Failed".
        </p>
      )}
      {history && (
        <History
          title="Recent changes"
          {...history}
          path={`${history.path}?topic=notifications`}
          refresh={subs.data}
        />
      )}
    </div>
  );
}

/** A details page's Notifications tab: the events' counts, then its notifiers. */
export function NotificationsTab({
  scope,
  organizationId,
  ownerTeam,
  canEdit,
  history,
}: {
  scope: { type: SubscriptionScope; id: string };
  organizationId: string;
  ownerTeam: string | null;
  canEdit: boolean;
  history?: TabHistory;
}) {
  return (
    <NotificationsTable
      scope={scope}
      organizationId={organizationId}
      ownerTeam={ownerTeam}
      canEdit={canEdit}
      note={false}
      tiles
      history={history}
    />
  );
}

export function NotificationsModal({
  scope,
  name,
  organizationId,
  ownerTeam,
  canEdit,
  onClose,
}: {
  scope: { type: SubscriptionScope; id: string };
  name: string;
  organizationId: string;
  ownerTeam: string | null;
  canEdit: boolean;
  onClose: () => void;
}) {
  return (
    <Modal isOpen onClose={onClose} variant="large" aria-labelledby="notify-title">
      <ModalHeader title={`Notifications for ${name}`} labelId="notify-title" />
      <ModalBody className="glodrik-dialog-body">
        <NotificationsTable
          scope={scope}
          organizationId={organizationId}
          ownerTeam={ownerTeam}
          canEdit={canEdit}
        />
      </ModalBody>
    </Modal>
  );
}

/** Removing a notifier from an object (the blueprint of "Delete project"): the notifier, and what stops. */
function RemoveSubscription({
  x,
  notifier,
  onClose,
  onDone,
}: {
  x: Subscription;
  notifier?: Notifier;
  onClose: () => void;
  onDone: () => void;
}) {
  const events = x.events.map((e) => EVENT_LABELS[e]);
  return (
    <ConfirmModal
      title="Remove notification?"
      confirm="Remove notification"
      icon={<TrashIcon />}
      action={() => api.delete(`/notification-subscriptions/${x.id}`)}
      onClose={onClose}
      onDone={onDone}
    >
      <DialogObject
        label="Notifier"
        icon={<NotifierIcon kind={notifier?.kind} />}
        name={x.notifier_name ?? "A notifier not visible to you"}
        chip={notifier && NOTIFIER_LABELS[notifier.kind]}
      />
      <p>
        {events.length
          ? `No more messages go to it from here for: ${events.join(", ")}.`
          : "No more messages go to it from here."}{" "}
        The notifier itself stays.
      </p>
    </ConfirmModal>
  );
}

/** A subscription's place in words: the grants' scopes, and the remote source, which has no grants. */
const PLACE_LABELS: Record<SubscriptionScope, string> = {
  ...SCOPE_LABELS,
  remote_source: "Remote source",
};

const SOURCE_OPTIONS = [
  { value: "direct", label: "Direct" },
  { value: "inherited", label: "Inherited" },
];

/** Where a row's notifier is attached: here, or above (as the Permissions tab's access source). */
function Source({ x }: { x: Subscription }) {
  if (!x.inherited) return <>Direct</>;
  const label = PLACE_LABELS[x.scope_type];
  const text = (
    <>
      {label} · {x.scope_name}
    </>
  );
  return (
    <Flex
      gap={{ default: "gapSm" }}
      alignItems={{ default: "alignItemsCenter" }}
      flexWrap={{ default: "nowrap" }}
    >
      <Tooltip content={`Changed on the ${label.toLowerCase()}`}>
        <LockIcon className={toneClass("automation")} tabIndex={0} aria-label="Inherited" />
      </Tooltip>
      {x.scope_type === "organization" ? (
        <Link to="/organization?tab=notifications">{text}</Link>
      ) : (
        <span>{text}</span>
      )}
    </Flex>
  );
}
