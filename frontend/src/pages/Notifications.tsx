// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Notifications page (docs: design/notifications.md): the organization's notifiers by type and by what they sent
// in the last 30 days; each opens its page (Notifier.tsx), the form is a page of its own (NotifierForm.tsx).
// Notifiers are owned like credentials; they're attached on the places they report on (NotificationsTab).

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  PageSection,
  SearchInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import PaperPlaneIcon from "@patternfly/react-icons/dist/esm/icons/paper-plane-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, Navigate, useNavigate, useSearchParams } from "react-router";
import { api, type Credential, can, type Notification, type Notifier } from "../api";
import { ChartCard, HBars, Legend, ShareBar, useChartTokens } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { CreateFirst } from "../components/CreateFirst";
import { CredentialLink } from "../components/CredentialIcon";
import { FilterSelect } from "../components/FilterSelect";
import { NOTIFIER_LABELS, NotifierIcon } from "../components/NotificationsCard";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import { tonedIcon } from "../kindIcons";
import {
  audience,
  DELIVERIES,
  DELIVERY_LABELS,
  type Delivery,
  delivered,
  deliverySummary,
  KIND_OPTIONS,
} from "../notifications";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

const DELIVERY_OPTIONS = DELIVERIES.map((value) => ({ value, label: DELIVERY_LABELS[value] }));

export function NotificationsPage() {
  const [params] = useSearchParams();
  // Links from before notifiers had pages.
  const old = params.get("notifier");
  return old ? <Navigate to={`/notifications/${old}`} replace /> : <NotifierList />;
}

function NotifierList() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const notifiers = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<Notifier[]>(`/notifiers?organization=${org.id}`, s) : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const creds = useLoad(
    (s) =>
      org ? api.get<Credential[]>(`/credentials?organization=${org.id}`, s) : Promise.resolve([]),
    [org?.id],
  );
  const [search, setSearch] = useUrlSearch();
  const [types, setTypes] = useState<string[]>([]);
  const [deliveries, setDeliveries] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Notifier | null>(null);
  const [copying, setCopying] = useState<Notifier | null>(null);
  const [result, setResult] = useState<{ ok: boolean; text: string } | null>(null);
  const all = useMemo(() => notifiers.data ?? [], [notifiers.data]);
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((n) => owners.ownerLabel(n)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );
  const typeOptions = KIND_OPTIONS.filter((o) => all.some((n) => n.kind === o.value));
  const q = search.trim().toLowerCase();
  // Each chart counts what the other filters leave, without its own: its other parts stay choosable.
  const matches = (n: Notifier, skip?: "type" | "delivery") =>
    (!q ||
      [n.name, n.description, n.sender, n.webhook_host ?? "", ...n.recipients].some((v) =>
        v.toLowerCase().includes(q),
      )) &&
    (skip === "type" || !types.length || types.includes(n.kind)) &&
    (skip === "delivery" ||
      !deliveries.length ||
      deliveries.some((d) => delivered(n, d as Delivery))) &&
    (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(n)));
  const shown = all.filter((n) => matches(n));
  const { sorted, th } = useSort(
    shown,
    {
      name: (n) => n.name,
      type: (n) => NOTIFIER_LABELS[n.kind],
      through: (n) => credential(n.credential_id)?.name,
      to: (n) => audience(n),
      last: (n) => deliverySummary(n),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, types, deliveries, ownerFilter]));
  const rows = paging.shown;
  const filtered = !!(q || types.length || deliveries.length || ownerFilter.length);
  const clearFilters = () => {
    setSearch("");
    setTypes([]);
    setDeliveries([]);
    setOwnerFilter([]);
  };
  const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
    set(chosen.length === 1 && chosen[0] === k ? [] : [k]);
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const credential = (id: string | null) => creds.data?.find((c) => c.id === id);

  async function test(n: Notifier) {
    setResult(null);
    try {
      const out = await api.post<Notification>(`/notifiers/${n.id}/test`, {});
      setResult(
        out.status === "sent"
          ? {
              ok: true,
              text: `${n.name}: a test went ${out.recipients.length ? `to ${out.recipients.join(", ")}` : "out"}.`,
            }
          : { ok: false, text: `${n.name}: ${out.last_error ?? "not sent"}` },
      );
    } catch (e) {
      setResult({ ok: false, text: `${n.name}: ${e instanceof Error ? e.message : String(e)}` });
    }
    notifiers.reload();
  }

  useListKeys({
    table: "table.glodrik-notifiers",
    search: "input[aria-label='Find a notifier']",
    onNew: mayCreate ? () => navigate("/notifications/new") : undefined,
    actions: {
      t: (i) => {
        const n = rows[i];
        if (n && can(n, "edit")) void test(n);
      },
      e: (i) => {
        const n = rows[i];
        if (n && can(n, "edit")) navigate(`/notifications/${n.id}/edit`);
      },
    },
    help: [
      { keys: ["t"], label: "Send a test" },
      { keys: ["e"], label: "Edit the notifier" },
      ...(mayCreate ? [{ keys: ["n"], label: "New notifier" }] : []),
    ],
  });

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Notifications</Title>
            <p className="glodrik-muted">
              Who hears about jobs and syncs: attach a notifier on a template, folder, project,
              inventory or the organization.
            </p>
          </div>
          {mayCreate && (
            <Button icon={<PlusIcon />} onClick={() => navigate("/notifications/new")}>
              New notifier
            </Button>
          )}
        </Flex>
        {all.length > 0 && (
          <NotifierCharts
            byType={all.filter((n) => matches(n, "type"))}
            byDelivery={all.filter((n) => matches(n, "delivery"))}
            typeOptions={typeOptions}
            types={types}
            deliveries={deliveries}
            onType={pick(types, setTypes)}
            onDelivery={pick(deliveries, setDeliveries)}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {notifiers.error && (
          <Alert variant="danger" isInline title={notifiers.error} className="pf-v6-u-mb-md" />
        )}
        {result && (
          <Alert
            variant={result.ok ? "success" : "danger"}
            isInline
            title={result.text}
            className="pf-v6-u-mb-md"
            actionClose={
              <Button variant="plain" aria-label="Close" onClick={() => setResult(null)}>
                ×
              </Button>
            }
          />
        )}
        {notifiers.data && !all.length ? (
          <EmptyState titleText="No notifiers yet" headingLevel="h2" icon={tonedIcon("notifier")}>
            {mayCreate && <CreateFirst what="notifier" />}
          </EmptyState>
        ) : (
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
                    style={{ minWidth: "18rem" }}
                  />
                </ToolbarItem>
                <ToolbarGroup variant="filter-group">
                  <FilterSelect
                    category="Type"
                    options={typeOptions}
                    chosen={types}
                    onChange={setTypes}
                  />
                  <FilterSelect
                    category="Deliveries"
                    options={DELIVERY_OPTIONS}
                    chosen={deliveries}
                    onChange={setDeliveries}
                  />
                  {ownerOptions.length > 1 && (
                    <FilterSelect
                      category="Owner"
                      options={ownerOptions}
                      chosen={ownerFilter}
                      onChange={setOwnerFilter}
                    />
                  )}
                </ToolbarGroup>
              </ToolbarContent>
            </Toolbar>
            <Table aria-label="Notifiers" variant="compact" className="glodrik-notifiers">
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Notifier</Th>
                  <Th sort={th("type")}>Type</Th>
                  <Th sort={th("through")}>Sends through</Th>
                  <Th sort={th("to")}>To</Th>
                  <Th sort={th("last")} modifier="nowrap">
                    Last 30 days
                  </Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((n) => {
                  const c = credential(n.credential_id);
                  return (
                    <Tr key={n.id}>
                      <Td dataLabel="Notifier">
                        <div className="glodrik-row-identity">
                          <span className="glodrik-row-icon">
                            <NotifierIcon kind={n.kind} />
                          </span>
                          <div>
                            <Link to={`/notifications/${n.id}`} className="glodrik-name-link">
                              {n.name}
                            </Link>
                            <div className="glodrik-muted glodrik-ellipsis">
                              {owners.ownerLabel(n)}
                            </div>
                          </div>
                        </div>
                      </Td>
                      <Td dataLabel="Type">
                        <span className="glodrik-tag">{NOTIFIER_LABELS[n.kind]}</span>
                      </Td>
                      <Td dataLabel="Sends through">
                        {n.kind === "email" ? (
                          c ? (
                            <CredentialLink c={c} />
                          ) : (
                            <span className="glodrik-muted">A mail server you can't see</span>
                          )
                        ) : n.kind === "teams" && n.credential_id ? (
                          c ? (
                            <CredentialLink c={c} />
                          ) : (
                            <span className="glodrik-muted">An Entra app you can't see</span>
                          )
                        ) : (
                          <span className="glodrik-mono">{n.webhook_host ?? "–"}</span>
                        )}
                        {n.kind === "email" && <div className="glodrik-muted">from {n.sender}</div>}
                      </Td>
                      <Td dataLabel="To" className="glodrik-break">
                        {audience(n)}
                      </Td>
                      <Td
                        dataLabel="Last 30 days"
                        className={delivered(n, "failed") ? "glodrik-danger-text" : undefined}
                      >
                        {deliverySummary(n)}
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        <RowActions
                          name={n.name}
                          main={
                            can(n, "edit") && {
                              label: "Send a test",
                              icon: <PaperPlaneIcon />,
                              onClick: () => void test(n),
                            }
                          }
                          edit={can(n, "edit") && `/notifications/${n.id}/edit`}
                          more={[can(n, "edit") && { label: "Copy", onClick: () => setCopying(n) }]}
                          remove={can(n, "edit") && (() => setDeleting(n))}
                        />
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
            {notifiers.data && !shown.length && (
              <EmptyState titleText="No notifier matches" headingLevel="h2" variant="sm">
                <EmptyStateBody>
                  {filtered && (
                    <Button variant="link" isInline onClick={clearFilters}>
                      Clear the filters
                    </Button>
                  )}
                </EmptyStateBody>
              </EmptyState>
            )}
          </div>
        )}
        {all.length > 0 && <TableFooter {...paging.footer} />}
      </PageSection>
      {copying && <CopyModal kind="notifier" item={copying} onClose={() => setCopying(null)} />}
      {deleting && (
        <DeleteNotifierModal
          notifier={deleting}
          onClose={() => setDeleting(null)}
          onDone={notifiers.reload}
        />
      )}
    </>
  );
}

/** Above the list: the notifiers by type, and what they sent in the last 30 days (sent, failed, waiting) as one bar,
 * each for what the other filters leave. A type's bar sets the Type filter; a delivery's legend item the
 * Deliveries filter: the notifiers that had such deliveries. */
function NotifierCharts({
  byType,
  byDelivery,
  typeOptions,
  types,
  deliveries,
  onType,
  onDelivery,
}: {
  byType: Notifier[];
  byDelivery: Notifier[];
  typeOptions: { value: string; label: string }[];
  types: string[];
  deliveries: string[];
  onType: (k: string) => void;
  onDelivery: (k: string) => void;
}) {
  const t = useChartTokens();
  const colors: Record<Delivery, string> = {
    sent: t.success,
    failed: t.danger,
    pending: t.neutral,
  };
  const parts = DELIVERIES.map((d) => ({
    key: d,
    label: DELIVERY_LABELS[d],
    color: colors[d],
    value: byDelivery.reduce((sum, n) => sum + (n.deliveries?.[d] ?? 0), 0),
  }));
  const total = parts.reduce((sum, p) => sum + p.value, 0);
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      <ChartCard
        title="Notifiers by type"
        subtitle={`${byType.length} notifier${byType.length === 1 ? "" : "s"}`}
      >
        <HBars
          label="Notifiers per type; select one to filter the list"
          categories={typeOptions.map((o) => o.label)}
          series={[
            {
              key: "notifiers",
              label: "Notifiers",
              color: t.teal,
              data: typeOptions.map((o) => byType.filter((n) => n.kind === o.value).length),
            },
          ]}
          height={Math.max(80, typeOptions.length * 26)}
          onBarClick={(i) => {
            const o = typeOptions[i];
            if (o) onType(o.value);
          }}
          chosen={typeOptions.flatMap((o, i) => (types.includes(o.value) ? [i] : []))}
        />
      </ChartCard>
      <ChartCard
        title="Deliveries"
        subtitle={`${total} notification${total === 1 ? "" : "s"} in the last 30 days`}
      >
        <div className="glodrik-share">
          <ShareBar
            parts={parts}
            label="Notifications of the last 30 days by result"
            onPartClick={onDelivery}
          />
          <Legend
            direction="row"
            label="Deliveries: show the notifiers that had them"
            selected={deliveries}
            items={parts}
            onSelect={onDelivery}
          />
        </div>
      </ChartCard>
    </div>
  );
}

/** Delete a notifier, on the dialog blueprint: it as the bordered list, and how many places it's attached to (it's
 * removed from them). */
export function DeleteNotifierModal({
  notifier: n,
  attached,
  onClose,
  onDone,
}: {
  notifier: Notifier;
  attached?: number;
  onClose: () => void;
  onDone: () => void;
}) {
  const places = attached ?? n.use_count ?? 0;
  return (
    <ConfirmModal
      title="Delete notifier?"
      confirm="Delete notifier"
      icon={<TrashIcon />}
      action={() => api.delete(`/notifiers/${n.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject
        label="Notifier"
        icon={<NotifierIcon kind={n.kind} />}
        name={n.name}
        chip={NOTIFIER_LABELS[n.kind]}
      />
      <p>
        {places
          ? `It's removed from the ${places === 1 ? "place" : `${places} places`} it's attached to; nothing more is sent through it.`
          : "Nothing more is sent through it."}
      </p>
    </ConfirmModal>
  );
}
