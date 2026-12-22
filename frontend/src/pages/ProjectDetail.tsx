// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  EmptyState,
  EmptyStateBody,
  Flex,
  Form,
  FormGroup,
  MenuToggle,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  PageSection,
  SearchInput,
  Tab,
  Tabs,
  TabTitleText,
  TextInput,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarGroup,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import GitIcon from "@patternfly/react-icons/dist/esm/icons/git-alt-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  countCertificates,
  type Project,
  type ProjectUsage,
  shortCommit,
  type WebhookSecret,
  type Webhooks,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyButton } from "../components/CopyButton";
import { CopyModal } from "../components/CopyModal";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { FieldHelp } from "../components/FormCard";
import { formatAgo, formatTime } from "../components/format";
import { History, useAuditLink } from "../components/History";
import { LiveUpdates } from "../components/LiveUpdates";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { CanceledNote, ProjectStatus, SyncProgress } from "../components/ProjectStatus";
import { SchedulesList } from "../components/SchedulesList";
import { LIVE_REFRESH_MS, SYNC_REFRESH_MS, useLiveRefresh } from "../components/useLiveRefresh";
import { useLoad } from "../components/useLoad";
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import { useOwners } from "../owners";
import { branchLabel, CONTENT_TABS, projectContentLink, projectState, webUrl } from "../projects";
import { DetailsActivity } from "./DetailsActivity";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import { ProjectContentCard, TILE_ICONS, useProjectContent } from "./ProjectContentCard";
import { StatsTab } from "./ProjectStats";
import { useSync } from "./Projects";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { FilterSelect } from "../components/FilterSelect";
import { KindTitle } from "../components/KindTitle";
import { RowActions } from "../components/RowActions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

type TabKey =
  | "details"
  | "content"
  | "used"
  | "permissions"
  | "jobs"
  | "schedules"
  | "notifications"
  | "stats";
/** A content kind's icon in the automation colour, as on the Content tab's tiles. */
function ContentIcon({ kind }: { kind: keyof typeof TILE_ICONS }) {
  const Icon = TILE_ICONS[kind];
  return <Icon className={toneClass("automation")} aria-hidden />;
}

/** The edit form's "Source control" section, option by option with the form's labels (AGENTS.md: every
 * option the form sets shows on the details page), then what the last sync found: its commit and submodules. */
function SourceCard({ p, onEdit }: { p: Project; onEdit?: () => void }) {
  const load = (id: string | null) => (s: AbortSignal) =>
    id ? api.get<Credential>(`/credentials/${id}`, s).catch(() => null) : Promise.resolve(null);
  const credential = useLoad(load(p.credential_id), [p.credential_id]);
  const proxy = useLoad(load(p.proxy_credential_id), [p.proxy_credential_id]);
  const content = useProjectContent(p);
  const ca = useLoad(load(p.ca_credential_id), [p.ca_credential_id]);
  const hidden = <span className="glodrik-muted">not visible to you</span>;
  if (p.kind !== "git") {
    return (
      <Card title="Source control" onEdit={onEdit}>
        <Row term="Source type">Local directory</Row>
        <Row term="Path on the worker">
          <span className="glodrik-mono">{p.path}</span>
          {p.path && <CopyButton text={p.path} label="path" />}
        </Row>
      </Card>
    );
  }
  const web = webUrl(p.url);
  return (
    <Card title="Source control" onEdit={onEdit}>
      <Row term="Source type">Git</Row>
      <Row term="Source credential">
        {p.credential_id ? (
          credential.data ? (
            <CredentialLink c={credential.data} />
          ) : (
            hidden
          )
        ) : (
          <span className="glodrik-muted">None (public repository)</span>
        )}
      </Row>
      <Row term="Repository URL">
        <div className="glodrik-repository-address">
          <span className="glodrik-mono glodrik-break">{p.url}</span>
          <Flex gap={{ default: "gapXs" }} flexWrap={{ default: "nowrap" }}>
            {p.url && <CopyButton text={p.url} label="repository URL" />}
            {web && (
              <Tooltip content="Open the repository">
                <Button
                  component="a"
                  href={web}
                  target="_blank"
                  rel="noopener noreferrer"
                  variant="plain"
                  size="sm"
                  aria-label="Open the repository"
                  icon={<ExternalLinkAltIcon />}
                />
              </Tooltip>
            )}
          </Flex>
        </div>
      </Row>
      <Row term="Branch / tag / commit">
        {p.branch || p.synced_branch ? (
          <span className="glodrik-chip glodrik-mono">{branchLabel(p)}</span>
        ) : (
          <span className="glodrik-muted">the repository's default branch</span>
        )}
        {!p.branch && p.synced_branch && (
          <span className="glodrik-muted"> (the repository's default)</span>
        )}
      </Row>
      <Row term="Proxy">
        {p.proxy_credential_id ? (
          proxy.data ? (
            <>
              <CredentialLink c={proxy.data} />{" "}
              <span className="glodrik-mono">{proxy.data.url}</span>
            </>
          ) : (
            hidden
          )
        ) : p.proxy_direct ? (
          "None: git connects directly"
        ) : (
          <span className="glodrik-muted">The worker's settings</span>
        )}
      </Row>
      <Row term="Certificate authorities">
        {p.ca_credential_id ? (
          ca.data ? (
            <>
              <CredentialLink c={ca.data} />{" "}
              <span className="glodrik-muted">({countCertificates(ca.data.certificates)})</span>
            </>
          ) : (
            hidden
          )
        ) : (
          <span className="glodrik-muted">None: the management EE's</span>
        )}
      </Row>
      <Row term="Ignore certificate validation">
        <SettingStatus enabled={p.skip_tls_verify} />
        {p.skip_tls_verify && (
          <span className="glodrik-muted">git doesn't check the server's certificate</span>
        )}
      </Row>
      <Row term="Allow branch override">
        <SettingStatus enabled={p.allow_branch_override} />
      </Row>
      <Row term="Track submodules">
        <SettingStatus enabled={p.track_submodules} />
      </Row>
      <Row term="Git LFS">
        <SettingStatus enabled={p.lfs} />
      </Row>
      <Row term="Revision">
        {p.revision ? (
          <>
            <span className="glodrik-mono" title={p.revision}>
              {shortCommit(p.revision).slice(0, 8)}
            </span>
            <CopyButton text={p.revision} label="commit" />
            {p.content_revision && (
              <span className="glodrik-muted">
                with requirements{" "}
                <span className="glodrik-mono" title={p.content_revision}>
                  {shortCommit(p.content_revision).slice(0, 8)}
                </span>
              </span>
            )}
          </>
        ) : (
          <span className="glodrik-muted">not synced yet</span>
        )}
      </Row>
      {content.data && (
        <Row term="Automation content">
          {/* Each count opens its category on the Content tab; one span, so the row's gap doesn't space the dots. */}
          <span>
            {CONTENT_TABS.map(({ key, noun }, n) => (
              <span key={key}>
                {n > 0 && (
                  <span className="glodrik-muted" aria-hidden>
                    {" "}
                    ·{" "}
                  </span>
                )}
                <Link to={projectContentLink(key)} className="glodrik-content-count">
                  <ContentIcon kind={key} />
                  {content.data![key].length} {content.data![key].length === 1 ? noun : `${noun}s`}
                </Link>
              </span>
            ))}
          </span>
        </Row>
      )}
      {p.submodules.length > 0 && (
        <Row term="Submodules">
          <ul className="glodrik-plain-list">
            {p.submodules.map((sm) => (
              <li key={sm.path}>
                <span className="glodrik-mono">{sm.path}</span>{" "}
                <span className="glodrik-mono glodrik-muted" title={sm.commit}>
                  {shortCommit(sm.commit).slice(0, 8)}
                </span>
              </li>
            ))}
          </ul>
        </Row>
      )}
    </Card>
  );
}

/** The edit form's "Sync behavior" section (git), with its labels. Sync on push's secrets are on the Permissions tab. */
function SyncCard({ p, onEdit }: { p: Project; onEdit?: () => void }) {
  return (
    <Card title="Sync behavior" onEdit={onEdit}>
      <Row term="Update on launch">
        <SettingStatus enabled={p.update_on_launch} />
      </Row>
      <Row term="Install requirements">
        <SettingStatus enabled={p.install_requirements} />
      </Row>
      <Row term="Sync on push">
        <SettingStatus enabled={p.sync_on_push} />
        {p.sync_on_push &&
          (p.webhook_secret_count ? (
            <Link to="?tab=permissions">
              {p.webhook_secret_count} webhook secret{p.webhook_secret_count === 1 ? "" : "s"}
            </Link>
          ) : (
            <Link to="?tab=permissions" className="glodrik-warning-text">
              no webhook secret yet: pushes are refused
            </Link>
          ))}
      </Row>
      <Row term="Cache timeout">
        {!p.update_on_launch ? (
          <span className="glodrik-muted">only with update on launch</span>
        ) : p.update_cache_seconds ? (
          `${p.update_cache_seconds} seconds`
        ) : (
          "0: every launch syncs"
        )}
      </Row>
      <Row term="Sync timeout">
        {p.sync_timeout_seconds ? `${p.sync_timeout_seconds} seconds` : "None: no time limit"}
      </Row>
    </Card>
  );
}

const NAME_HELP = "Which git server uses it.";

/** A webhook secret in its dialogs (New, Rename, Remove; the dialog blueprint): a bordered row, when it was last used
 * at the right. */
function SecretRow({ w }: { w: WebhookSecret }) {
  return (
    <DialogObject
      label="Webhook secret"
      icon={<KeyIcon className={toneClass("automation")} aria-hidden />}
      name={w.name}
      chip={w.last_used_at ? `used ${formatAgo(w.last_used_at)}` : "never used"}
    />
  );
}

/** A new webhook secret: a name, then the secret, shown once, with what the git server needs beside it. */
function NewSecretModal({
  p,
  url,
  onClose,
  onMade,
}: {
  p: Project;
  url: string;
  onClose: () => void;
  onMade: () => void;
}) {
  const [name, setName] = useState("");
  const [made, setMade] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = !!name.trim();
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(
        await api.post<WebhookSecret>(`/projects/${p.id}/webhook-secrets`, { name: name.trim() }),
      );
      onMade();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="secret-title"
    >
      <ModalHeader
        labelId="secret-title"
        title={made ? "Webhook secret created" : "New webhook secret"}
      />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {made?.secret ? (
          <>
            <Alert
              variant="warning"
              isInline
              isPlain
              title="Enter it at the git server now: it isn't shown again."
            />
            <ul
              className="glodrik-panel glodrik-dialog-list glodrik-secret-values"
              aria-label={`Webhook for ${made.name}`}
            >
              <li>
                <span className="glodrik-muted">Payload URL</span>
                <span className="glodrik-mono glodrik-break">{url}</span>
                <CopyButton text={url} label="payload URL" />
              </li>
              <li>
                <span className="glodrik-muted">Secret</span>
                <span className="glodrik-mono glodrik-break">{made.secret}</span>
                <CopyButton text={made.secret} label="secret" />
              </li>
              <li>
                <span className="glodrik-muted">Content type</span>
                <span className="glodrik-mono">application/json</span>
                <span />
              </li>
            </ul>
          </>
        ) : (
          <Form id="secret-form" onSubmit={(e) => void create(e)}>
            <FormGroup
              label="Name"
              fieldId="w-name"
              isRequired
              labelHelp={<FieldHelp label="Name">{NAME_HELP}</FieldHelp>}
            >
              <TextInput
                id="w-name"
                value={name}
                onChange={(_e, v) => setName(v)}
                autoFocus
                maxLength={127}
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
              form="secret-form"
              icon={<PlusIcon />}
              isLoading={busy}
              isDisabled={busy || !valid}
            >
              Create secret
            </Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}

/** A webhook secret's new name; the secret stays. */
function RenameSecretModal({
  p,
  secret,
  onClose,
  onDone,
}: {
  p: Project;
  secret: WebhookSecret;
  onClose: () => void;
  onDone: () => void;
}) {
  const [name, setName] = useState(secret.name);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = !!name.trim();
  async function save(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      await api.patch(`/projects/${p.id}/webhook-secrets/${secret.id}`, { name: name.trim() });
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="rename-title"
    >
      <ModalHeader labelId="rename-title" title="Rename webhook secret" />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        <SecretRow w={secret} />
        <Form id="rename-form" onSubmit={(e) => void save(e)}>
          <FormGroup
            label="New name"
            fieldId="w-rename"
            isRequired
            labelHelp={
              <FieldHelp label="New name">{NAME_HELP} The secret itself stays the same.</FieldHelp>
            }
          >
            <TextInput
              id="w-rename"
              value={name}
              onChange={(_e, v) => setName(v)}
              autoFocus
              maxLength={127}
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
          form="rename-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !valid || name.trim() === secret.name}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}

/** Sync on push's secrets: who may start syncs from a git server, so they're with the roles. Several, to
 * rotate without a gap and for mirrors; each shown once, when it's made. Admins make and remove them. */
function WebhookSecrets({ p, onChange }: { p: Project; onChange: () => void }) {
  const hooks = useLoad(
    (s) => api.get<Webhooks>(`/projects/${p.id}/webhook-secrets`, s),
    [p.id, p.sync_on_push],
  );
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<WebhookSecret | null>(null);
  const admin = can(p, "admin");
  const h = hooks.data;
  const url = h ? `${window.location.origin}${h.path}` : "";
  const [removing, setRemoving] = useState<WebhookSecret | null>(null);
  const { sorted, th } = useSort(h?.secrets ?? [], {
    name: (w) => w.name,
    by: (w) => w.created_by,
    made: (w) => -new Date(w.created_at).getTime(),
    last: (w) => (w.last_used_at ? -new Date(w.last_used_at).getTime() : null),
  });
  return (
    <section className="glodrik-panel glodrik-card glodrik-webhooks" aria-label="Webhook secrets">
      <header className="glodrik-card-head glodrik-card-head-tall">
        <Title headingLevel="h2" size="lg">
          Webhook secrets
        </Title>
        {admin && h && (
          <Button variant="secondary" icon={<PlusIcon />} onClick={() => setCreating(true)}>
            New secret
          </Button>
        )}
      </header>
      <div className="glodrik-card-body">
        {hooks.error && <Alert variant="danger" isInline isPlain title={hooks.error} />}
        {h && !h.sync_on_push && (
          <Alert
            variant="warning"
            isInline
            title="Sync on push is off: pushes are refused. Turn it on with Edit project."
          />
        )}
        {h && (
          <dl className="glodrik-card-rows glodrik-card-rows-flat">
            <Row term="Payload URL">
              <span className="glodrik-mono glodrik-break">{url}</span>
              <CopyButton text={url} label="payload URL" />
            </Row>
            <Row term="Content type">application/json</Row>
          </dl>
        )}
        {h &&
          (h.secrets.length ? (
            <div className="glodrik-panel">
              <Table aria-label="Webhook secrets" variant="compact">
                <Thead>
                  <Tr>
                    <Th sort={th("name")}>Name</Th>
                    <Th sort={th("by")} modifier="nowrap">
                      Made by
                    </Th>
                    <Th sort={th("made")}>Made</Th>
                    <Th sort={th("last")} modifier="nowrap">
                      Last used
                    </Th>
                    <Th screenReaderText="Actions" />
                  </Tr>
                </Thead>
                <Tbody>
                  {sorted.map((w) => (
                    <Tr key={w.id}>
                      <Td dataLabel="Name" className="glodrik-mono glodrik-strong">
                        {w.name}
                      </Td>
                      <Td dataLabel="Made by">
                        {w.created_by ?? <span className="glodrik-muted">–</span>}
                      </Td>
                      <Td dataLabel="Made">
                        <Tooltip content={formatTime(w.created_at)}>
                          <span tabIndex={0}>{formatAgo(w.created_at)}</span>
                        </Tooltip>
                      </Td>
                      <Td dataLabel="Last used">
                        {w.last_used_at ? (
                          <Tooltip content={formatTime(w.last_used_at)}>
                            <span tabIndex={0}>{formatAgo(w.last_used_at)}</span>
                          </Tooltip>
                        ) : (
                          <span className="glodrik-muted">never</span>
                        )}
                      </Td>
                      <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                        {admin && (
                          <RowActions
                            name={w.name}
                            edit={() => setRenaming(w)}
                            more={[
                              {
                                label: "Remove secret",
                                danger: true,
                                onClick: () => setRemoving(w),
                              },
                            ]}
                          />
                        )}
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            </div>
          ) : (
            <p className="glodrik-muted">
              No webhook secrets yet
              {h.sync_on_push ? ": pushes are refused until one is made." : "."}
            </p>
          ))}
        {!admin && (
          <p className="glodrik-muted glodrik-small pf-v6-u-mt-sm">
            Admins of the project make and remove webhook secrets.
          </p>
        )}
      </div>
      {renaming && (
        <RenameSecretModal
          p={p}
          secret={renaming}
          onClose={() => setRenaming(null)}
          onDone={() => {
            setRenaming(null);
            hooks.reload();
          }}
        />
      )}
      {creating && (
        <NewSecretModal
          p={p}
          url={url}
          onClose={() => setCreating(false)}
          onMade={() => {
            hooks.reload();
            onChange();
          }}
        />
      )}
      {removing && (
        <ConfirmModal
          title="Remove webhook secret?"
          confirm="Remove secret"
          icon={<TrashIcon />}
          action={() => api.delete(`/projects/${p.id}/webhook-secrets/${removing.id}`)}
          onClose={() => setRemoving(null)}
          onDone={() => {
            setRemoving(null);
            hooks.reload();
            onChange();
          }}
        >
          <SecretRow w={removing} />
          <p>
            Pushes signed with it are refused from now on. Update the webhook at the git server
            first if it still uses this secret.
          </p>
          {h && h.secrets.length === 1 && h.sync_on_push && (
            <Alert
              variant="warning"
              isInline
              isPlain
              title="It's the only one: sync on push stops working until a new secret is made."
            />
          )}
        </ConfirmModal>
      )}
    </section>
  );
}

const USE_KINDS = {
  template: "Template",
  inventory_source: "Inventory source",
  remote_source: "Remote source",
} as const;
type Use = ProjectUsage["uses"][number];
const usageLink = (u: Use) =>
  u.kind === "template"
    ? `/templates/${u.id}`
    : u.kind === "remote_source"
      ? `/library/remote-sources/${u.id}`
      : `/inventories/${u.inventory_id}?tab=sources`;
/** A use's icon kind: an inventory source's inventory. */
const usageKind = (u: Use) => (u.kind === "inventory_source" ? "inventory" : u.kind);

/** The Used by tab: the templates, inventory sources and remote sources that run from the project, with the
 * playbook, inventory path or role each uses; a project may have hundreds, so with a search, a kind filter and paging. */
function UsedByTab({ usage, error }: { usage?: ProjectUsage; error: string | null }) {
  const [search, setSearch] = useState("");
  const [kinds, setKinds] = useState<string[]>([]);
  const q = search.trim().toLowerCase();
  const uses = usage?.uses ?? [];
  const shown = useMemo(
    () =>
      uses.filter(
        (u) =>
          (!kinds.length || kinds.includes(u.kind)) &&
          (!q || u.name.toLowerCase().includes(q) || u.path.toLowerCase().includes(q)),
      ),
    [uses, kinds, q],
  );
  const { sorted, th } = useSort(
    shown,
    {
      where: (u) => u.name,
      kind: (u) => USE_KINDS[u.kind],
      path: (u) => u.path,
    },
    { key: "where", dir: "asc" },
  );
  const paging = usePaging(sorted, `${q}|${kinds.join()}`);
  const clear = () => {
    setSearch("");
    setKinds([]);
  };
  return (
    <div>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
      <div className="glodrik-panel">
        <Toolbar clearAllFilters={clear}>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                aria-label="Find a template or source"
                placeholder="Find a template or source…"
                value={search}
                onChange={(_e, v) => setSearch(v)}
                onClear={() => setSearch("")}
                style={{ minWidth: "18rem" }}
              />
            </ToolbarItem>
            <ToolbarGroup variant="filter-group">
              <FilterSelect
                category="Kind"
                options={Object.entries(USE_KINDS).map(([value, label]) => ({ value, label }))}
                chosen={kinds}
                onChange={setKinds}
              />
            </ToolbarGroup>
          </ToolbarContent>
        </Toolbar>
        <Table aria-label="Used by" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("where")}>Name</Th>
              <Th sort={th("kind")}>Kind</Th>
              <Th sort={th("path")}>Playbook or path</Th>
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((u) => (
              <Tr key={`${u.kind}:${u.id}`}>
                <Td dataLabel="Name">
                  <KindLink kind={usageKind(u)} to={usageLink(u)}>
                    {u.name}
                  </KindLink>
                </Td>
                <Td dataLabel="Kind">{USE_KINDS[u.kind]}</Td>
                <Td dataLabel="Playbook or path">
                  <span className="glodrik-mono glodrik-break">{u.path}</span>
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
        {usage && !shown.length && (
          <EmptyState
            titleText={
              uses.length
                ? "Nothing matches"
                : usage.hidden
                  ? "None you can see"
                  : "Nothing uses it yet"
            }
            headingLevel="h3"
            variant="sm"
          >
            {uses.length > 0 && (
              <EmptyStateBody>
                <Button variant="link" isInline onClick={clear}>
                  Clear the filters
                </Button>
              </EmptyStateBody>
            )}
          </EmptyState>
        )}
      </div>
      <TableFooter {...paging.footer} />
      {usage?.hidden ? <p className="glodrik-muted">And {usage.hidden} you can't see.</p> : null}
    </div>
  );
}

/** Deleting a project: refused while templates, inventory sources or remote sources use it, so those are listed and Delete waits
 * for them to go. Like "Sync all", what it's about is a bordered list: the project, then what's in the way. */
export function DeleteProjectModal({
  p,
  onClose,
  onDone,
}: {
  p: Project;
  onClose: () => void;
  onDone: () => void;
}) {
  const usage = useLoad((s) => api.get<ProjectUsage>(`/projects/${p.id}/usage`, s), [p.id]);
  const using = usage.data?.uses ?? [];
  const blocked = using.length + (usage.data?.hidden ?? 0);
  const ProjectIcon = p.kind === "git" ? GitIcon : KIND_ICONS.project;
  return (
    <ConfirmModal
      title="Delete project?"
      confirm="Delete project"
      icon={<TrashIcon />}
      disabled={!usage.data || blocked > 0}
      action={() => api.delete(`/projects/${p.id}`)}
      onClose={onClose}
      onDone={onDone}
    >
      <ul className="glodrik-panel glodrik-dialog-list" aria-label="Project">
        <li>
          <ProjectIcon className={toneClass("automation")} aria-hidden />
          <span className="glodrik-strong glodrik-break">{p.name}</span>
          {p.kind === "git" && (
            <span className="glodrik-dialog-chip glodrik-chip glodrik-mono glodrik-break">
              {branchLabel(p)}
            </span>
          )}
        </li>
      </ul>
      {usage.error && <Alert variant="danger" isInline isPlain title={usage.error} />}
      {blocked > 0 ? (
        <>
          <p>
            {blocked === 1
              ? "A template, inventory source or remote source uses"
              : `${blocked} templates, inventory sources and remote sources use`}{" "}
            this project
            {usage.data?.hidden ? `, ${usage.data.hidden} of them ones you can't see` : ""}. Point
            {blocked === 1 ? " it" : " them"} at another project or delete{" "}
            {blocked === 1 ? "it" : "them"} first:
          </p>
          {using.length > 0 && (
            <ul className="glodrik-panel glodrik-dialog-list" aria-label="What uses it">
              {using.map((u) => {
                const kind = usageKind(u);
                const Icon = KIND_ICONS[kind];
                return (
                  <li key={`${u.kind}:${u.id}`}>
                    <Icon className={toneClass(KIND_TONES[kind])} aria-hidden />
                    <Link to={usageLink(u)} className="glodrik-name-link glodrik-break">
                      {u.name}
                    </Link>
                  </li>
                );
              })}
            </ul>
          )}
        </>
      ) : (
        usage.data && (
          <p>
            Its settings, roles and webhook secrets go
            {p.kind === "git" ? ", and workers drop its clone" : ""}. Its syncs and job runs are
            kept.
          </p>
        )
      )}
    </ConfirmModal>
  );
}

export function ProjectPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const notice = (useLocation().state as { notice?: string } | null)?.notice;
  const owners = useOwners();
  const [params, setParams] = useSearchParams();
  const tab = (
    [
      "details",
      "content",
      "used",
      "permissions",
      "jobs",
      "schedules",
      "notifications",
      "stats",
    ].includes(params.get("tab") ?? "")
      ? params.get("tab")
      : "details"
  ) as TabKey;
  const project = useLoad((s) => api.get<Project>(`/projects/${id}`, s), [id]);
  // Loaded again on coming back to the tab: a template made meanwhile shows.
  const usage = useLoad(
    (s) =>
      tab === "used"
        ? api.get<ProjectUsage>(`/projects/${id}/usage`, s)
        : Promise.resolve(undefined),
    [id, tab === "used"],
  );
  const [menu, setMenu] = useState(false);
  const { sync, error: syncError } = useSync(project.reload);
  const p = project.data?.id === id ? project.data : undefined;
  useBreadcrumb([{ label: p?.name ?? "…" }]);
  const state = p ? projectState(p) : null;
  const [live, setLive] = useState(true);
  const [now, setNow] = useState(Date.now);
  const interval = state === "syncing" ? SYNC_REFRESH_MS : LIVE_REFRESH_MS;
  // Live on Details, where the toggle is (Jobs has its own); on other tabs only while a sync runs, for the header.
  useLiveRefresh(Boolean(p) && (tab === "details" ? live : state === "syncing"), interval, () => {
    project.reload();
    setNow(Date.now());
  });

  const [deleting, setDeleting] = useState(false);
  const [copying, setCopying] = useState(false);
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const edit = p && can(p, "edit") ? () => navigate(`/projects/${p.id}/edit`) : undefined;
  const auditLink = useAuditLink(p);

  const failed = failedLoad(project);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(project.error || syncError) && (
          <Alert
            variant="danger"
            isInline
            title={project.error ?? syncError}
            className="pf-v6-u-my-sm"
          />
        )}
        {notice && <Alert variant="warning" isInline title={notice} className="pf-v6-u-my-sm" />}
        {p && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="project">{p.name}</KindTitle>
                {p.sync_job_id ? (
                  <Link to={`/jobs/${p.sync_job_id}`} className="glodrik-project-status-link">
                    <ProjectStatus p={p} />
                  </Link>
                ) : (
                  <ProjectStatus p={p} />
                )}
              </Flex>
              {p.description && <p className="glodrik-project-description">{p.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(p)}
              </div>
              {state === "failed" && p.sync_error && (
                <div className="glodrik-project-error">
                  {p.sync_error}
                  {p.sync_job_id && (
                    <>
                      {" "}
                      · <Link to={`/jobs/${p.sync_job_id}`}>Open sync job</Link>
                    </>
                  )}
                </div>
              )}
            </div>
            <div className="glodrik-project-actions">
              <Flex
                gap={{ default: "gapSm" }}
                flexWrap={{ default: "wrap" }}
                justifyContent={{ default: "justifyContentFlexEnd" }}
              >
                {(tab === "details" || tab === "jobs") && (
                  <LiveUpdates
                    active={live}
                    interval={tab === "jobs" ? JOBS_LIVE_MS : interval}
                    onToggle={() => setLive((value) => !value)}
                  />
                )}
                {p.kind === "git" && can(p, "use") && (
                  <Button
                    variant="secondary"
                    icon={<SyncIcon />}
                    isDisabled={state === "syncing"}
                    onClick={() => void sync(p)}
                  >
                    {state === "syncing" ? "Syncing" : "Sync project"}
                  </Button>
                )}
                {edit && (
                  <Button icon={<PencilAltIcon />} onClick={edit}>
                    Edit project
                  </Button>
                )}
                {/* Only what's rare and can't be undone; the tabs are the navigation. In a menu, it's a step away. */}
                {can(p, "edit") && (
                  <Dropdown
                    isOpen={menu}
                    onOpenChange={setMenu}
                    popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="plain"
                        className="glodrik-kebab"
                        aria-label="More actions"
                        isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}
                      >
                        <EllipsisVIcon />
                      </MenuToggle>
                    )}
                  >
                    <DropdownList>
                      <DropdownItem
                        onClick={() => {
                          setMenu(false);
                          setCopying(true);
                        }}
                      >
                        Copy project
                      </DropdownItem>
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete project
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              {p.kind === "git" && (
                <div className="glodrik-muted glodrik-project-last">
                  {p.synced_at ? (
                    <>
                      Last synced{" "}
                      <Tooltip content={formatTime(p.synced_at)}>
                        <span tabIndex={0}>{formatAgo(p.synced_at)}</span>
                      </Tooltip>
                    </>
                  ) : (
                    "Not synced yet"
                  )}
                  {p.revision && (
                    <>
                      {" "}
                      ·{" "}
                      <span className="glodrik-mono">
                        {branchLabel(p)} @ {shortCommit(p.revision).slice(0, 8)}
                      </span>
                    </>
                  )}
                </div>
              )}
              {state === "syncing" && <SyncProgress p={p} />}
              <CanceledNote p={p} />
            </div>
          </Flex>
        )}
        {p && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) => setTab(k as TabKey)}
            aria-label="Project"
            className="glodrik-project-tabs"
            isOverflowHorizontal
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            {p.kind === "git" && (
              <Tab eventKey="content" title={<TabTitleText>Content</TabTitleText>} />
            )}
            <Tab eventKey="used" title={<TabTitleText>Used by</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            {p.kind === "git" && (
              <Tab eventKey="schedules" title={<TabTitleText>Schedules</TabTitleText>} />
            )}
            {p.kind === "git" && (
              <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
            )}
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      {p && (
        <PageSection isFilled>
          {tab === "details" && (
            <div className="glodrik-project-details" key={p.id}>
              <DetailsActivity of="project" id={p.id} syncs={p.kind === "git"} now={now} />
              <div className="glodrik-card-grid glodrik-card-grid-even">
                <SourceCard p={p} onEdit={edit} />
                {p.kind === "git" && <SyncCard p={p} onEdit={edit} />}
              </div>
              <History
                title="Recent changes"
                owner="project"
                path={`/projects/${p.id}/history`}
                auditLink={auditLink}
                refresh={now}
              />
            </div>
          )}
          {tab === "permissions" && (
            <>
              <PermissionsView
                organizationName={
                  owners.organizations.find((o) => o.id === p.organization_id)?.name
                }
                scope={{
                  type: "project",
                  id: p.id,
                  name: p.name,
                  organizationId: p.organization_id,
                  ownerTeam: p.team_id,
                  canAdmin: can(p, "admin"),
                }}
              >
                {p.kind === "git" && <WebhookSecrets p={p} onChange={project.reload} />}
              </PermissionsView>
              {/* Full width below the access and roles, so an entry's details fit beside the list. */}
              <History
                title="Recent changes"
                owner="project"
                path={`/projects/${p.id}/history?topic=access`}
                auditLink={auditLink}
              />
            </>
          )}
          {tab === "content" && p.kind === "git" && <ProjectContentCard project={p} />}
          {tab === "used" && <UsedByTab usage={usage.data} error={usage.error} />}
          {tab === "jobs" && <JobRunsTab scope={{ kind: "project", project: p }} live={live} />}
          {tab === "schedules" && p.kind === "git" && (
            <SchedulesList
              scope={{ kind: "project", id: p.id }}
              mayCreate={can(p, "use")}
              history={{ path: `/projects/${p.id}/history`, owner: "project", auditLink }}
            />
          )}
          {tab === "notifications" && p.kind === "git" && (
            <NotificationsTab
              scope={{ type: "project", id: p.id }}
              organizationId={p.organization_id}
              ownerTeam={p.team_id}
              canEdit={can(p, "edit")}
              history={{ path: `/projects/${p.id}/history`, owner: "project", auditLink }}
            />
          )}
          {tab === "stats" && <StatsTab scope={{ kind: "project", project: p }} />}
        </PageSection>
      )}
      {copying && p && <CopyModal kind="project" item={p} onClose={() => setCopying(false)} />}
      {deleting && p && (
        <DeleteProjectModal
          p={p}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/projects")}
        />
      )}
    </>
  );
}
