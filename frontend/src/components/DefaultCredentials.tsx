// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Organization page's Default credentials tab (docs: design/credentials-and-jump-hosts.md): the organization's
// default machine credential and each team's, as one list like the other tabs (search, the Default filter, how
// defaults apply beside it). Hosts that get no credential from their host, groups or template get their template's
// team's default, else the organization's. Organization and team admins change them with the row's Edit.
import { useMemo, useState } from "react";
import {
  Alert, Button, EmptyState, EmptyStateFooter, Form, FormGroup, Modal, ModalBody, ModalFooter, ModalHeader, Popover,
  SearchInput, Toolbar, ToolbarContent, ToolbarGroup, ToolbarItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import OutlinedQuestionCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-question-circle-icon";
import { api, can, type Credential, type Organization, type Team } from "../api";
import type { Owners } from "../owners";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { defaultRows, type DefaultRow } from "../organization";
import { CredentialLink } from "./CredentialIcon";
import { FilterSelect } from "./FilterSelect";
import { MachineCredentialSelect } from "./MachineCredentialSelect";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";
import { Link } from "react-router";
import { useSort } from "../components/useSort";

const SOURCE_OPTIONS = [
  { value: "own", label: "Its own" }, { value: "organization", label: "The organization's" }, { value: "none", label: "None" },
];
const adminTone = toneClass(KIND_TONES.organization);

export function DefaultCredentials({ org, teams, owners, onChange }: {
  org: Organization; teams: Team[]; owners: Owners; onChange: () => void;
}) {
  const creds = useLoad((s) => api.get<Credential[]>(`/credentials?organization=${org.id}`, s), [org.id]);
  const [search, setSearch] = useState("");
  const [sources, setSources] = useState<string[]>([]);
  const [editing, setEditing] = useState<DefaultRow | null>(null);
  const all = useMemo(() => defaultRows(org, teams), [org, teams]);
  const q = search.trim().toLowerCase();
  const rows = all.filter((r) => (!q || r.name.toLowerCase().includes(q)) && (!sources.length || sources.includes(r.source)));
  const { sorted, th } = useSort(rows, {
    where: (r) => (r.kind === "organization" ? "" : r.name), credential: (r) => (r.credential ? creds.data?.find((c) => c.id === r.credential)?.name : null),
    effective: (r) => (r.effective ? creds.data?.find((c) => c.id === r.effective)?.name : null),
  });
  const paging = usePaging(sorted, JSON.stringify([q, sources]));
  const filtered = !!(q || sources.length);
  const clearFilters = () => { setSearch(""); setSources([]); };
  const mayEdit = (r: DefaultRow) => can(r.kind === "organization" ? org : teams.find((t) => t.id === r.id), "admin");
  const credential = (id: string | null) => {
    if (!id) return null;
    const c = creds.data?.find((x) => x.id === id);
    return c ? <CredentialLink c={c} /> : <span className="glodrik-muted">One you can't see</span>;
  };

  return (
    <>
      {creds.error && <Alert variant="danger" isInline title={creds.error} className="pf-v6-u-mb-md" />}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput aria-label="Find a team" placeholder="Find a team…" value={search}
                onChange={(_e, v) => setSearch(v)} onClear={() => setSearch("")} style={{ minWidth: "18rem" }} />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect category="Default" options={SOURCE_OPTIONS} chosen={sources} onChange={setSources} />
            </ToolbarGroup>
            <ToolbarItem><DefaultsHelp /></ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Default credentials" variant="compact">
          <Thead><Tr><Th sort={th("where")}>Where</Th><Th sort={th("credential")}>Default credential</Th><Th sort={th("effective")}>Its hosts without one get</Th><Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {paging.shown.map((r) => {
              const Icon = KIND_ICONS[r.kind];
              const effective = credential(r.effective);
              return (
                <Tr key={r.id}>
                  <Td dataLabel="Where">
                    <div className="glodrik-row-identity">
                      <span className="glodrik-row-icon"><Icon className={adminTone} aria-hidden /></span>
                      <div>
                        <Link to={r.kind === "team" ? `/teams/${r.id}` : "/organization"} className="glodrik-name-link">{r.name}</Link>
                        <div className="glodrik-muted">{r.kind === "team" ? "Team" : "Organization"}</div>
                      </div>
                    </div>
                  </Td>
                  <Td dataLabel="Default credential">
                    {credential(r.credential) ?? <span className="glodrik-muted">{r.kind === "team" ? "None: the organization's" : "None"}</span>}
                  </Td>
                  <Td dataLabel="Its hosts without one get">
                    {effective ?? <span className="glodrik-muted">Nothing: they can't be reached</span>}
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
            <EmptyStateFooter><Button variant="link" onClick={clearFilters}>Clear the filters</Button></EmptyStateFooter>
          </EmptyState>
        )}
      </div>
      {rows.length > 0 && <TableFooter {...paging.footer} />}
      {editing && (
        <EditDefaultModal row={editing} creds={creds.data} owners={owners} onClose={() => setEditing(null)}
          onDone={() => { setEditing(null); onChange(); }} />
      )}
    </>
  );
}

/** How a job's hosts get their machine credential: beside the filter, as Permissions' "About … roles". */
function DefaultsHelp() {
  return (
    <Popover headerContent="Default credentials" maxWidth="28rem" bodyContent={(
      <p>A job's hosts get their machine credential from the host, else from their groups, else from the template. Hosts
        without any get the template's team's default, else the organization's. Changes apply to the next jobs.</p>
    )}>
      <Button variant="link" icon={<OutlinedQuestionCircleIcon />}>About default credentials</Button>
    </Popover>
  );
}

/** Changing one default, on the dialog blueprint. */
function EditDefaultModal({ row, creds, owners, onClose, onDone }: {
  row: DefaultRow; creds?: Credential[]; owners: Owners; onClose: () => void; onDone: () => void;
}) {
  const [value, setValue] = useState(row.credential ?? "");
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const team = row.kind === "team";

  async function save(e: React.FormEvent) {
    e.preventDefault();
    setBusy(true);
    setError(null);
    try {
      await api.patch(team ? `/teams/${row.id}` : `/organizations/${row.id}`, { default_credential_id: value || null });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <Modal variant="small" isOpen onClose={busy ? undefined : onClose} aria-labelledby="default-title">
      <ModalHeader title={`Default credential of ${row.name}`} labelId="default-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form id="default-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline title={error} />}
          <FormGroup label="Machine credential" fieldId="default-credential">
            <MachineCredentialSelect id="default-credential" creds={creds} value={value} current={row.credential} owners={owners}
              owner={team ? row.id : null} none={team ? "None: the organization's" : "None"} onChange={setValue} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="default-form" icon={<CheckIcon />} isLoading={busy}
          isDisabled={busy || value === (row.credential ?? "")}>Save</Button>
      </ModalFooter>
    </Modal>
  );
}
