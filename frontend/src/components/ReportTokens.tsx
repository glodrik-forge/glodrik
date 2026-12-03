// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Reporting tokens: the teams' tokens for external runs, which the glodrik.report collection's callback plugin
 * reports with (docs: design/external-runs.md), as the organization's External runs tab: a list like the others
 * (search, Team and Last used filters, New reporting token at its end). Team admins (and organization admins) create
 * and revoke them; a token's value is shown once, with how to set up a controller. */

import {
  Alert,
  Button,
  CodeBlock,
  CodeBlockAction,
  CodeBlockCode,
  Content,
  EmptyState,
  EmptyStateBody,
  EmptyStateFooter,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  SearchInput,
  TextInput,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
} from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { api, can, type Organization, type ReportToken, type Team } from "../api";
import { useSort } from "../components/useSort";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { ConfirmModal, DialogObject } from "./ConfirmModal";
import { CopyButton } from "./CopyButton";
import { KindLink } from "./DetailCard";
import { FilterSelect } from "./FilterSelect";
import { MenuSelect } from "./FormCard";
import { formatTime } from "./format";
import { RowActions } from "./RowActions";
import { TableFooter, usePaging } from "./TableFooter";
import { useLoad } from "./useLoad";

const TeamIcon = KIND_ICONS.team;

/** What a controller needs: the collection from this Glodrik, and the environment the plugin reads. */
export function setupSnippet(origin: string, token: string): string {
  return [
    `ansible-galaxy collection install ${origin}/api/external/collection`,
    `export GLODRIK_REPORT_URL=${origin}`,
    `export GLODRIK_REPORT_TOKEN=${token}`,
    "export ANSIBLE_CALLBACKS_ENABLED=glodrik.report.report",
  ].join("\n");
}

const USE_OPTIONS = [
  { value: "used", label: "Used" },
  { value: "never", label: "Never used" },
];

export function ReportTokens({ org, teams }: { org: Organization; teams: Team[] }) {
  const tokens = useLoad(
    (s) => api.get<ReportToken[]>(`/report-tokens?organization=${org.id}`, s),
    [org.id],
  );
  const [search, setSearch] = useState("");
  const [teamFilter, setTeamFilter] = useState<string[]>([]);
  const [use, setUse] = useState<string[]>([]);
  const [creating, setCreating] = useState(false);
  const [revoking, setRevoking] = useState<ReportToken | null>(null);
  const adminTeams = teams.filter((t) => can(t, "admin"));
  const teamName = (id: string) => teams.find((t) => t.id === id)?.name ?? "–";
  const all = tokens.data ?? [];
  const q = search.trim().toLowerCase();
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const rows = useMemo(
    () =>
      all.filter(
        (t) =>
          (!q || `${t.name} ${teamName(t.team_id)}`.toLowerCase().includes(q)) &&
          (!teamFilter.length || teamFilter.includes(t.team_id)) &&
          (!use.length || use.includes(t.last_used_at ? "used" : "never")),
      ),
    [all, q, teamFilter, use, teams],
  );
  const { sorted, th } = useSort(rows, {
    name: (t) => t.name,
    team: (t) => teamName(t.team_id),
    created: (t) => -new Date(t.created_at).getTime(),
    last: (t) => (t.last_used_at ? -new Date(t.last_used_at).getTime() : null),
  });
  const paging = usePaging(sorted, JSON.stringify([q, teamFilter, use]));
  const teamOptions = [...new Set(all.map((t) => t.team_id))]
    .map((id) => ({ value: id, label: teamName(id) }))
    .sort((a, b) => a.label.localeCompare(b.label));
  const filtered = !!(q || teamFilter.length || use.length);
  const clearFilters = () => {
    setSearch("");
    setTeamFilter([]);
    setUse([]);
  };

  return (
    <>
      {tokens.error && (
        <Alert variant="danger" isInline title={tokens.error} className="pf-v6-u-mb-md" />
      )}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clearFilters}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a token"
                placeholder="Find a token…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Team"
                options={teamOptions}
                chosen={teamFilter}
                onChange={setTeamFilter}
              />
              <FilterSelect
                category="Last used"
                options={USE_OPTIONS}
                chosen={use}
                onChange={setUse}
              />
            </ToolbarGroup>
            {adminTeams.length > 0 && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <Button variant="secondary" icon={<PlusIcon />} onClick={() => setCreating(true)}>
                  New reporting token
                </Button>
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Reporting tokens" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("name")}>Name</Th>
              <Th sort={th("team")}>Team</Th>
              <Th sort={th("created")}>Created</Th>
              <Th sort={th("last")} modifier="nowrap">
                Last used
              </Th>
              <Th screenReaderText="Actions" />
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((t) => (
              <Tr key={t.id}>
                <Td dataLabel="Name" className="glodrik-strong">
                  {t.name}
                </Td>
                <Td dataLabel="Team">
                  <KindLink kind="team" to={`/teams/${t.team_id}`}>
                    {teamName(t.team_id)}
                  </KindLink>
                </Td>
                <Td dataLabel="Created">
                  {formatTime(t.created_at)}
                  {t.created_by && <span className="glodrik-muted"> by {t.created_by}</span>}
                </Td>
                <Td dataLabel="Last used" modifier="nowrap">
                  {t.last_used_at ? (
                    formatTime(t.last_used_at)
                  ) : (
                    <span className="glodrik-muted">Never</span>
                  )}
                </Td>
                <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                  <RowActions
                    name={t.name}
                    more={[{ label: "Revoke", danger: true, onClick: () => setRevoking(t) }]}
                  />
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {tokens.data &&
          !rows.length &&
          (filtered ? (
            <EmptyState titleText="No token matches" headingLevel="h2" variant="sm">
              <EmptyStateFooter>
                <Button variant="link" onClick={clearFilters}>
                  Clear the filters
                </Button>
              </EmptyStateFooter>
            </EmptyState>
          ) : (
            <EmptyState titleText="No reporting tokens yet" headingLevel="h2" variant="sm">
              <EmptyStateBody>
                Playbooks run with ansible-playbook on a controller of your own show up as external
                runs when the glodrik.report collection reports them with a team's token: with their
                output, host results and notifications. A token can only report runs.
              </EmptyStateBody>
            </EmptyState>
          ))}
      </div>
      {rows.length > 0 && <TableFooter {...paging.footer} />}
      {creating && (
        <NewTokenModal
          teams={adminTeams}
          onClose={() => setCreating(false)}
          onMade={tokens.reload}
        />
      )}
      {revoking && (
        <ConfirmModal
          title="Revoke token?"
          confirm="Revoke token"
          icon={<TrashIcon />}
          action={() => api.delete(`/report-tokens/${revoking.id}`)}
          onClose={() => setRevoking(null)}
          onDone={() => {
            setRevoking(null);
            tokens.reload();
          }}
        >
          <DialogObject label="Token" name={revoking.name} detail={teamName(revoking.team_id)} />
          <p>
            Controllers using it can't report any more; a run that's reporting now ends as stopped
            reporting. Its runs stay.
          </p>
        </ConfirmModal>
      )}
    </>
  );
}

function NewTokenModal({
  teams,
  onClose,
  onMade,
}: {
  teams: Team[];
  onClose: () => void;
  onMade: () => void;
}) {
  const [teamId, setTeamId] = useState(teams[0]?.id ?? "");
  const [name, setName] = useState("");
  const [made, setMade] = useState<ReportToken | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(
        await api.post<ReportToken>("/report-tokens", { team_id: teamId, name: name.trim() }),
      );
      onMade();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  const snippet = made?.token ? setupSnippet(window.location.origin, made.token) : "";
  return (
    <Modal
      isOpen
      onClose={onClose}
      variant={made ? "medium" : "small"}
      aria-labelledby="token-title"
    >
      <ModalHeader
        labelId="token-title"
        title={made ? `Reporting token ${made.name}` : "New reporting token"}
        description={
          made
            ? "Copy it now: it isn't shown again. Keep it like a password, out of ansible.cfg and git."
            : undefined
        }
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline title={error} />}
        {made?.token ? (
          <>
            <Content component="p">
              On the controller, install the collection and set the plugin's environment:
            </Content>
            <CodeBlock
              actions={
                <CodeBlockAction>
                  <CopyButton text={snippet} label="setup" />
                </CodeBlockAction>
              }
            >
              <CodeBlockCode>{snippet}</CodeBlockCode>
            </CodeBlock>
            <Content component="p" className="glodrik-muted">
              Or in ansible.cfg:{" "}
              <span className="glodrik-mono">callbacks_enabled = glodrik.report.report</span> under
              [defaults], and <span className="glodrik-mono">url = …</span> under
              [callback_glodrik_report]; the token stays in the environment.
            </Content>
          </>
        ) : (
          <Form id="token-form" onSubmit={(e) => void create(e)}>
            <FormGroup label="Team" fieldId="t-team" isRequired>
              <MenuSelect
                id="t-team"
                value={teamId}
                onChange={setTeamId}
                filter={teams.length > 10}
                options={teams.map((t) => ({
                  value: t.id,
                  label: t.name,
                  icon: <TeamIcon className={toneClass(KIND_TONES.team)} aria-hidden />,
                }))}
              />
            </FormGroup>
            <FormGroup label="Name" fieldId="t-name" isRequired>
              <TextInput
                id="t-name"
                value={name}
                onChange={(_e, v) => setName(v)}
                maxLength={127}
                autoFocus
                isRequired
              />
            </FormGroup>
          </Form>
        )}
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        {made ? (
          <Button onClick={onClose}>Done</Button>
        ) : (
          <>
            <Button variant="secondary" onClick={onClose} isDisabled={busy}>
              Cancel
            </Button>
            <Button
              type="submit"
              form="token-form"
              icon={<PlusIcon />}
              isLoading={busy}
              isDisabled={busy || !teamId || !name.trim()}
            >
              Create token
            </Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}
