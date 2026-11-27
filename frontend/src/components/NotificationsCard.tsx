/** Which notifiers a place sends to, and for which events (docs: design/notifications.md): a tab of its own on the
 * template, project, inventory and organization pages, beside Schedules (NotificationsTab), and a dialog for teams
 * and folders (NotificationsModal). Attaching
 * needs edit on the place and use on the notifier. */
import { useState } from "react";
import { Link } from "react-router";
import {
  Alert, Button, Checkbox, Flex, FormSelect, FormSelectOption, Modal, ModalBody, ModalFooter, ModalHeader, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, can, type Notifier, type NotifyEvent, type Subscription, type SubscriptionScope } from "../api";
import { useLoad } from "./useLoad";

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

export function NotificationsTable({ scope, organizationId, canEdit, note = true }: {
  scope: { type: SubscriptionScope; id: string }; organizationId: string; canEdit: boolean; note?: boolean;
}) {
  const subs = useLoad((s) => api.get<Subscription[]>(`/notification-subscriptions?scope_type=${scope.type}&scope_id=${scope.id}`, s),
    [scope.type, scope.id]);
  const notifiers = useLoad((s) => (canEdit ? api.get<Notifier[]>(`/notifiers?organization=${organizationId}`, s) : Promise.resolve([])),
    [organizationId, canEdit]);
  const [adding, setAdding] = useState("");
  const [error, setError] = useState<string | null>(null);
  const attached = new Set((subs.data ?? []).map((x) => x.notifier_id));
  const choices = (notifiers.data ?? []).filter((n) => can(n, "use") && !attached.has(n.id));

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
    const events = on ? [...x.events, ev] : x.events.filter((e) => e !== ev);
    if (!events.length) return void run(() => api.delete(`/notification-subscriptions/${x.id}`));
    return void run(() => api.patch(`/notification-subscriptions/${x.id}`, { events }));
  };

  return (
    <>
      {(error || subs.error) && <Alert variant="danger" isInline isPlain title={error ?? subs.error} className="pf-v6-u-mb-sm" />}
      {subs.data && subs.data.length > 0 && (
        <Table aria-label="Notifications" variant="compact">
          <Thead>
            <Tr><Th>Notifier</Th><Th>Sends when</Th><Th screenReaderText="Actions" /></Tr>
          </Thead>
          <Tbody>
            {subs.data.map((x) => (
              <Tr key={x.id}>
                <Td dataLabel="Notifier">
                  {x.notifier_name ? <Link to={`/notifications?notifier=${x.notifier_id}`}>{x.notifier_name}</Link>
                    : <span className="glodrik-muted">not visible to you</span>}
                </Td>
                <Td dataLabel="Sends when">
                  <Flex gap={{ default: "gapMd" }} rowGap={{ default: "rowGapXs" }}>
                    {(Object.keys(EVENT_LABELS) as NotifyEvent[]).map((e) => (
                      <Tooltip key={e} content={EVENT_HELP[e]}>
                        <Checkbox id={`sub-${x.id}-${e}`} label={EVENT_LABELS[e]}
                          aria-label={`${EVENT_LABELS[e]} to ${x.notifier_name ?? "notifier"}`}
                          isChecked={x.events.includes(e)} isDisabled={!x.editable} onChange={(_ev, on) => toggle(x, e, on)} />
                      </Tooltip>
                    ))}
                  </Flex>
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  {x.editable && (
                    <Button variant="link" isInline isDanger onClick={() => void run(() => api.delete(`/notification-subscriptions/${x.id}`))}>
                      Remove
                    </Button>
                  )}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
      {subs.data && !subs.data.length && <p className="glodrik-muted">No notifications.</p>}
      {canEdit && (
        <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }} className="glodrik-field-actions">
          <FormSelect id={`notify-${scope.type}-${scope.id}`} aria-label="Notifier to add" value={adding} onChange={(_e, v) => setAdding(v)}>
            <FormSelectOption value="" label={choices.length ? "Add a notifier…" : notifiers.data?.length ? "Every notifier is here" : "No notifiers yet"} isPlaceholder />
            {choices.map((n) => <FormSelectOption key={n.id} value={n.id} label={n.name} />)}
          </FormSelect>
          <Button variant="secondary" isDisabled={!adding} onClick={() => void run(async () => {
            await api.post("/notification-subscriptions", { notifier_id: adding, scope_type: scope.type, scope_id: scope.id, events: ["failed"] });
            setAdding("");
          })}>Add</Button>
        </Flex>
      )}
      {note && (
        <p className="glodrik-muted glodrik-small pf-v6-u-mt-sm">
          {SCOPE_NOTES[scope.type]} Added notifiers start with "Failed".
        </p>
      )}
    </>
  );
}

/** A details page's Notifications tab: what the place's events are, then its notifiers. */
export function NotificationsTab({ scope, organizationId, canEdit }: {
  scope: { type: SubscriptionScope; id: string }; organizationId: string; canEdit: boolean;
}) {
  return (
    <>
      <p className="glodrik-muted pf-v6-u-mb-md">{SCOPE_NOTES[scope.type]} Added notifiers start with "Failed".</p>
      <NotificationsTable scope={scope} organizationId={organizationId} canEdit={canEdit} note={false} />
    </>
  );
}

export function NotificationsModal({ scope, name, organizationId, canEdit, onClose }: {
  scope: { type: SubscriptionScope; id: string }; name: string; organizationId: string; canEdit: boolean; onClose: () => void;
}) {
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="notify-title">
      <ModalHeader title={`Notifications for ${name}`} labelId="notify-title" />
      <ModalBody><NotificationsTable scope={scope} organizationId={organizationId} canEdit={canEdit} /></ModalBody>
      <ModalFooter><Button variant="secondary" onClick={onClose}>Close</Button></ModalFooter>
    </Modal>
  );
}
