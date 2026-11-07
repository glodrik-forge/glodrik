import { useState } from "react";
import {
  Alert, Button, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption, Grid, GridItem, HelperText,
  HelperTextItem, Modal, ModalBody, ModalFooter, ModalHeader, TextArea, TextInput,
} from "@patternfly/react-core";
import { api, type Folder, type Named, type Template, type TemplateInput } from "../api";
import { useLoad } from "../components/useLoad";
import { FolderSelect } from "./FolderModals";

const DEFAULT_EE = "quay.io/ansible/awx-ee:latest";

function Helper({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** Create a template (in folderId) or edit one. */
export function TemplateModal({ template, folderId, folders, onClose, onDone }: {
  template?: Template; folderId?: string | null; folders: Folder[]; onClose: () => void; onDone: () => void;
}) {
  const projects = useLoad((s) => api.get<Named[]>("/projects", s), []);
  const inventories = useLoad((s) => api.get<Named[]>("/inventories", s), []);
  const [form, setForm] = useState({
    name: template?.name ?? "",
    folder_id: template ? template.folder_id : folderId ?? null,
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

  let extraVars: Record<string, unknown> | null = {};
  try {
    const parsed = form.extra_vars.trim() ? JSON.parse(form.extra_vars) : {};
    extraVars = parsed && typeof parsed === "object" && !Array.isArray(parsed) ? parsed : null;
  } catch {
    extraVars = null;
  }
  const valid = form.name.trim() && form.project_id && form.inventory_id && form.playbook.trim()
    && form.ee_image.trim() && extraVars !== null;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: TemplateInput = {
      name: form.name.trim(), folder_id: form.folder_id, project_id: form.project_id, playbook: form.playbook.trim(),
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
              <FormGroup label="Folder" fieldId="t-folder">
                <FolderSelect id="t-folder" folders={folders} value={form.folder_id}
                  onChange={(v) => setForm((f) => ({ ...f, folder_id: v }))} />
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Project" isRequired fieldId="t-project">
                <FormSelect id="t-project" value={form.project_id} onChange={set("project_id")} isRequired>
                  <FormSelectOption value="" label="Select a project" isPlaceholder />
                  {(projects.data ?? []).map((p) => <FormSelectOption key={p.id} value={p.id} label={p.name} />)}
                </FormSelect>
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Playbook" isRequired fieldId="t-playbook">
                <TextInput id="t-playbook" value={form.playbook} onChange={set("playbook")} isRequired
                  placeholder="site.yml" />
                <Helper>Path inside the project</Helper>
              </FormGroup>
            </GridItem>
            <GridItem>
              <FormGroup label="Inventory" isRequired fieldId="t-inventory">
                <FormSelect id="t-inventory" value={form.inventory_id} onChange={set("inventory_id")} isRequired>
                  <FormSelectOption value="" label="Select an inventory" isPlaceholder />
                  {(inventories.data ?? []).map((i) => <FormSelectOption key={i.id} value={i.id} label={i.name} />)}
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
