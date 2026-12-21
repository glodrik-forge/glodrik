// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Organization page's Defaults tab (docs: design/credentials-and-jump-hosts.md, design/vault.md,
// design/execution-environments.md): the organization's default machine credential, default vault credentials and
// default execution environment and each team's, as one list like the other tabs (search, the Default filter, how defaults apply beside it). Hosts that get no credential from their host, groups
// or template get their template's team's default, else the organization's; jobs get the team's and then the
// organization's vault credentials for vault IDs their own don't have; templates without an execution environment run
// in the team's, else the organization's, else the built-in one. Organization and team admins change them with
// the row's Edit.

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateFooter,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Popover,
  SearchInput,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import OutlinedQuestionCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import {
  api,
  type Credential,
  can,
  type ExecutionEnvironment,
  type Organization,
  type Team,
} from "../api";
import { useSort } from "../components/useSort";
import { credentialDefault, vaultDefaults } from "../credentials";
import { environmentDefault } from "../environments";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { type DefaultRow, defaultRows } from "../organization";
import type { Owners } from "../owners";
import { DialogObject } from "./ConfirmModal";
import { CredentialLink } from "./CredentialIcon";
import { DefaultEnvironment, EnvironmentSelect } from "./EnvironmentSelect";
import { FilterSelect } from "./FilterSelect";
import { SmallTag } from "./FormCard";
import { MachineCredentialSelect } from "./MachineCredentialSelect";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";
import { VaultCredentialList, VaultCredentialsPick } from "./VaultCredentialsPick";

const SOURCE_OPTIONS = [
  { value: "own", label: "Its own" },
  { value: "organization", label: "The organization's" },
  { value: "none", label: "None" },
];
const adminTone = toneClass(KIND_TONES.organization);

export function Defaults({
  org,
  teams,
  owners,
  onChange,
}: {
  org: Organization;
  teams: Team[];
  owners: Owners;
  onChange: () => void;
}) {
  const creds = useLoad(
    (s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s),
    [org.id],
  );
  const ees = useLoad(
    (s) => api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org.id}`, s),
    [org.id],
  );
  const [search, setSearch] = useState("");
  const [sources, setSources] = useState<string[]>([]);
  const [editing, setEditing] = useState<DefaultRow | null>(null);
  const all = useMemo(() => defaultRows(org, teams), [org, teams]);
  const q = search.trim().toLowerCase();
  const rows = all.filter(
    (r) =>
      (!q || r.name.toLowerCase().includes(q)) && (!sources.length || sources.includes(r.source)),
  );
  const { sorted, th } = useSort(rows, {
    where: (r) => (r.kind === "organization" ? "" : r.name),
    credential: (r) => (r.effective ? creds.data?.find((c) => c.id === r.effective)?.name : null),
  });
  const paging = usePaging(sorted, JSON.stringify([q, sources]));
  const filtered = !!(q || sources.length);
  const clearFilters = () => {
    setSearch("");
    setSources([]);
  };
  const mayEdit = (r: DefaultRow) =>
    can(r.kind === "organization" ? org : teams.find((t) => t.id === r.id), "admin");
  const credential = (id: string | null) => {
    if (!id) return null;
    const c = creds.data?.find((x) => x.id === id);
    return c ? <CredentialLink c={c} /> : <span className="glodrik-muted">One you can't see</span>;
  };
  // A row's vault credentials: its own, and for a team the organization's for vault IDs it doesn't have.
  const vaults = (r: DefaultRow) => (
    <VaultCredentialList
      own={
        (r.kind === "team" ? teams.find((x) => x.id === r.id) : org)
          ?.default_vault_credential_ids ?? []
      }
      defaults={r.kind === "team" ? vaultDefaults(null, org) : undefined}
      fromTag={(from) => owners.inheritedTag(from, null, org.id)}
      creds={creds.data}
    />
  );
  return (
    <>
      {(creds.error || ees.error) && (
        <Alert
          variant="danger"
          isInline
          title={creds.error ?? ees.error}
          className="pf-v6-u-mb-md"
        />
      )}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a team"
                placeholder="Find a team…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Machine credential"
                options={SOURCE_OPTIONS}
                chosen={sources}
                onChange={setSources}
              />
            </ToolbarGroup>
            <ToolbarItem>
              <DefaultsHelp />
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Defaults" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("where")}>Where</Th>
              <Th sort={th("credential")} modifier="nowrap">
                Machine credential
              </Th>
              <Th modifier="nowrap">Vault credentials</Th>
              <Th>Execution environment</Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((r) => {
              const Icon = KIND_ICONS[r.kind];
              return (
                <Tr key={r.id}>
                  <Td dataLabel="Where">
                    <div className="glodrik-row-identity">
                      <span className="glodrik-row-icon">
                        <Icon className={adminTone} aria-hidden />
                      </span>
                      <div>
                        <Link
                          to={r.kind === "team" ? `/teams/${r.id}` : "/organization"}
                          className="glodrik-name-link"
                        >
                          {r.name}
                        </Link>
                        <div className="glodrik-muted">
                          {r.kind === "team" ? "Team" : "Organization"}
                        </div>
                      </div>
                    </div>
                  </Td>
                  <Td dataLabel="Machine credential">
                    {credential(r.effective) ?? <span className="glodrik-muted">None</span>}
                    {r.source === "organization" && (
                      <>
                        {" "}
                        <SmallTag>{owners.inheritedTag("organization", null, org.id)}</SmallTag>
                      </>
                    )}
                  </Td>
                  <Td dataLabel="Vault credentials">{vaults(r)}</Td>
                  <Td dataLabel="Execution environment">
                    <DefaultEnvironment
                      owners={owners}
                      team={r.kind === "team" ? (teams.find((x) => x.id === r.id) ?? null) : null}
                      org={org}
                      ees={ees.data}
                    />
                  </Td>
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <RowActions name={r.name} edit={mayEdit(r) && (() => setEditing(r))} />
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
        {!rows.length && filtered && (
          <EmptyState titleText="Nothing matches" headingLevel="h2" variant="sm">
            <EmptyStateFooter>
              <Button variant="link" onClick={clearFilters}>
                Clear the filters
              </Button>
            </EmptyStateFooter>
          </EmptyState>
        )}
      </div>
      {rows.length > 0 && <TableFooter {...paging.footer} />}
      {editing && (
        <EditDefaultModal
          row={editing}
          org={org}
          vaults={
            (editing.kind === "team" ? teams.find((x) => x.id === editing.id) : org)
              ?.default_vault_credential_ids ?? []
          }
          environment={
            (editing.kind === "team" ? teams.find((x) => x.id === editing.id) : org)
              ?.default_execution_environment_id ?? null
          }
          inherited={environmentDefault(
            null,
            editing.kind === "team" ? org : { ...org, default_execution_environment_id: null },
            ees.data,
          )}
          creds={creds.data}
          ees={ees.data}
          owners={owners}
          onClose={() => setEditing(null)}
          onDone={() => {
            setEditing(null);
            onChange();
          }}
        />
      )}
    </>
  );
}

/** How jobs get their credentials and execution environment: beside the filter, as Permissions' "About … roles". */
function DefaultsHelp() {
  return (
    <Popover
      headerContent="Defaults"
      maxWidth="28rem"
      bodyContent={
        <>
          <p>
            A job's hosts get their machine credential from the host, else from their groups, else
            from the template. Hosts without any get the template's team's default, else the
            organization's; without either they can't be reached.
          </p>
          <p>
            Jobs and inventory syncs get their own vault credentials, then their team's defaults,
            then the organization's: for each vault ID the first.
          </p>
          <p>
            Templates set to the default execution environment run in their team's, else in the
            organization's, else in Glodrik's management EE. Changes apply to the next jobs.
          </p>
        </>
      }
    >
      <Button variant="link" icon={<OutlinedQuestionCircleIcon />}>
        About defaults
      </Button>
    </Popover>
  );
}

/** Changing one default, on the dialog blueprint. */
function EditDefaultModal({
  row,
  org,
  vaults,
  environment,
  inherited,
  creds,
  ees,
  owners,
  onClose,
  onDone,
}: {
  row: DefaultRow;
  org: Organization;
  vaults: string[];
  environment: string | null;
  /** What applies without one: the organization's or the built-in one. */
  inherited: ReturnType<typeof environmentDefault>;
  creds?: Credential[];
  ees?: ExecutionEnvironment[];
  owners: Owners;
  onClose: () => void;
  onDone: () => void;
}) {
  const [value, setValue] = useState(row.credential ?? "");
  const [vaultIds, setVaultIds] = useState(vaults);
  const [ee, setEe] = useState(environment ?? "");
  const changed =
    value !== (row.credential ?? "") ||
    JSON.stringify(vaultIds) !== JSON.stringify(vaults) ||
    ee !== (environment ?? "");
  const inheritedName = ees?.find((x) => x.id === inherited?.id)?.name;
  const team = row.kind === "team";
  // A team's: the organization's default credential, when there's one.
  const orgDefault = team && credentialDefault(null, org);
  const orgCredential = orgDefault
    ? {
        label: creds?.find((c) => c.id === orgDefault.id)?.name ?? "One you can't see",
        badge: owners.inheritedTag("organization", null, org.id),
      }
    : "None";
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.patch(team ? `/teams/${row.id}` : `/organizations/${row.id}`, {
        default_credential_id: value || null,
        default_vault_credential_ids: vaultIds,
        default_execution_environment_id: ee || null,
      });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal
      variant="medium"
      isOpen
      onClose={busy ? undefined : onClose}
      aria-labelledby="default-title"
    >
      <ModalHeader title="Defaults" labelId="default-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="default-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline title={error} />}
          <DialogObject
            kind={team ? "team" : "organization"}
            label={team ? "Team" : "Organization"}
            name={row.name}
          />
          <FormGroup label="Machine credential" fieldId="default-credential">
            <MachineCredentialSelect
              id="default-credential"
              creds={creds}
              value={value}
              current={row.credential}
              owners={owners}
              owner={team ? row.id : null}
              none={orgCredential}
              onChange={setValue}
            />
          </FormGroup>
          <VaultCredentialsPick
            id="default-vault"
            creds={creds}
            value={vaultIds}
            onChange={setVaultIds}
            owners={owners}
            ownerTeam={team ? row.id : null}
            help={
              team
                ? "For the team's jobs and its inventories' syncs, one per vault ID; their own vault credentials come first, the organization's defaults after."
                : "For every job and inventory sync of the organization, one per vault ID, after their own and their team's."
            }
          />
          <FormGroup label="Execution environment" fieldId="default-ee">
            <EnvironmentSelect
              id="default-ee"
              ees={ees}
              value={ee}
              current={environment}
              onChange={setEe}
              owners={owners}
              owner={team ? row.id : null}
              none={
                inherited
                  ? {
                      label: inheritedName ?? "One you can't see",
                      badge: owners.inheritedTag(inherited.from, null, org.id),
                    }
                  : "None"
              }
            />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="default-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !changed}
        >
          Save defaults
        </Button>
      </ModalFooter>
    </Modal>
  );
}
