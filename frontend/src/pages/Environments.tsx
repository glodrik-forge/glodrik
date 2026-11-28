// Execution environments (docs: design/execution-environments.md): the images jobs run in, owned like credentials;
// the list with its form, and an environment's page with what a worker's inspection found.
import { useEffect, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, EmptyState, EmptyStateBody, Flex, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption,
  HelperText, HelperTextItem, Label, Modal, ModalBody, ModalFooter, ModalHeader, PageSection, Tab, Tabs, TabTitleText,
  TextArea, TextInput, Title, Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import SyncIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import {
  api, can, usableBy, PULL_POLICIES, type Credential, type EnvironmentUse, type EnvironmentWorker, type ExecutionEnvironment,
  type PullPolicy,
} from "../api";
import { AccessModal } from "../components/Access";
import { ConfirmModal } from "../components/ConfirmModal";
import { RowActions } from "../components/RowActions";
import { Card, Row } from "../components/DetailCard";
import { useBreadcrumb } from "../breadcrumb";
import { History, useAuditLink } from "../components/History";
import "./project-detail.css";
import { formatAgo, formatTime } from "../components/format";
import { OwnerSelect, ownerFields, ownerTeam, ownerValue } from "../components/OwnerSelect";
import { PermissionsView } from "../components/Permissions";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useOwners, type Owners } from "../owners";
import { KindTitle } from "../components/KindTitle";

const PULL_HELP: Record<PullPolicy, string> = {
  missing: "Workers pull it the first time they need it, and when an inspection is asked for.",
  always: "Workers pull it before every job: a moving tag such as latest is always current.",
  never: "Never pulled: it must be on every worker that runs playbooks already.",
};
/** An image reference as podman takes it (the API checks it the same way). */
const IMAGE = /^[a-z0-9]([a-z0-9._-]*[a-z0-9])?(:[0-9]{1,5})?(\/[a-z0-9]([a-z0-9._/-]*[a-z0-9])?)*(:[A-Za-z0-9_][A-Za-z0-9_.-]{0,127})?(@sha256:[0-9a-f]{64})?$/;
const NAME = /^[A-Za-z0-9][A-Za-z0-9_.-]{0,62}$/;
const POLL_MS = 3000;

/** The registry an image comes from, as podman reads it. */
export function registryOf(image: string): string {
  const [first, ...rest] = image.split("/");
  return rest.length && (first.includes(".") || first.includes(":") || first === "localhost") ? first : "docker.io";
}
const hostOf = (url: string | null) => (url ?? "").replace(/^https:\/\//, "").replace(/\/$/, "");

/** How the latest inspection went, as a label. */
export function InspectionLabel({ ee }: { ee: ExecutionEnvironment }) {
  if (ee.inspection_status === "pending" || ee.inspection_status === "running") {
    return <Label color="blue" isCompact icon={<SyncIcon />}>Inspecting</Label>;
  }
  if (ee.inspection_status === "failed") {
    return <Tooltip content={ee.inspection_error ?? "failed"}><Label color="red" isCompact tabIndex={0}>Inspection failed</Label></Tooltip>;
  }
  if (ee.missing.length) {
    return <Tooltip content={`Jobs need ${ee.missing.join(", ")}`}><Label color="orange" isCompact tabIndex={0}>Lacks {ee.missing.join(", ")}</Label></Tooltip>;
  }
  return ee.inspection ? <Label color="green" isCompact>Ready</Label> : <span className="glodrik-muted">–</span>;
}

/** The label for an environment in a select: its name, ansible-core and owner. */
export function environmentLabel(ee: ExecutionEnvironment, owners: Owners): string {
  const core = ee.inspection?.ansible_core ? `ansible-core ${ee.inspection.ansible_core}, ` : "";
  return `${ee.name} (${core}${owners.ownerLabel(ee)})`;
}

function EnvironmentModal({ ee, owners, onClose, onDone }: {
  ee?: ExecutionEnvironment; owners: Owners; onClose: () => void; onDone: (saved: ExecutionEnvironment) => void;
}) {
  const [owner, setOwner] = useState(ee ? ownerValue(ee) : "");
  const [form, setForm] = useState({
    name: ee?.name ?? "", description: ee?.description ?? "", image: ee?.image ?? "",
    pull: (ee?.pull ?? "missing") as PullPolicy, registry: ee?.registry_credential_id ?? "",
  });
  const organizationId = owner ? (owner.startsWith("org:") ? owner.slice(4) : owners.team(owner.slice(5))?.organization_id) : ee?.organization_id;
  const creds = useLoad((s) => (organizationId ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const registries = (creds.data ?? []).filter((c) => c.kind === "registry" && ((can(c, "use") && usableBy(c, ownerTeam(owner))) || c.id === ee?.registry_credential_id));
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const image = form.image.trim();
  const imageOk = IMAGE.test(image);
  const registry = registries.find((c) => c.id === form.registry);
  const registryMismatch = registry && imageOk && hostOf(registry.url) !== registryOf(image);
  const valid = NAME.test(form.name.trim()) && owner && imageOk && !registryMismatch;
  const set = (k: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [k]: v }));

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), description: form.description.trim(), image, pull: form.pull,
      registry_credential_id: form.registry || null, ...ownerFields(owner),
    };
    setBusy(true);
    setError(null);
    try {
      if (ee && body.organization_id) delete body.organization_id;
      const saved = ee ? await api.patch<ExecutionEnvironment>(`/execution-environments/${ee.id}`, body)
        : await api.post<ExecutionEnvironment>("/execution-environments", body);
      onDone(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="ee-title">
      <ModalHeader title={ee ? `Edit ${ee.name}` : "New execution environment"} labelId="ee-title" />
      <ModalBody>
        <Form id="ee-form" onSubmit={save}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Name" isRequired fieldId="ee-name">
            <TextInput id="ee-name" value={form.name} onChange={set("name")} isRequired maxLength={63} autoFocus
              validated={form.name && !NAME.test(form.name.trim()) ? "error" : "default"} />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="ee-owner">
            <OwnerSelect id="ee-owner" owners={owners} value={owner} onChange={setOwner} />
          </FormGroup>
          <FormGroup label="Image" isRequired fieldId="ee-image">
            <TextInput id="ee-image" value={form.image} onChange={set("image")} isRequired className="glodrik-mono"
              placeholder="quay.io/ansible/awx-ee:24.6.1" validated={form.image && !imageOk ? "error" : "default"} />
            <FormHelperText><HelperText><HelperTextItem>
              As podman pulls it: registry, path and tag (or @sha256: digest). It needs ansible-runner, ssh and setsid, as
              AAP's execution environments have.
            </HelperTextItem></HelperText></FormHelperText>
          </FormGroup>
          <FormGroup label="Pull" fieldId="ee-pull">
            <FormSelect id="ee-pull" value={form.pull} onChange={set("pull")}>
              {Object.entries(PULL_POLICIES).map(([k, label]) => <FormSelectOption key={k} value={k} label={label} />)}
            </FormSelect>
            <FormHelperText><HelperText><HelperTextItem>{PULL_HELP[form.pull]}</HelperTextItem></HelperText></FormHelperText>
          </FormGroup>
          <FormGroup label="Registry credential" fieldId="ee-registry">
            <FormSelect id="ee-registry" value={form.registry} onChange={set("registry")} isDisabled={!organizationId}>
              <FormSelectOption value="" label="None: a public image" />
              {registries.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name}: ${hostOf(c.url)} (${owners.ownerLabel(c)})`} />)}
            </FormSelect>
            <FormHelperText><HelperText><HelperTextItem variant={registryMismatch ? "error" : "default"}>
              {registryMismatch ? `${registry!.name} logs in to ${hostOf(registry!.url)}; the image comes from ${registryOf(image)}.`
                : "The login for a private registry: workers pull with it, the EE never sees it."}
            </HelperTextItem></HelperText></FormHelperText>
          </FormGroup>
          <FormGroup label="Description" fieldId="ee-description">
            <TextArea id="ee-description" value={form.description} onChange={set("description")} rows={2}
              resizeOrientation="vertical" placeholder="What it's for, e.g. RHEL 8 targets" />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="ee-form" isDisabled={!valid || busy} isLoading={busy}>{ee ? "Save" : "Create"}</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function EnvironmentsPage() {
  const { current: org } = useOrg();
  const owners = useOwners();
  const navigate = useNavigate();
  const ees = useLoad((s) => (org ? api.get<ExecutionEnvironment[]>(`/execution-environments?organization=${org.id}`, s)
    : Promise.resolve([])), [org?.id]);
  const paging = usePaging(ees.data ?? []);
  const [editing, setEditing] = useState<ExecutionEnvironment | "new" | null>(null);
  const [access, setAccess] = useState<ExecutionEnvironment | null>(null);
  const [deleting, setDeleting] = useState<ExecutionEnvironment | null>(null);
  const mayCreate = owners.teams.some((t) => can(t, "edit")) || owners.organizations.some((o) => can(o, "edit"));
  const inspecting = (ees.data ?? []).some((e) => e.inspection_status === "pending" || e.inspection_status === "running");
  useEffect(() => {
    if (!inspecting) return;
    const timer = setInterval(ees.reload, POLL_MS);
    return () => clearInterval(timer);
  }, [inspecting, ees.reload]);

  return (
    <>
      <PageSection>
        <Flex justifyContent={{ default: "justifyContentSpaceBetween" }}>
          <Title headingLevel="h1">Execution environments</Title>
          {mayCreate && <Button onClick={() => setEditing("new")}>New execution environment</Button>}
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {ees.error && <Alert variant="danger" isInline title={ees.error} />}
        {ees.data && !ees.data.length ? (
          <EmptyState titleText="No execution environments yet" headingLevel="h2">
            <EmptyStateBody>
              Templates, inventory sources and test runs run in an execution environment: an image with Ansible,
              ansible-runner and the collections the playbooks need. Workers pull it, and inspect what's in it.
            </EmptyStateBody>
          </EmptyState>
        ) : (
          <div className="glodrik-panel">
            <Table aria-label="Execution environments" variant="compact">
              <Thead><Tr><Th>Name</Th><Th>Image</Th><Th>ansible-core</Th><Th>Owner</Th><Th>Pull</Th><Th>State</Th><Th screenReaderText="Actions" /></Tr></Thead>
              <Tbody>
                {paging.shown.map((e) => (
                  <Tr key={e.id}>
                    <Td dataLabel="Name"><Link to={`/environments/${e.id}`}>{e.name}</Link></Td>
                    <Td dataLabel="Image" className="glodrik-mono">{e.image}</Td>
                    <Td dataLabel="ansible-core">{e.inspection?.ansible_core ?? "–"}</Td>
                    <Td dataLabel="Owner">{owners.ownerLabel(e)}</Td>
                    <Td dataLabel="Pull">{PULL_POLICIES[e.pull]}</Td>
                    <Td dataLabel="State"><InspectionLabel ee={e} /></Td>
                    <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                      <RowActions name={e.name} edit={can(e, "edit") && (() => setEditing(e))}
                        remove={can(e, "edit") && (() => setDeleting(e))}
                        more={[{ label: "Access", onClick: () => setAccess(e) }]} />
                    </Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          </div>
        )}
        {!!ees.data?.length && <TableFooter {...paging.footer} />}
      </PageSection>
      {editing && (
        <EnvironmentModal ee={editing === "new" ? undefined : editing} owners={owners} onClose={() => setEditing(null)}
          onDone={(saved) => (editing === "new" ? navigate(`/environments/${saved.id}`) : ees.reload())} />
      )}
      {deleting && (
        <ConfirmModal title={`Delete execution environment ${deleting.name}?`} confirm="Delete execution environment"
          action={() => api.delete(`/execution-environments/${deleting.id}`)} onClose={() => setDeleting(null)}
          onDone={() => { setDeleting(null); ees.reload(); }}>
          Workers keep the image. While templates or inventory sources use it, it can't be deleted; past jobs keep
          their image.
        </ConfirmModal>
      )}
      {access && (
        <AccessModal onClose={() => setAccess(null)}
          scopeNames={{ ...Object.fromEntries(owners.organizations.map((o) => [o.id, o.name])),
            ...Object.fromEntries(owners.teams.map((t) => [t.id, t.name])) }}
          scope={{ type: "execution_environment", id: access.id, name: access.name, organizationId: access.organization_id, ownerTeam: access.team_id,
            canAdmin: can(access, "admin") }} />
      )}
    </>
  );
}

const TABS = ["details", "permissions"] as const;
type TabKey = (typeof TABS)[number];
const none = <span className="glodrik-muted">–</span>;

export function EnvironmentPage() {
  const { id = "" } = useParams();
  const owners = useOwners();
  const navigate = useNavigate();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = params.get("tab") === "permissions" ? "permissions" : "details";
  const env = useLoad((s) => api.get<ExecutionEnvironment>(`/execution-environments/${id}`, s), [id]);
  const workers = useLoad((s) => api.get<EnvironmentWorker[]>(`/execution-environments/${id}/workers`, s), [id]);
  const usage = useLoad((s) => api.get<EnvironmentUse[]>(`/execution-environments/${id}/usage`, s), [id]);
  const e = env.data;
  useBreadcrumb([{ label: e?.name ?? "…" }]);
  const auditLink = useAuditLink(e);
  const creds = useLoad((s) => (e?.registry_credential_id ? api.get<Credential>(`/credentials/${e.registry_credential_id}`, s)
    .catch(() => null) : Promise.resolve(null)), [e?.registry_credential_id]);
  const [editing, setEditing] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const inspecting = e?.inspection_status === "pending" || e?.inspection_status === "running";
  useEffect(() => {
    if (!inspecting) return;
    const timer = setInterval(() => { env.reload(); workers.reload(); }, POLL_MS);
    return () => clearInterval(timer);
  }, [inspecting, env.reload, workers.reload]); // eslint-disable-line react-hooks/exhaustive-deps

  async function inspect() {
    setError(null);
    try {
      await api.post(`/execution-environments/${id}/inspect`, {});
      env.reload();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  const ins = e?.inspection;
  const edit = e && can(e, "edit") ? () => setEditing(true) : undefined;

  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {(env.error || error) && <Alert variant="danger" isInline title={env.error ?? error} className="pf-v6-u-my-sm" />}
        {e && (
          <Flex justifyContent={{ default: "justifyContentSpaceBetween" }} alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }} gap={{ default: "gapMd" }}>
            <div className="glodrik-project-title">
              <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }}>
                <KindTitle kind="execution_environment">{e.name}</KindTitle>
                <InspectionLabel ee={e} />
              </Flex>
              {e.description && <p className="glodrik-project-description">{e.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                {owners.ownerLabel(e)}{" / "}<span className="glodrik-mono">{e.image}</span>
              </div>
            </div>
            <div className="glodrik-project-actions">
              <Flex gap={{ default: "gapSm" }} justifyContent={{ default: "justifyContentFlexEnd" }}>
                {can(e, "use") && <Button icon={<SyncIcon />} onClick={inspect} isDisabled={inspecting}>Inspect</Button>}
                {edit && <Button variant="secondary" icon={<PencilAltIcon />} onClick={edit}>Edit</Button>}
                {can(e, "edit") && <Button variant="link" isDanger onClick={() => setDeleting(true)}>Delete</Button>}
              </Flex>
              <div className="glodrik-muted glodrik-project-last">
                {e.inspected_at ? (
                  <>Inspected <Tooltip content={formatTime(e.inspected_at)}><span tabIndex={0}>{formatAgo(e.inspected_at)}</span></Tooltip>
                    {e.inspection_worker && <> on {e.inspection_worker}</>}</>
                ) : inspecting ? "A worker inspects it at its next heartbeat" : "Not inspected yet"}
              </div>
            </div>
          </Flex>
        )}
        {e && (
          <Tabs activeKey={tab} onSelect={(_e, k) => setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })}
            aria-label="Execution environment" className="glodrik-project-tabs">
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      {e && tab === "details" && (
        <PageSection isFilled>
          {e.inspection_status === "failed" && (
            <Alert variant="danger" isInline title="The last inspection failed" className="pf-v6-u-mb-md">{e.inspection_error}</Alert>
          )}
          {e.missing.length > 0 && (
            <Alert variant="warning" isInline title={`Jobs can't run in it: it lacks ${e.missing.join(", ")}`} className="pf-v6-u-mb-md">
              Playbook jobs need ansible-core, ansible-runner, ssh and setsid (and sshpass for password logins).
            </Alert>
          )}
          <div className="glodrik-card-grid">
            <Card title="Image" onEdit={edit}>
              <Row term="Image"><span className="glodrik-mono">{e.image}</span></Row>
              <Row term="Pull">{PULL_POLICIES[e.pull]} <span className="glodrik-muted glodrik-small">{PULL_HELP[e.pull]}</span></Row>
              <Row term="Registry">{e.registry_credential_id
                ? <>{creds.data?.name ?? "a credential not visible to you"} <span className="glodrik-muted glodrik-small">{registryOf(e.image)}</span></>
                : <span className="glodrik-muted">public ({registryOf(e.image)})</span>}</Row>
              <Row term="Digest">{ins?.digest ? <span className="glodrik-mono glodrik-small">{ins.digest}</span> : none}</Row>
            </Card>
            <Card title="Inside">
              <Row term="ansible-core">{ins?.ansible_core ?? none}</Row>
              <Row term="Python">{ins?.python ?? none}</Row>
              <Row term="ansible-runner">{ins?.ansible_runner ?? none}</Row>
              <Row term="System">{ins?.os ?? none}</Row>
              <Row term="Tools">
                {ins ? (
                  <span className="glodrik-tags">
                    {Object.entries(ins.tools).map(([tool, there]) => (
                      <Label key={tool} isCompact color={there ? "green" : tool === "sshpass" || tool === "git" ? "grey" : "red"}>
                        {tool}{there ? "" : " missing"}
                      </Label>
                    ))}
                  </span>
                ) : none}
              </Row>
            </Card>
            <Card title="Workers" after={workers.data && workers.data.length > 0 && (
              <Table aria-label="Workers" variant="compact">
                <Thead><Tr><Th>Worker</Th><Th>Image</Th><Th>Digest</Th></Tr></Thead>
                <Tbody>
                  {workers.data.map((w) => (
                    <Tr key={w.name}>
                      <Td dataLabel="Worker">{w.name}{w.state !== "online" && <span className="glodrik-muted"> ({w.state})</span>}</Td>
                      <Td dataLabel="Image">{w.has_image ? <Label color="green" isCompact>there</Label>
                        : <Label color={e.pull === "never" ? "red" : "grey"} isCompact>{e.pull === "never" ? "missing" : "pulled when needed"}</Label>}</Td>
                      <Td dataLabel="Digest" className="glodrik-mono glodrik-small">
                        {w.digest ? (ins?.digest && w.digest !== ins.digest ? <Tooltip content="Another digest than the inspected one">
                          <span tabIndex={0}>{w.digest.slice(0, 19)}… (other)</span></Tooltip> : `${w.digest.slice(0, 19)}…`) : "–"}
                      </Td>
                    </Tr>
                  ))}
                </Tbody>
              </Table>
            )}>
              <Row term="Have it">{workers.data ? `${workers.data.filter((w) => w.has_image).length} of ${workers.data.length} running playbooks` : "…"}</Row>
            </Card>
            <Card title="Used by">
              {usage.data && !usage.data.length && <Row term="Nothing"><span className="glodrik-muted">no template or inventory source you can see</span></Row>}
              {(usage.data ?? []).map((u) => (
                <Row key={u.id} term={u.kind === "template" ? "Template" : "Inventory source"}>
                  <Link to={u.kind === "template" ? `/templates/${u.id}` : `/inventories/${u.inventory_id}?tab=sources`}>{u.name}</Link>
                </Row>
              ))}
            </Card>
          </div>
          {ins && ins.collections.length > 0 && (
            <div className="glodrik-panel pf-v6-u-mt-md">
              <Table aria-label="Collections" variant="compact">
                <Thead><Tr><Th>Collection</Th><Th>Version</Th></Tr></Thead>
                <Tbody>
                  {ins.collections.map((c) => (
                    <Tr key={c.name}><Td dataLabel="Collection" className="glodrik-mono">{c.name}</Td><Td dataLabel="Version">{c.version ?? "–"}</Td></Tr>
                  ))}
                </Tbody>
              </Table>
            </div>
          )}
          <History title="Recent changes" owner="execution_environment" path={`/execution-environments/${e.id}/history`}
            auditLink={auditLink} />
        </PageSection>
      )}
      {e && tab === "permissions" && (
        <PageSection isFilled>
          <PermissionsView organizationName={owners.organizations.find((o) => o.id === e.organization_id)?.name}
            scope={{ type: "execution_environment", id: e.id, name: e.name, organizationId: e.organization_id, ownerTeam: e.team_id,
              canAdmin: can(e, "admin") }} />
          <History title="Recent changes" owner="execution_environment"
            path={`/execution-environments/${e.id}/history?topic=access`} auditLink={auditLink} />
        </PageSection>
      )}
      {editing && e && <EnvironmentModal ee={e} owners={owners} onClose={() => setEditing(false)} onDone={() => { env.reload(); workers.reload(); }} />}
      {deleting && e && (
        <ConfirmModal title={`Delete execution environment ${e.name}?`} confirm="Delete execution environment"
          action={() => api.delete(`/execution-environments/${e.id}`)} onClose={() => setDeleting(false)}
          onDone={() => navigate("/environments")}>
          Workers keep the image. While templates or inventory sources use it, it can't be deleted.
        </ConfirmModal>
      )}
    </>
  );
}
