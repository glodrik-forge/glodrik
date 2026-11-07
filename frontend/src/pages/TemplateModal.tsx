import { useState } from "react";
import {
  Alert, Button, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption, Grid, GridItem, HelperText,
  HelperTextItem, Modal, ModalBody, ModalFooter, ModalHeader, TextArea, TextInput,
} from "@patternfly/react-core";
import { api, can, type Folder, type Named, type Project, type Template, type TemplateInput } from "../api";
import { useLoad } from "../components/useLoad";
import type { Owners } from "../owners";
import { LocationSelect, type Location } from "./FolderModals";

const DEFAULT_EE = "quay.io/ansible/awx-ee:latest";

function Helper({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** Create a template (at location) or edit one. Projects and inventories come from the team's organization. */
export function TemplateModal({ template, location, folders, owners, onClose, onDone }: {
  template?: Template; location?: Location | null; folders: Folder[]; owners: Owners; onClose: () => void;
  onDone: () => void;
}) {
  const [place, setPlace] = useState<Location | null>(
    template ? { team_id: template.team_id, folder_id: template.folder_id } : location ?? null);
  const organizationId = owners.team(place?.team_id)?.organization_id;
  const projects = useLoad((s) => organizationId
    ? api.get<Project[]>(`/projects?organization=${organizationId}`, s) : Promise.resolve([]), [organizationId]);
  const inventories = useLoad((s) => organizationId
    ? api.get<Named[]>(`/inventories?organization=${organizationId}`, s) : Promise.resolve([]), [organizationId]);
  const [form, setForm] = useState({
    name: template?.name ?? "",
    project_id: template?.project_id ?? "",
    playbook: template?.playbook ?? "",
    inventory_id: template?.inventory_id ?? "",
    ee_image: template?.ee_image ?? DEFAULT_EE,
    limit: template?.limit ?? "",
    delegate_hosts: (template?.delegate_hosts ?? []).join(", "),
    extra_vars: template && Object.keys(template.extra_vars).length ? JSON.stringify(template.extra_vars, null, 2) : "",
  });
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const project = projects.data?.find((p) => p.id === form.project_id);
  // A synced git project offers its playbooks; a local one takes a path.
  const playbooks = project?.kind === "git" && project.revision ? project.playbooks : null;

  let extraVars: Record<string, unknown> | null = {};
  try {
    const parsed = form.extra_vars.trim() ? JSON.parse(form.extra_vars) : {};
    extraVars = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    extraVars = null;
  }
  const valid = place && form.name.trim() && form.project_id && form.inventory_id && form.playbook.trim()
    && form.ee_image.trim() && extraVars !== null;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: TemplateInput = {
      name: form.name.trim(), team_id: place!.team_id, folder_id: place!.folder_id, project_id: form.project_id, playbook: form.playbook.trim(),
      inventory_id: form.inventory_id, ee_image: form.ee_image.trim(), limit: form.limit.trim() || null,
      delegate_hosts: form.delegate_hosts.split(/[\s,]+/).filter(Boolean), extra_vars: extraVars!,
    };
    setBusy(true);
    setError(null);
    try {
      if (template) await api.patch(`/templates/${template.id}`, body);
      else await api.post("/templates", body);
      onDone();
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const loadError = projects.error ?? inventories.error;
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="template-title">
      <ModalHeader title={template ? `Edit ${template.name}` : "New template"} labelId="template-title" />
      <ModalBody>
        <Form id="template-form" onSubmit={save}>
          {(error || loadError) && <Alert variant="danger" isInline isPlain title={error ?? loadError} />}
          <Grid hasGutter md={6}>
            <GridItem>
              <FormGroup label="Name" isRequired fieldId="t-name">
                <TextInput id="t-name" value={form.name} onChange={set("name")} isRequired autoFocus maxLength={127} />
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Team and folder" isRequired fieldId="t-folder">
                <LocationSelect id="t-folder" folders={folders} owners={owners} value={place}
                  organizationId={template ? owners.team(template.team_id)?.organization_id : undefined}
                  onChange={(v) => {
                    // Another organization has other projects and inventories.
                    if (owners.team(v.team_id)?.organization_id !== organizationId) {
                      setForm((f) => ({ ...f, project_id: "", inventory_id: "" }));
                    }
                    setPlace(v);
                  }} />
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Project" isRequired fieldId="t-project">
                <FormSelect id="t-project" value={form.project_id} onChange={set("project_id")} isRequired>
                  <FormSelectOption value="" label="Select a project" isPlaceholder />
                  {(projects.data ?? []).filter((p) => can(p, "use") || p.id === template?.project_id).map((p) => <FormSelectOption key={p.id} value={p.id} label={`${p.name} (${owners.ownerLabel(p)})`} />)}
                </FormSelect>
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Playbook" isRequired fieldId="t-playbook">
                {playbooks ? (
                  <FormSelect id="t-playbook" value={form.playbook} onChange={set("playbook")} isRequired>
                    <FormSelectOption value="" label="Select a playbook" isPlaceholder />
                    {[...playbooks, ...(form.playbook && !playbooks.includes(form.playbook) ? [form.playbook] : [])]
                      .map((pb) => <FormSelectOption key={pb} value={pb} label={pb} />)}
                  </FormSelect>
                ) : (
                  <TextInput id="t-playbook" value={form.playbook} onChange={set("playbook")} isRequired
                    placeholder="site.yml" />
                )}
                <Helper>{project?.kind === "git" && !project.revision ? "Sync the project to choose from its playbooks"
                  : playbooks ? "From the project's last sync" : "Path inside the project"}</Helper>
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Inventory" isRequired fieldId="t-inventory">
                <FormSelect id="t-inventory" value={form.inventory_id} onChange={set("inventory_id")} isRequired>
                  <FormSelectOption value="" label="Select an inventory" isPlaceholder />
                  {(inventories.data ?? []).filter((i) => can(i, "use") || i.id === template?.inventory_id).map((i) => <FormSelectOption key={i.id} value={i.id} label={`${i.name} (${owners.ownerLabel(i)})`} />)}
                </FormSelect>
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Limit" fieldId="t-limit">
                <TextInput id="t-limit" value={form.limit} onChange={set("limit")} placeholder="all hosts" />
              </FormGroup>
            </GridItem>
            <GridItem span={12}>
              <FormGroup label="Execution environment" isRequired fieldId="t-ee">
                <TextInput id="t-ee" value={form.ee_image} onChange={set("ee_image")} isRequired />
              </FormGroup>
            </GridItem>
            <GridItem span={12}>
              <FormGroup label="Delegate hosts" fieldId="t-delegate">
                <TextInput id="t-delegate" value={form.delegate_hosts} onChange={set("delegate_hosts")}
                  placeholder="mgmt01, mgmt02" />
                <Helper>Inventory hosts the playbook delegates to without its plays targeting them. Only these and the
                  targeted hosts get a connection.</Helper>
              </FormGroup>
            </GridItem>
            <GridItem span={12}>
              <FormGroup label="Extra variables" fieldId="t-vars">
                <TextArea id="t-vars" value={form.extra_vars} onChange={set("extra_vars")} rows={4}
                  className="sindri-mono" placeholder='{"version": "1.2"}' validated={extraVars === null ? "error" : "default"} />
                <Helper>{extraVars === null ? "Must be a JSON object" : "JSON. Not secret: shown to everyone who can see the template."}</Helper>
              </FormGroup>
            </GridItem>
          </Grid>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="template-form" isLoading={busy} isDisabled={busy || !valid}>
          {template ? "Save" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}
