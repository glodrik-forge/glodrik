import { useContext, useEffect, useState } from "react";
import { Link, useLocation, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Dropdown, DropdownItem, DropdownList, Flex, Form, FormGroup, MenuToggle, Modal, ModalBody,
  ModalFooter, ModalHeader, PageSection, Pagination, SearchInput, Tab, Tabs, TabTitleText, TextInput, Title, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import ArrowLeftIcon from "@patternfly/react-icons/dist/esm/icons/arrow-left-icon";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import CopyIcon from "@patternfly/react-icons/dist/esm/icons/copy-icon";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import InfoCircleIcon from "@patternfly/react-icons/dist/esm/icons/info-circle-icon";
import MinusCircleIcon from "@patternfly/react-icons/dist/esm/icons/minus-circle-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import {
  api, can, countCertificates, shortCommit, type Credential, type Project, type Template, type ProjectContent, type WebhookSecret,
  type Webhooks,
} from "../api";
import { PermissionsView } from "../components/Permissions";
import { JobRunsTab } from "./JobRuns";
import { ProjectStatsTab } from "./ProjectStats";
import { CanceledNote, ProjectStatus, SyncProgress } from "../components/ProjectStatus";
import { formatAgo, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { ConfirmModal } from "../components/ConfirmModal";
import { History } from "../components/History";
import { MeContext } from "../me";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { branchLabel, fileUrl, projectState, repoPath, webUrl } from "../projects";
import { useSync } from "./Projects";
import "./project-detail.css";

type TabKey = "details" | "permissions" | "jobs" | "stats";
const REFRESH_MS = 2000;

/** Copies text, and says so for a moment. */
function CopyButton({ text, label }: { text: string; label: string }) {
  const [copied, setCopied] = useState(false);
  return (
    <Tooltip content={copied ? "Copied" : `Copy ${label}`}>
      <Button variant="plain" size="sm" aria-label={`Copy ${label}`} icon={copied ? <CheckIcon /> : <CopyIcon />}
        onClick={() => {
          void navigator.clipboard?.writeText(text).then(() => {
            setCopied(true);
            setTimeout(() => setCopied(false), 1500);
          });
        }} />
    </Tooltip>
  );
}

/** A card: a title with an optional Edit, and rows of term and value. */
function Card({ title, onEdit, children, className = "" }: {
  title: string; onEdit?: () => void; children: React.ReactNode; className?: string;
}) {
  return (
    <section className={`sindri-panel sindri-card ${className}`} aria-label={title}>
      <header className="sindri-card-head">
        <Title headingLevel="h2" size="lg">{title}</Title>
        {onEdit && <Button variant="link" size="sm" icon={<PencilAltIcon />} onClick={onEdit}>Edit</Button>}
      </header>
      <dl className="sindri-card-rows">{children}</dl>
    </section>
  );
}

function Row({ term, children }: { term: string; children: React.ReactNode }) {
  return <><dt>{term}</dt><dd>{children}</dd></>;
}

function OnOff({ on, children }: { on: boolean; children?: React.ReactNode }) {
  return on
    ? <span className="sindri-on"><CheckIcon /> {children ?? "Enabled"}</span>
    : <span className="sindri-off"><MinusCircleIcon /> {children ?? "Disabled"}</span>;
}

function SourceCard({ p, onEdit }: { p: Project; onEdit?: () => void }) {
  const credential = useLoad((s) => (p.credential_id
    ? api.get<Credential>(`/credentials/${p.credential_id}`, s).catch(() => null) : Promise.resolve(null)),
  [p.credential_id]);
  if (p.kind !== "git") {
    return (
      <Card title="Source" onEdit={onEdit}>
        <Row term="Type">Local directory</Row>
        <Row term="Path on the worker">
          <span className="sindri-mono">{p.path}</span>{p.path && <CopyButton text={p.path} label="path" />}
        </Row>
      </Card>
    );
  }
  const web = webUrl(p.url);
  return (
    <Card title="Source control" onEdit={onEdit}>
      <Row term="Repository">
        <span className="sindri-mono sindri-break">{p.url}</span>
        {p.url && <CopyButton text={p.url} label="repository URL" />}
        {web && (
          <Tooltip content="Open the repository">
            <Button component="a" href={web} target="_blank" rel="noopener noreferrer" variant="plain" size="sm"
              aria-label="Open the repository" icon={<ExternalLinkAltIcon />} />
          </Tooltip>
        )}
      </Row>
      <Row term="Type">Git</Row>
      <Row term="Branch">
        {p.branch || p.synced_branch
          ? <span className="sindri-chip sindri-mono">{branchLabel(p)}</span>
          : <span className="sindri-muted">the repository's default branch</span>}
        {!p.branch && p.synced_branch && <span className="sindri-muted sindri-small"> (the repository's default)</span>}
      </Row>
      <Row term="Revision">
        {p.revision ? (
          <>
            <span className="sindri-mono" title={p.revision}>{shortCommit(p.revision).slice(0, 8)}</span>
            <CopyButton text={p.revision} label="commit" />
            {p.content_revision && (
              <span className="sindri-muted sindri-small">
                with requirements <span className="sindri-mono" title={p.content_revision}>{shortCommit(p.content_revision).slice(0, 8)}</span>
              </span>
            )}
          </>
        ) : <span className="sindri-muted">not synced yet</span>}
      </Row>
      <Row term="Source credential">
        {p.credential_id ? (credential.data?.name ?? <span className="sindri-muted">not visible to you</span>)
          : <span className="sindri-muted">none</span>}
      </Row>
      {p.submodules.length > 0 && (
        <Row term="Submodules">
          <ul className="sindri-plain-list">
            {p.submodules.map((sm) => (
              <li key={sm.path}><span className="sindri-mono">{sm.path}</span>{" "}
                <span className="sindri-mono sindri-muted" title={sm.commit}>{shortCommit(sm.commit).slice(0, 8)}</span></li>
            ))}
          </ul>
        </Row>
      )}
    </Card>
  );
}

/** Sindri's sync options. Sync on push is set in the edit form; its secrets are on the Permissions tab. */
function SettingsCard({ p, onEdit }: { p: Project; onEdit?: () => void }) {
  const owners = useOwners();
  const load = (id: string | null) => (s: AbortSignal) => (id
    ? api.get<Credential>(`/credentials/${id}`, s).catch(() => null) : Promise.resolve(null));
  const proxy = useLoad(load(p.proxy_credential_id), [p.proxy_credential_id]);
  const ca = useLoad(load(p.ca_credential_id), [p.ca_credential_id]);
  const owner = owners.ownerLabel(p);
  if (p.kind !== "git") {
    return <Card title="Project settings" onEdit={onEdit}><Row term="Owner">{owner}</Row></Card>;
  }
  return (
    <Card title="Project settings" onEdit={onEdit}>
      <Row term="Owner">{owner}</Row>
      <Row term="Update on launch">
        <OnOff on={p.update_on_launch} />
        {p.update_on_launch && p.update_cache_seconds > 0 &&
          <span className="sindri-muted sindri-small">reuses syncs younger than {p.update_cache_seconds} s</span>}
      </Row>
      <Row term="Branch per template"><OnOff on={p.allow_branch_override}>{p.allow_branch_override ? "Allowed" : "Not allowed"}</OnOff></Row>
      <Row term="Submodules">{p.track_submodules ? "Follow their branch" : "At the pinned commit"}</Row>
      <Row term="Git LFS"><OnOff on={p.lfs} /></Row>
      <Row term="Install requirements"><OnOff on={p.install_requirements} /></Row>
      <Row term="Sync timeout">{p.sync_timeout_seconds ? `${p.sync_timeout_seconds} seconds` : "none"}</Row>
      <Row term="Proxy">
        {p.proxy_credential_id ? (proxy.data ? <span className="sindri-mono">{proxy.data.name}: {proxy.data.url}</span>
          : <span className="sindri-muted">not visible to you</span>) : <span className="sindri-muted">none</span>}
      </Row>
      <Row term="Certificate authorities">
        {p.ca_credential_id ? (ca.data ? `${ca.data.name} (${countCertificates(ca.data.certificates)})`
          : <span className="sindri-muted">not visible to you</span>) : <span className="sindri-muted">the sync EE's</span>}
      </Row>
      <Row term="Sync on push">
        <OnOff on={p.sync_on_push}>{p.sync_on_push ? "On" : "Off"}</OnOff>
        {p.sync_on_push && (p.webhook_secret_count
          ? <Link to="?tab=permissions" className="sindri-small">{p.webhook_secret_count} webhook secret{p.webhook_secret_count === 1 ? "" : "s"}</Link>
          : <Link to="?tab=permissions" className="sindri-small sindri-warning-text">no webhook secret yet: pushes are refused</Link>)}
      </Row>
    </Card>
  );
}

const PER_PAGE = 20;

/** What the last sync of the project's branch found: playbooks, roles and collections. No rescan: content
 * belongs to a sync, so rescanning is syncing. */
function ContentCard({ p }: { p: Project }) {
  const content = useLoad((s) => api.get<ProjectContent>(`/projects/${p.id}/content`, s).catch(() => null),
    [p.id, p.revision, p.synced_at]);
  const [tab, setTab] = useState<"playbooks" | "roles" | "collections">("playbooks");
  const [filter, setFilter] = useState("");
  const [page, setPage] = useState(1);
  useEffect(() => setPage(1), [tab, filter]);
  const c = content.data;
  if (c === undefined) return null; // loading
  const head = (sub: React.ReactNode) => (
    <header className="sindri-card-head sindri-card-head-tall">
      <div>
        <Title headingLevel="h2" size="lg">Automation content</Title>
        <div className="sindri-muted sindri-small">{sub}</div>
      </div>
    </header>
  );
  if (!c) {
    return (
      <section className="sindri-panel sindri-card" aria-label="Automation content">
        {head(p.revision ? "The last sync didn't list its content: sync the project to see its playbooks, roles and collections."
          : "Sync the project to see its playbooks, roles and collections.")}
      </section>
    );
  }
  const q = filter.trim().toLowerCase();
  const hit = (...texts: (string | null)[]) => !q || texts.some((x) => x?.toLowerCase().includes(q));
  const playbooks = c.playbooks.filter((pb) => hit(pb.path, pb.name));
  const items = (tab === "roles" ? c.roles : c.collections).filter((i) => hit(i.name, i.description, i.path));
  const total = tab === "playbooks" ? playbooks.length : items.length;
  const noun = tab === "playbooks" ? "playbook" : tab === "roles" ? "role" : "collection";
  const counted = `${total} ${noun}${total === 1 ? "" : "s"}`;
  const from = (page - 1) * PER_PAGE;
  return (
    <section className="sindri-panel sindri-card" aria-label="Automation content">
      {head(<>From the synced repository · revision <span className="sindri-mono" title={c.revision}>{shortCommit(c.revision).slice(0, 8)}</span>
        {c.content_revision && <>, with requirements <span className="sindri-mono">{shortCommit(c.content_revision).slice(0, 8)}</span></>}
        {" · "}{formatAgo(c.synced_at)}</>)}
      <div className="sindri-card-body">
        <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as typeof tab)} aria-label="Automation content">
          {(["playbooks", "roles", "collections"] as const).map((k) => (
            <Tab key={k} eventKey={k} title={<TabTitleText>{k[0].toUpperCase() + k.slice(1)}{" "}
              <span className="sindri-count-badge">{c[k].length}</span></TabTitleText>} />
          ))}
        </Tabs>
        <Flex className="sindri-content-filter" justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsCenter" }}>
          <SearchInput style={{ maxWidth: "26rem", flex: 1 }} aria-label={`Find a ${noun}`} placeholder={`Find a ${noun}…`}
            value={filter} onChange={(_e, v) => setFilter(v)} onClear={() => setFilter("")} />
          <span className="sindri-muted">{counted}</span>
        </Flex>
        <div className="sindri-panel">
          {tab === "playbooks" ? (
            <Table aria-label="Playbooks" variant="compact">
              <Thead><Tr><Th width={25}>Playbook</Th><Th width={30}>Path</Th><Th>Description</Th><Th screenReaderText="View" /></Tr></Thead>
              <Tbody>
                {playbooks.slice(from, from + PER_PAGE).map((pb) => {
                  const href = fileUrl(p.url, c.revision, pb.path);
                  return (
                    <Tr key={pb.path}>
                      <Td dataLabel="Playbook" className="sindri-mono sindri-strong">
                        <FileIcon className="sindri-file-icon" /> {pb.path.split("/").pop()}
                      </Td>
                      <Td dataLabel="Path" className="sindri-mono">{pb.path}</Td>
                      <Td dataLabel="Description">{pb.name ?? <span className="sindri-muted">–</span>}</Td>
                      <Td dataLabel="View" isActionCell>
                        {href && (
                          <Button component="a" href={href} target="_blank" rel="noopener noreferrer" variant="link"
                            isInline icon={<ExternalLinkAltIcon />} aria-label={`View ${pb.path}`}>View</Button>
                        )}
                      </Td>
                    </Tr>
                  );
                })}
              </Tbody>
            </Table>
          ) : (
            <Table aria-label={tab === "roles" ? "Roles" : "Collections"} variant="compact">
              <Thead><Tr><Th width={25}>Name</Th><Th>Version</Th><Th>Source</Th><Th>Description</Th></Tr></Thead>
              <Tbody>
                {items.slice(from, from + PER_PAGE).map((i) => (
                  <Tr key={`${i.source}:${i.path}`}>
                    <Td dataLabel="Name" className="sindri-mono sindri-strong">
                      {i.name}
                      {tab === "roles" && i.source === "repository" && i.path !== `roles/${i.name}` &&
                        <div className="sindri-muted sindri-small">{i.path}</div>}
                    </Td>
                    <Td dataLabel="Version" className="sindri-mono">{i.version ?? "–"}</Td>
                    <Td dataLabel="Source">{i.source === "repository" ? "repository" : "requirements file"}</Td>
                    <Td dataLabel="Description">{i.description ?? <span className="sindri-muted">–</span>}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )}
          {total === 0 && <p className="sindri-muted sindri-empty-row">{q ? "Nothing matches." : "None in this commit."}</p>}
          <Flex className="sindri-table-foot" justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsCenter" }}>
            <span className="sindri-muted sindri-small">{counted}</span>
            <Pagination itemCount={total} perPage={PER_PAGE} page={page} isCompact onSetPage={(_e, n) => setPage(n)}
              perPageOptions={[]} />
          </Flex>
        </div>
        <div className="sindri-content-note sindri-small">
          <span className="sindri-muted"><InfoCircleIcon /> Content of the last successful sync.</span>
          {/* The other tabs' counts: the open tab's is in the footer above. */}
          {(["playbooks", "roles", "collections"] as const).filter((k) => k !== tab).map((k) => (
            <span key={k}><strong>{k[0].toUpperCase() + k.slice(1)}:</strong> {c[k].length}</span>
          ))}
        </div>
      </div>
    </section>
  );
}

/** A new webhook secret: a name, then the secret, shown once. */
function NewSecretModal({ p, url, onClose, onMade }: {
  p: Project; url: string; onClose: () => void; onMade: () => void;
}) {
  const [name, setName] = useState("");
  const [made, setMade] = useState<WebhookSecret | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/.test(name.trim());
  async function create(e: React.FormEvent) {
    e.preventDefault();
    setError(null);
    setBusy(true);
    try {
      setMade(await api.post<WebhookSecret>(`/projects/${p.id}/webhook-secrets`, { name: name.trim() }));
      onMade();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="secret-title">
      <ModalHeader labelId="secret-title" title={made ? `Webhook secret ${made.name}` : "New webhook secret"}
        description={made ? "Enter it at the git server now: it isn't shown again." : undefined} />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
        {made?.secret ? (
          <dl className="sindri-card-rows sindri-card-rows-flat">
            <Row term="Payload URL"><span className="sindri-mono sindri-break">{url}</span><CopyButton text={url} label="payload URL" /></Row>
            <Row term="Secret"><span className="sindri-mono sindri-break">{made.secret}</span><CopyButton text={made.secret} label="secret" /></Row>
            <Row term="Content type">application/json</Row>
          </dl>
        ) : (
          <Form id="secret-form" onSubmit={(e) => void create(e)}>
            <FormGroup label="Name" fieldId="w-name" isRequired>
              <TextInput id="w-name" value={name} placeholder="e.g. github or gitea-mirror" onChange={(_e, v) => setName(v)}
                validated={name && !valid ? "error" : "default"} />
            </FormGroup>
          </Form>
        )}
      </ModalBody>
      <ModalFooter>
        {made ? <Button onClick={onClose}>Done</Button> : (
          <>
            <Button type="submit" form="secret-form" isLoading={busy} isDisabled={busy || !valid}>Create secret</Button>
            <Button variant="link" onClick={onClose}>Cancel</Button>
          </>
        )}
      </ModalFooter>
    </Modal>
  );
}

/** A webhook secret's new name; the secret stays. */
function RenameSecretModal({ p, secret, onClose, onDone }: {
  p: Project; secret: WebhookSecret; onClose: () => void; onDone: () => void;
}) {
  const [name, setName] = useState(secret.name);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const valid = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/.test(name.trim());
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
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="rename-title">
      <ModalHeader labelId="rename-title" title={`Rename ${secret.name}`} description="The secret itself stays the same." />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} className="pf-v6-u-mb-md" />}
        <Form id="rename-form" onSubmit={(e) => void save(e)}>
          <FormGroup label="Name" fieldId="w-rename" isRequired>
            <TextInput id="w-rename" value={name} onChange={(_e, v) => setName(v)} validated={valid ? "default" : "error"} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="rename-form" isLoading={busy} isDisabled={busy || !valid || name.trim() === secret.name}>Save</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

function SecretMenu({ w, onRemove }: { w: WebhookSecret; onRemove: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="plain" aria-label={`More for ${w.name}`} isExpanded={open}
          onClick={() => setOpen((o) => !o)}><EllipsisHIcon /></MenuToggle>
      )}>
      <DropdownList>
        <DropdownItem isDanger onClick={() => { setOpen(false); onRemove(); }}>Remove secret</DropdownItem>
      </DropdownList>
    </Dropdown>
  );
}

/** Sync on push's secrets: who may start syncs from a git server, so they're with the roles. Several, to
 * rotate without a gap and for mirrors; each shown once, when it's made. Admins make and remove them. */
function WebhookSecrets({ p, onChange }: { p: Project; onChange: () => void }) {
  const hooks = useLoad((s) => api.get<Webhooks>(`/projects/${p.id}/webhook-secrets`, s), [p.id, p.sync_on_push]);
  const [creating, setCreating] = useState(false);
  const [renaming, setRenaming] = useState<WebhookSecret | null>(null);
  const admin = can(p, "admin");
  const h = hooks.data;
  const url = h ? `${window.location.origin}${h.path}` : "";
  const [removing, setRemoving] = useState<WebhookSecret | null>(null);
  return (
    <section className="sindri-panel sindri-card sindri-webhooks" aria-label="Webhook secrets">
      <header className="sindri-card-head sindri-card-head-tall">
        <div>
          <Title headingLevel="h2" size="lg">Webhook secrets</Title>
          <div className="sindri-muted sindri-small">
            For sync on push: a git server that signs its push webhooks with one of these may start syncs of this
            project. Several are allowed, to replace one without a gap and for mirrors.
          </div>
        </div>
        {admin && h && <Button icon={<PlusIcon />} onClick={() => setCreating(true)}>New secret</Button>}
      </header>
      <div className="sindri-card-body">
        {hooks.error && <Alert variant="danger" isInline isPlain title={hooks.error} />}
        {h && !h.sync_on_push && (
          <Alert variant="info" isInline isPlain className="pf-v6-u-mb-sm"
            title="Sync on push is off: pushes are refused. Turn it on with Edit project." />
        )}
        {h && (
          <dl className="sindri-card-rows sindri-card-rows-flat">
            <Row term="Payload URL"><span className="sindri-mono sindri-break">{url}</span><CopyButton text={url} label="payload URL" /></Row>
            <Row term="Content type">application/json</Row>
          </dl>
        )}
        {h && (h.secrets.length ? (
          <div className="sindri-panel">
            <Table aria-label="Webhook secrets" variant="compact">
              <Thead><Tr><Th>Name</Th><Th modifier="nowrap">Made by</Th><Th>Made</Th><Th modifier="nowrap">Last used</Th><Th modifier="fitContent" className="sindri-row-action">Actions</Th></Tr></Thead>
              <Tbody>
                {h.secrets.map((w) => (
                  <Tr key={w.id}>
                    <Td dataLabel="Name" className="sindri-mono sindri-strong">{w.name}</Td>
                    <Td dataLabel="Made by">{w.created_by ?? <span className="sindri-muted">–</span>}</Td>
                    <Td dataLabel="Made"><Tooltip content={formatTime(w.created_at)}><span tabIndex={0}>{formatAgo(w.created_at)}</span></Tooltip></Td>
                    <Td dataLabel="Last used">
                      {w.last_used_at ? <Tooltip content={formatTime(w.last_used_at)}><span tabIndex={0}>{formatAgo(w.last_used_at)}</span></Tooltip>
                        : <span className="sindri-muted">never</span>}
                    </Td>
                    <Td dataLabel="Actions" className="sindri-row-action">
                      {admin ? (
                        <Flex gap={{ default: "gapXs" }} flexWrap={{ default: "nowrap" }}>
                          <Tooltip content="Rename">
                            <Button variant="plain" aria-label={`Rename ${w.name}`} icon={<PencilAltIcon />}
                              onClick={() => setRenaming(w)} />
                          </Tooltip>
                          <SecretMenu w={w} onRemove={() => setRemoving(w)} />
                        </Flex>
                      ) : <span className="sindri-muted">–</span>}
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        ) : <p className="sindri-muted">No webhook secrets yet{h.sync_on_push ? ": pushes are refused until one is made." : "."}</p>)}
        {!admin && <p className="sindri-muted sindri-small pf-v6-u-mt-sm">Admins of the project make and remove webhook secrets.</p>}
      </div>
      {renaming && (
        <RenameSecretModal p={p} secret={renaming} onClose={() => setRenaming(null)}
          onDone={() => { setRenaming(null); hooks.reload(); }} />
      )}
      {creating && (
        <NewSecretModal p={p} url={url} onClose={() => setCreating(false)}
          onMade={() => { hooks.reload(); onChange(); }} />
      )}
      {removing && (
        <ConfirmModal title={`Remove the webhook secret ${removing.name}?`} confirm="Remove secret"
          action={() => api.delete(`/projects/${p.id}/webhook-secrets/${removing.id}`)} onClose={() => setRemoving(null)}
          onDone={() => { setRemoving(null); hooks.reload(); onChange(); }}>
          Pushes signed with it are refused from now on. Update the webhook at the git server first if it still uses
          this secret{h && h.secrets.length === 1 && h.sync_on_push ? <>; it's the only one, so <strong>sync on push stops
          working</strong> until a new secret is made</> : ""}.
        </ConfirmModal>
      )}
    </section>
  );
}

/** Deleting a project: refused while templates use it, so those are listed and Delete waits for them to go. */
function DeleteProjectModal({ p, onClose, onDone }: { p: Project; onClose: () => void; onDone: () => void }) {
  const templates = useLoad((s) => api.get<Template[]>(`/templates?project=${p.id}`, s), [p.id]);
  const using = templates.data ?? [];
  return (
    <ConfirmModal title={`Delete project ${p.name}?`} confirm="Delete project" disabled={!templates.data || using.length > 0}
      action={() => api.delete(`/projects/${p.id}`)} onClose={onClose} onDone={onDone}>
      {templates.error && <Alert variant="danger" isInline isPlain title={templates.error} />}
      {using.length > 0 ? (
        <>
          <p>{using.length === 1 ? "A template uses" : `${using.length} templates use`} this project. Point
            {using.length === 1 ? " it" : " them"} at another project or delete {using.length === 1 ? "it" : "them"} first:</p>
          <ul className="sindri-confirm-list">
            {using.map((t) => <li key={t.id}><Link to={`/templates?q=${encodeURIComponent(t.name)}`}>{t.name}</Link></li>)}
          </ul>
        </>
      ) : (
        <p>Its settings, roles and webhook secrets go{p.kind === "git" ? ", and workers drop its clone" : ""}. Its syncs and job runs are kept.</p>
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
  const tab = (["details", "permissions", "jobs", "stats"].includes(params.get("tab") ?? "") ? params.get("tab") : "details") as TabKey;
  const project = useLoad((s) => api.get<Project>(`/projects/${id}`, s), [id]);
  const [menu, setMenu] = useState(false);
  const { sync, error: syncError } = useSync(project.reload);
  const p = project.data;
  const state = p ? projectState(p) : null;
  useEffect(() => {
    if (state !== "syncing") return;
    const t = setInterval(project.reload, REFRESH_MS);
    return () => clearInterval(t);
  }, [state, project.reload]);

  const [deleting, setDeleting] = useState(false);
  const setTab = (k: TabKey) => setParams(k === "details" ? {} : { tab: k }, { replace: true });
  const edit = p && can(p, "edit") ? () => navigate(`/projects/${p.id}/edit`) : undefined;
  // The audit log page is for system and organization admins; everyone who sees the project, its history here.
  const me = useContext(MeContext);
  const { orgs } = useOrg();
  const mayAudit = !!p && (!!me?.is_admin || can(orgs.find((o) => o.id === p.organization_id), "admin"));
  const auditLink = p && mayAudit
    ? `/audit?${new URLSearchParams({ object: p.id, object_name: p.name, range: "all" })}` : null;

  return (
    <>
      <PageSection className="sindri-project-detail-head">
        <Link to="/projects" className="sindri-back"><ArrowLeftIcon /> Projects</Link>
        {(project.error || syncError) && (
          <Alert variant="danger" isInline title={project.error ?? syncError} className="pf-v6-u-my-sm" />
        )}
        {notice && <Alert variant="warning" isInline title={notice} className="pf-v6-u-my-sm" />}
        {p && (
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
            <div className="sindri-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <Title headingLevel="h1">{p.name}</Title>
                {p.sync_job_id ? <Link to={`/jobs/${p.sync_job_id}`} className="sindri-project-status-link"><ProjectStatus p={p} badge /></Link>
                  : <ProjectStatus p={p} badge />}
              </Flex>
              {p.description && <p className="sindri-project-description">{p.description}</p>}
              <div className="sindri-muted sindri-project-path">
                {owners.ownerLabel(p)} / <span>{p.kind === "git" ? repoPath(p.url) : p.path}</span>
              </div>
              {state === "failed" && p.sync_error && (
                <div className="sindri-project-error">{p.sync_error} · <Link to={`/jobs/${p.sync_job_id}`}>see the sync</Link></div>
              )}
            </div>
            <div className="sindri-project-actions">
              <Flex gap={{ default: "gapSm" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                {p.kind === "git" && can(p, "use") && (
                  <Button variant="secondary" icon={<SyncIcon />} isDisabled={state === "syncing"} onClick={() => void sync(p)}>
                    {state === "syncing" ? "Syncing" : "Sync project"}
                  </Button>
                )}
                {edit && <Button icon={<PencilAltIcon />} onClick={edit}>Edit project</Button>}
                {/* Only what's rare and can't be undone; the tabs are the navigation. In a menu, it's a step away. */}
                {can(p, "edit") && (
                  <Dropdown isOpen={menu} onOpenChange={setMenu} popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle ref={ref} variant="plain" className="sindri-kebab" aria-label="More actions" isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}><EllipsisHIcon /></MenuToggle>
                    )}>
                    <DropdownList>
                      <DropdownItem isDanger onClick={() => { setMenu(false); setDeleting(true); }}>Delete project</DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
              {p.kind === "git" && (
                <div className="sindri-muted sindri-project-last">
                  {p.synced_at ? <>Last synced <Tooltip content={formatTime(p.synced_at)}><span tabIndex={0}>{formatAgo(p.synced_at)}</span></Tooltip></>
                    : "Not synced yet"}
                  {p.revision && <> · <span className="sindri-mono">{branchLabel(p)} @ {shortCommit(p.revision).slice(0, 8)}</span></>}
                </div>
              )}
              {state === "syncing" && <SyncProgress p={p} />}
              <CanceledNote p={p} />
            </div>
          </Flex>
        )}
        {p && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setTab(k as TabKey)} aria-label="Project" className="sindri-project-tabs">
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Job runs</TabTitleText>} />
            <Tab eventKey="stats" title={<TabTitleText>Statistics</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      {p && (
        <PageSection isFilled>
          {tab === "details" && (
            <>
              <div className="sindri-card-grid">
                <SourceCard p={p} onEdit={edit} />
                <SettingsCard p={p} onEdit={edit} />
              </div>
              {p.kind === "git" && <ContentCard p={p} />}
              <History title="Recent changes" owner="project" path={`/projects/${p.id}/history`} auditLink={auditLink}
                note="All changes, syncs and access changes are recorded in the audit log." />
            </>
          )}
          {tab === "permissions" && <>
            <PermissionsView
              organizationName={owners.organizations.find((o) => o.id === p.organization_id)?.name}
              scope={{ type: "project", id: p.id, name: p.name, organizationId: p.organization_id, canAdmin: can(p, "admin") }}>
              {p.kind === "git" && <WebhookSecrets p={p} onChange={project.reload} />}
            </PermissionsView>
            {/* Full width below the access and roles, so an entry's details fit beside the list. */}
            <History title="Recent access changes" owner="project" path={`/projects/${p.id}/history?access=true`}
              auditLink={auditLink} note="All permission changes are recorded in the audit log." />
          </>}
          {tab === "jobs" && <JobRunsTab p={p} />}
          {tab === "stats" && <ProjectStatsTab p={p} />}
        </PageSection>
      )}
      {deleting && p && <DeleteProjectModal p={p} onClose={() => setDeleting(false)} onDone={() => navigate("/projects")} />}
    </>
  );
}
