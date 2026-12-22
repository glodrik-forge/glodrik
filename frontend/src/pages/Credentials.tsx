// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The credentials list: what logs in where and the secrets stored, by type and owner; each opens its page
// (Credential.tsx), the form is a page of its own (CredentialForm.tsx). Docs: design/credentials-and-jump-hosts.md.

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  Label,
  LabelGroup,
  PageSection,
  SearchInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useNavigate } from "react-router";
import {
  api,
  CREDENTIAL_KINDS,
  type Credential,
  type CredentialUsage,
  can,
  countCertificates,
} from "../api";
import { ChartCard, HBars, Legend, ShareBar, useChartTokens } from "../charts";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { CreateFirst } from "../components/CreateFirst";
import { CredentialIcon } from "../components/CredentialIcon";
import { FilterSelect } from "../components/FilterSelect";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { useUrlSearch } from "../components/useUrlSearch";
import {
  credentialSummary,
  isSet,
  KIND_OPTIONS,
  SECRET_FIELDS,
  secretLabel,
  USE_KINDS,
} from "../credentials";
import { tonedIcon } from "../kindIcons";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";

type Usage = "used" | "unused";
const USAGE_LABELS: Record<Usage, string> = { used: "In use", unused: "Unused" };
const USAGE_OPTIONS = (["used", "unused"] as Usage[]).map((value) => ({
  value,
  label: USAGE_LABELS[value],
}));
const usageOf = (c: Credential): Usage => (c.use_count ? "used" : "unused");

export function CredentialsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const creds = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<Credential[]>(`/credentials?organization=${org.id}`, s) : Promise.resolve([]),
      [org?.id],
    ),
    owners,
  );
  const [search, setSearch] = useUrlSearch();
  const [types, setTypes] = useState<string[]>([]);
  const [ownerFilter, setOwnerFilter] = useState<string[]>([]);
  const [usages, setUsages] = useState<string[]>([]);
  const [deleting, setDeleting] = useState<Credential | null>(null);
  const [copying, setCopying] = useState<Credential | null>(null);
  const all = useMemo(() => creds.data ?? [], [creds.data]);
  const ownerOptions = useMemo(
    () =>
      [...new Set(all.map((c) => owners.ownerLabel(c)))]
        .sort()
        .map((o) => ({ value: o, label: o })),
    [all, owners],
  );
  const typeOptions = KIND_OPTIONS.filter((o) => all.some((c) => c.kind === o.value));
  const q = search.trim().toLowerCase();
  // Each chart counts what the other filters leave, without its own: its other parts stay choosable.
  const matches = (c: Credential, skip?: "type" | "usage") =>
    (!q ||
      [c.name, c.username, c.url, CREDENTIAL_KINDS[c.kind]].some((v) =>
        v?.toLowerCase().includes(q),
      )) &&
    (skip === "type" || !types.length || types.includes(c.kind)) &&
    (skip === "usage" || !usages.length || usages.includes(usageOf(c))) &&
    (!ownerFilter.length || ownerFilter.includes(owners.ownerLabel(c)));
  const shown = all.filter((c) => matches(c));
  const { sorted, th } = useSort(
    shown,
    {
      name: (c) => c.name,
      type: (c) => CREDENTIAL_KINDS[c.kind] ?? c.kind,
      details: (c) => credentialSummary(c, countCertificates(c.certificates ?? "")),
      stored: (c) =>
        (SECRET_FIELDS[c.kind]?.filter((f) => isSet(c, f)).length ?? 0) +
        (c.environment?.length ?? 0),
    },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, JSON.stringify([search, types, ownerFilter, usages]));
  const rows = paging.shown;
  const filtered = !!(q || types.length || ownerFilter.length || usages.length);
  const clearFilters = () => {
    setSearch("");
    setTypes([]);
    setOwnerFilter([]);
    setUsages([]);
  };
  const pick = (chosen: string[], set: (v: string[]) => void) => (k: string) =>
    set(chosen.length === 1 && chosen[0] === k ? [] : [k]);
  const mayCreate =
    owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));

  useListKeys({
    table: "table.glodrik-credentials",
    search: "input[aria-label='Find a credential']",
    onNew: mayCreate ? () => navigate("/credentials/new") : undefined,
    actions: {
      e: (i) => {
        const c = rows[i];
        if (c && can(c, "edit")) navigate(`/credentials/${c.id}/edit`);
      },
    },
    help: [
      { keys: ["e"], label: "Edit the credential" },
      ...(mayCreate ? [{ keys: ["n"], label: "New credential" }] : []),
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
            <Title headingLevel="h1">Credentials</Title>
            <p className="glodrik-muted">
              Logins, tokens and certificates for hosts, servers and services.
            </p>
          </div>
          {mayCreate && (
            <Button icon={<PlusIcon />} onClick={() => navigate("/credentials/new")}>
              New credential
            </Button>
          )}
        </Flex>
        {all.length > 0 && (
          <CredentialCharts
            byType={all.filter((c) => matches(c, "type"))}
            byUsage={all.filter((c) => matches(c, "usage"))}
            typeOptions={typeOptions}
            types={types}
            usages={usages}
            onType={pick(types, setTypes)}
            onUsage={pick(usages, setUsages)}
          />
        )}
      </PageSection>
      <PageSection isFilled>
        {creds.error && (
          <Alert variant="danger" isInline title={creds.error} className="pf-v6-u-mb-md" />
        )}
        {creds.data && !all.length ? (
          <EmptyState
            titleText="No credentials yet"
            headingLevel="h2"
            icon={tonedIcon("credential")}
          >
            {mayCreate && <CreateFirst what="credential" />}
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Toolbar clearAllFilters={clearFilters} collapseListedFiltersBreakpoint="xl">
              <ToolbarContent>
                <ToolbarItem>
                  <SearchInput
                    aria-label="Find a credential"
                    placeholder="Find a credential…"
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
                    category="Usage"
                    options={USAGE_OPTIONS}
                    chosen={usages}
                    onChange={setUsages}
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
            <Table aria-label="Credentials" variant="compact" className="glodrik-credentials">
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Credential</Th>
                  <Th sort={th("type")}>Type</Th>
                  <Th sort={th("details")}>Details</Th>
                  <Th sort={th("stored")} modifier="nowrap">
                    Stored
                  </Th>
                  <Th screenReaderText="Actions" />
                </Tr>
              </Thead>
              <Tbody>
                {rows.map((c) => (
                  <Tr key={c.id}>
                    <Td dataLabel="Credential">
                      <div className="glodrik-row-identity">
                        <span className="glodrik-row-icon">
                          <CredentialIcon kind={c.kind} />
                        </span>
                        <div>
                          <Link to={`/credentials/${c.id}`} className="glodrik-name-link">
                            {c.name}
                          </Link>
                          <div className="glodrik-muted glodrik-ellipsis">
                            {owners.ownerLabel(c)}
                          </div>
                        </div>
                      </div>
                    </Td>
                    <Td dataLabel="Type">
                      <span className="glodrik-tag">{CREDENTIAL_KINDS[c.kind] ?? c.kind}</span>
                    </Td>
                    <Td
                      dataLabel="Details"
                      className={c.url ? "glodrik-mono glodrik-break" : undefined}
                    >
                      {credentialSummary(c, countCertificates(c.certificates ?? ""))}
                    </Td>
                    <Td dataLabel="Stored">
                      <LabelGroup>
                        {SECRET_FIELDS[c.kind]
                          ?.filter((f) => isSet(c, f))
                          .map((f) => (
                            <Label key={f} isCompact>
                              {secretLabel(c.kind, f)}
                            </Label>
                          ))}
                        {c.environment?.map((e) => (
                          <Label key={e.name} isCompact className="glodrik-mono">
                            {e.name}
                          </Label>
                        ))}
                      </LabelGroup>
                    </Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions
                        name={c.name}
                        edit={can(c, "edit") && `/credentials/${c.id}/edit`}
                        more={[can(c, "edit") && { label: "Copy", onClick: () => setCopying(c) }]}
                        remove={can(c, "edit") && (() => setDeleting(c))}
                      />
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
            {creds.data && !shown.length && (
              <EmptyState titleText="No credential matches" headingLevel="h2" variant="sm">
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
      {copying && <CopyModal kind="credential" item={copying} onClose={() => setCopying(null)} />}
      {deleting && (
        <DeleteCredentialModal
          credential={deleting}
          onClose={() => setDeleting(null)}
          onDone={creds.reload}
        />
      )}
    </>
  );
}

/** Above the list: the credentials by type, and in use or not (unused ones can go), each as one bar for what the other
 * filters leave; their legends set the Type and Usage filters. */
function CredentialCharts({
  byType,
  byUsage,
  typeOptions,
  types,
  usages,
  onType,
  onUsage,
}: {
  byType: Credential[];
  byUsage: Credential[];
  typeOptions: { value: string; label: string }[];
  types: string[];
  usages: string[];
  onType: (k: string) => void;
  onUsage: (k: string) => void;
}) {
  const t = useChartTokens();
  const usageColors: Record<Usage, string> = { used: t.success, unused: t.neutral };
  const usageParts = (["used", "unused"] as Usage[]).map((u) => ({
    key: u,
    label: USAGE_LABELS[u],
    color: usageColors[u],
    value: byUsage.filter((c) => usageOf(c) === u).length,
  }));
  const plural = (n: number) => `${n} credential${n === 1 ? "" : "s"}`;
  return (
    <div className="glodrik-stats-row glodrik-stats-row-two glodrik-page-charts">
      <ChartCard title="Credentials by type" subtitle={plural(byType.length)}>
        <HBars
          label="Credentials per type; select one to filter the list"
          labelWidth={210}
          categories={typeOptions.map((o) => o.label)}
          series={[
            {
              key: "credentials",
              label: "Credentials",
              color: t.teal,
              data: typeOptions.map((o) => byType.filter((c) => c.kind === o.value).length),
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
      <ChartCard title="Usage" subtitle={plural(byUsage.length)}>
        <div className="glodrik-share">
          <ShareBar parts={usageParts} label="Credentials in use or not" onPartClick={onUsage} />
          <Legend
            direction="row"
            label="Credentials in use or not: filter the list"
            selected={usages}
            items={usageParts}
            onSelect={onUsage}
          />
        </div>
      </ChartCard>
    </div>
  );
}

/** Delete a credential, on the dialog blueprint: the credential as the bordered list, and what still uses it (which
 * keeps it from being deleted). usage: already loaded (the credential's page); else loaded here. */
export function DeleteCredentialModal({
  credential: c,
  usage,
  onClose,
  onDone,
}: {
  credential: Credential;
  usage?: CredentialUsage;
  onClose: () => void;
  onDone: () => void;
}) {
  const loaded = useLoad(
    (s) =>
      usage ? Promise.resolve(usage) : api.get<CredentialUsage>(`/credentials/${c.id}/usage`, s),
    [c.id, usage],
  );
  const uses = loaded.data?.uses ?? [];
  const hidden = loaded.data?.hidden ?? 0;
  const count = uses.length + hidden;
  return (
    <ConfirmModal
      title="Delete credential?"
      confirm="Delete credential"
      icon={<TrashIcon />}
      disabled={!loaded.data || count > 0}
      action={() => api.delete(`/credentials/${c.id}`)}
      onClose={onClose}
      onDone={() => {
        onClose();
        onDone();
      }}
    >
      <DialogObject label="Credential" icon={<CredentialIcon kind={c.kind} />} name={c.name} />
      {count > 0 ? (
        <>
          <p>
            It can't be deleted while{" "}
            {count === 1 ? "this place uses" : `these ${count} places use`} it:
          </p>
          <ul className="glodrik-panel glodrik-dialog-list" aria-label="Used by">
            {uses.map((u) => (
              <li key={`${u.kind}:${u.id}:${u.role}`}>
                <span className="glodrik-break">
                  {USE_KINDS[u.kind]} <span className="glodrik-strong">{u.name}</span>
                </span>
                <span className="glodrik-muted">{u.role}</span>
              </li>
            ))}
            {hidden > 0 && <li className="glodrik-muted">{hidden} more you can't see</li>}
          </ul>
        </>
      ) : (
        <p>Its secrets are deleted with it.</p>
      )}
    </ConfirmModal>
  );
}
