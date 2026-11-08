import { useState } from "react";
import {
  Alert, Button, Checkbox, Form, FormGroup, FormHelperText, FormSelect, FormSelectOption, HelperText, HelperTextItem,
  Modal, ModalBody, ModalFooter, ModalHeader, TextInput,
} from "@patternfly/react-core";
import { api, can, type Credential, type Job, type Project } from "../api";
import { OwnerSelect, ownerFields, ownerValue } from "../components/OwnerSelect";
import { useLoad } from "../components/useLoad";
import { type Owners } from "../owners";

function Helper({ children }: { children: React.ReactNode }) {
  return <FormHelperText><HelperText><HelperTextItem>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** Create or edit a git project. */
export function ProjectModal({ project, owners, onClose, onDone }: {
  project?: Project; owners: Owners; onClose: () => void; onDone: (p: Project) => void;
}) {
  const [owner, setOwner] = useState(project ? ownerValue(project) : "");
  const [form, setForm] = useState({
    name: project?.name ?? "", description: project?.description ?? "", url: project?.url ?? "",
    branch: project?.branch ?? "",
    credential_id: project?.credential_id ?? "",
    proxy_credential_id: project?.proxy_credential_id ?? "", ca_credential_id: project?.ca_credential_id ?? "",
  });
  const [git, setGit] = useState({
    track_submodules: project?.track_submodules ?? false, lfs: project?.lfs ?? false,
    install_requirements: project?.install_requirements ?? true, sync_on_push: project?.sync_on_push ?? false,
  });
  const [onLaunch, setOnLaunch] = useState({
    update_on_launch: project?.update_on_launch ?? false,
    update_cache_seconds: String(project?.update_cache_seconds ?? 0),
    allow_branch_override: project?.allow_branch_override ?? false,
  });
  const [syncTimeout, setSyncTimeout] = useState(String(project?.sync_timeout_seconds ?? 300));
  const timeoutValid = /^\d+$/.test(syncTimeout) && Number(syncTimeout) <= 86400;
  const cacheSeconds = Number(onLaunch.update_cache_seconds);
  const cacheValid = /^\d+$/.test(onLaunch.update_cache_seconds) && cacheSeconds <= 86400;
  const organizationId = owner ? (owner.startsWith("org:") ? owner.slice(4)
    : owners.team(owner.slice(5))?.organization_id) : undefined;
  const creds = useLoad((s) => (organizationId ? api.get<Credential[]>(`/credentials?organization=${organizationId}`, s)
    : Promise.resolve([])), [organizationId]);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const set = (field: keyof typeof form) => (_e: unknown, v: string) => setForm((f) => ({ ...f, [field]: v }));
  const local = project?.kind === "local";
  const valid = form.name.trim() && (local || (form.url.trim() && cacheValid && timeoutValid)) && owner;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), description: form.description.trim(), ...ownerFields(owner),
      ...(local ? {} : {
        url: form.url.trim(), branch: form.branch.trim() || null, credential_id: form.credential_id || null,
        update_on_launch: onLaunch.update_on_launch, update_cache_seconds: cacheSeconds,
        allow_branch_override: onLaunch.allow_branch_override, ...git,
        sync_timeout_seconds: Number(syncTimeout),
        proxy_credential_id: form.proxy_credential_id || null, ca_credential_id: form.ca_credential_id || null,
      }),
    };
    setBusy(true);
    setError(null);
    try {
      let saved: Project;
      if (project) {
        delete body.organization_id;
        saved = await api.patch<Project>(`/projects/${project.id}`, body);
      } else {
        saved = await api.post<Project>("/projects", { ...body, kind: "git" });
      }
      onDone(saved);
      onClose();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  const usable = (creds.data ?? []).filter((c) => c.kind === "scm" && (can(c, "use") || c.id === project?.credential_id));
  const ofKind = (kind: Credential["kind"], current?: string | null) =>
    (creds.data ?? []).filter((c) => c.kind === kind && (can(c, "use") || c.id === current));
  const proxies = ofKind("proxy", project?.proxy_credential_id);
  const cas = ofKind("ca", project?.ca_credential_id);
  return (
    <Modal isOpen onClose={onClose} variant="medium" aria-labelledby="project-title">
      <ModalHeader title={project ? `Edit ${project.name}` : "New project"} labelId="project-title" />
      <ModalBody>
        <Form id="project-form" onSubmit={save}>
          {(error || creds.error) && <Alert variant="danger" isInline isPlain title={error ?? creds.error} />}
          <FormGroup label="Name" isRequired fieldId="p-name">
            <TextInput id="p-name" value={form.name} onChange={set("name")} isRequired maxLength={63} autoFocus />
          </FormGroup>
          <FormGroup label="Description" fieldId="p-description">
            <TextInput id="p-description" value={form.description} onChange={set("description")} maxLength={500}
              placeholder="What it automates" />
          </FormGroup>
          <FormGroup label="Owner" isRequired fieldId="p-owner">
            <OwnerSelect id="p-owner" owners={owners} value={owner} onChange={(v) => {
              setOwner(v);
              setForm((f) => ({ ...f, credential_id: "", proxy_credential_id: "", ca_credential_id: "" }));
            }} />
          </FormGroup>
          {local ? (
            <FormGroup label="Path on the worker" fieldId="p-path">
              <TextInput id="p-path" value={project?.path ?? ""} isDisabled />
            </FormGroup>
          ) : (
            <>
              <FormGroup label="Git URL" isRequired fieldId="p-url">
                <TextInput id="p-url" value={form.url} onChange={set("url")} isRequired className="sindri-mono"
                  placeholder="https://git.example.com/infra/ansible.git" />
                <Helper>https://, ssh:// or git@host:path</Helper>
              </FormGroup>
              <FormGroup label="Branch, tag or commit" fieldId="p-branch">
                <TextInput id="p-branch" value={form.branch} onChange={set("branch")} placeholder="the repository's default branch" />
              </FormGroup>
              <FormGroup label="Source control credential" fieldId="p-cred">
                <FormSelect id="p-cred" value={form.credential_id} onChange={set("credential_id")}>
                  <FormSelectOption value="" label="None (public repository)" />
                  {usable.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
              </FormGroup>
              <FormGroup label="Options" fieldId="p-on-launch" role="group">
                <Checkbox id="p-on-launch" label="Update on launch" isChecked={onLaunch.update_on_launch}
                  description="Sync before every launch and run the commit fetched."
                  onChange={(_e, v) => setOnLaunch((o) => ({ ...o, update_on_launch: v }))} />
                <Checkbox id="p-branch-override" label="Allow a branch per template" isChecked={onLaunch.allow_branch_override}
                  description="Templates may name their own branch, tag or commit; their launches always sync it first."
                  onChange={(_e, v) => setOnLaunch((o) => ({ ...o, allow_branch_override: v }))} />
                <Checkbox id="p-track" label="Track submodules" isChecked={git.track_submodules}
                  description="Submodules follow the latest commit of their branch instead of the commit the repository pins. Jobs record the commits either way."
                  onChange={(_e, v) => setGit((g) => ({ ...g, track_submodules: v }))} />
                <Checkbox id="p-requirements" label="Install requirements" isChecked={git.install_requirements}
                  description="Install collections/requirements.yml and roles/requirements.yml with each sync, from the organization's Galaxy servers. Jobs get the versions of their sync."
                  onChange={(_e, v) => setGit((g) => ({ ...g, install_requirements: v }))} />
                <Checkbox id="p-lfs" label="Git LFS" isChecked={git.lfs}
                  description="Fetch LFS files; the sync EE needs git-lfs. Files missing on the server stay pointer files."
                  onChange={(_e, v) => setGit((g) => ({ ...g, lfs: v }))} />
                <Checkbox id="p-push" label="Sync on push" isChecked={git.sync_on_push}
                  description={<>A push to the project's branch syncs it, through a webhook of GitHub, GitLab, Gitea or
                    Forgejo. The webhook's secret is made on the project's Permissions tab
                    {project && git.sync_on_push && project.webhook_secret_count === 0
                      ? <strong>: there is none yet, so pushes are refused until one is made.</strong> : "."}</>}
                  onChange={(_e, v) => setGit((g) => ({ ...g, sync_on_push: v }))} />
              </FormGroup>
              {onLaunch.update_on_launch && (
                <FormGroup label="Cache time (seconds)" fieldId="p-cache">
                  <TextInput id="p-cache" type="number" min={0} max={86400} value={onLaunch.update_cache_seconds}
                    validated={cacheValid ? "default" : "error"}
                    onChange={(_e, v) => setOnLaunch((o) => ({ ...o, update_cache_seconds: v }))} />
                  <Helper>A launch reuses a successful sync of the same branch younger than this. 0: always sync.</Helper>
                </FormGroup>
              )}
              <FormGroup label="Sync timeout (seconds)" fieldId="p-timeout">
                <TextInput id="p-timeout" type="number" min={0} max={86400} value={syncTimeout}
                  validated={timeoutValid ? "default" : "error"} onChange={(_e, v) => setSyncTimeout(v)} />
                <Helper>A sync running longer fails and can be started again. 0: no limit.</Helper>
              </FormGroup>
              <FormGroup label="Proxy" fieldId="p-proxy">
                <FormSelect id="p-proxy" value={form.proxy_credential_id} onChange={set("proxy_credential_id")}>
                  <FormSelectOption value="" label="None: git connects directly" />
                  {proxies.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name}: ${c.url} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
                <Helper>A proxy credential, for HTTP(S); SSH connects directly.</Helper>
              </FormGroup>
              <FormGroup label="Certificate authorities" fieldId="p-cas">
                <FormSelect id="p-cas" value={form.ca_credential_id} onChange={set("ca_credential_id")}>
                  <FormSelectOption value="" label="None: the sync EE's" />
                  {cas.map((c) => <FormSelectOption key={c.id} value={c.id} label={`${c.name} (${owners.ownerLabel(c)})`} />)}
                </FormSelect>
                <Helper>A certificate authorities credential, for git servers with a private CA; added to the sync EE's.</Helper>
              </FormGroup>
            </>
          )}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="project-form" isLoading={busy} isDisabled={busy || !valid}>
          {project ? "Save" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function useSync(onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  async function sync(p: Project) {
    setError(null);
    try {
      await api.post<Job>(`/projects/${p.id}/sync`, {});
      onDone();
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    }
  }
  return { sync, error };
}
