import { useMemo, useState } from "react";
import {
  Alert, Button, Form, FormGroup, FormSelect, FormSelectOption, Modal, ModalBody, ModalFooter, ModalHeader, TextInput,
} from "@patternfly/react-core";
import { api, can, type Folder, type Template } from "../api";
import type { Owners } from "../owners";
import { useTeamsShown } from "../teamsShown";
import { placeLabel, subtreeIds } from "../tree";

interface Props {
  onClose: () => void;
  onDone: () => void;
}

function useSubmit(onClose: () => void, onDone: () => void) {
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  async function submit(action: () => Promise<unknown>) {
    setBusy(true);
    setError(null);
    try {
      await action();
      onDone();
      onClose();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setBusy(false);
    }
  }
  return { error, busy, submit };
}

/** New folder (in parent, or at the top level of teamId, or of a team chosen here), or rename an existing one. */
export function FolderModal({ folder, parent, teamId, owners, onClose, onDone }: Props & {
  folder?: Folder; parent?: Folder | null; teamId?: string | null; owners: Owners;
}) {
  const [name, setName] = useState(folder?.name ?? "");
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const showTeams = useTeamsShown();
  const title = folder ? `Rename ${folder.name}` : "New folder";
  // At the root: the team to put it in, asked for only if there's a choice.
  const editable = owners.teams.filter((t) => can(t, "edit"));
  const ask = !folder && !parent && !teamId && editable.length > 1;
  const [chosen, setChosen] = useState(editable.length === 1 ? editable[0]!.id : "");
  const team = parent?.team_id ?? teamId ?? (chosen || null);
  const save = () => submit(() => folder
    ? api.patch(`/folders/${folder.id}`, { name })
    : api.post("/folders", parent ? { name, parent_id: parent.id } : { name, team_id: team }));
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="folder-title">
      <ModalHeader title={title} labelId="folder-title"
        description={folder || ask ? undefined : `In ${placeLabel(owners.teamLabel(team), parent?.path ?? [], showTeams)}`} />
      <ModalBody>
        <Form id="folder-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Name" isRequired fieldId="folder-name">
            <TextInput id="folder-name" value={name} onChange={(_e, v) => setName(v)} isRequired autoFocus maxLength={127} />
          </FormGroup>
          {ask && (
            <FormGroup label="Team" isRequired fieldId="folder-team">
              <FormSelect id="folder-team" value={chosen} onChange={(_e, v) => setChosen(v)}>
                <FormSelectOption value="" label="Select a team" isPlaceholder />
                {editable.map((t) => <FormSelectOption key={t.id} value={t.id} label={owners.teamLabel(t.id)} />)}
              </FormSelect>
            </FormGroup>
          )}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="folder-form" isLoading={busy} isDisabled={busy || !name.trim() || (!folder && !team)}>
          {folder ? "Rename" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

/** Where a folder or template lives: a team's top level (folder null) or a folder of that team. */
export interface Location {
  team_id: string;
  folder_id: string | null;
}

const encode = (l: Location) => (l.folder_id ? `folder:${l.folder_id}` : `team:${l.team_id}`);

/** Teams (of one organization) and their folders, as "Team" and "Team / Folder / Sub". */
export function LocationSelect({ id, folders, owners, organizationId, value, onChange, exclude }: {
  id: string; folders: Folder[]; owners: Owners; organizationId?: string; value: Location | null;
  onChange: (v: Location) => void; exclude?: Set<string>;
}) {
  const teams = owners.teams.filter((t) => !organizationId || t.organization_id === organizationId);
  const byId = new Map(folders.map((f) => [f.id, f]));
  // Without teams shown, one team's places read "Top level", "Network / Routers"; with several the team stays in
  // the label, as it decides who sees what's there.
  const showTeams = useTeamsShown() || teams.length > 1;
  return (
    <FormSelect id={id} value={value ? encode(value) : ""} onChange={(_e, v) => {
      const [kind, ref] = v.split(":");
      if (kind === "team") onChange({ team_id: ref, folder_id: null });
      else if (byId.has(ref)) onChange({ team_id: byId.get(ref)!.team_id, folder_id: ref });
    }}>
      {!value && <FormSelectOption value="" label={showTeams ? "Select a team or folder" : "Select a folder"} isPlaceholder />}
      {teams.flatMap((t) => [
        <FormSelectOption key={t.id} value={`team:${t.id}`} label={placeLabel(owners.teamLabel(t.id), [], showTeams)} />,
        ...folders.filter((f) => f.team_id === t.id && !exclude?.has(f.id))
          .map((f) => <FormSelectOption key={f.id} value={`folder:${f.id}`} label={placeLabel(owners.teamLabel(t.id), f.path, showTeams)} />),
      ])}
    </FormSelect>
  );
}

/** Move a folder or a template to another folder or team (of the same organization). */
export function MoveModal({ what, folders, owners, onClose, onDone }: Props & {
  /** A folder, or one or more templates (of one organization). */
  what: { folder: Folder } | { templates: Template[] }; folders: Folder[]; owners: Owners;
}) {
  const isFolder = "folder" in what;
  const first = isFolder ? null : what.templates[0]!;
  const name = isFolder ? what.folder.name : what.templates.length === 1 ? first!.name : `${what.templates.length} templates`;
  const current: Location = isFolder
    ? { team_id: what.folder.team_id, folder_id: what.folder.parent_id }
    : { team_id: first!.team_id, folder_id: first!.folder_id };
  const [target, setTarget] = useState<Location>(current);
  // A folder can't move into itself or its subfolders.
  const exclude = useMemo(() => (isFolder ? subtreeIds(folders, what.folder.id) : undefined), [isFolder, folders, what]);
  const organizationId = owners.team(current.team_id)?.organization_id;
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const save = () => submit(() => isFolder
    ? api.patch(`/folders/${what.folder.id}`, { parent_id: target.folder_id, team_id: target.team_id })
    : Promise.all(what.templates.map((t) => api.patch(`/templates/${t.id}`, { folder_id: target.folder_id, team_id: target.team_id }))));
  const unchanged = isFolder ? target.team_id === current.team_id && target.folder_id === current.folder_id
    : what.templates.every((t) => t.team_id === target.team_id && t.folder_id === target.folder_id);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="move-title">
      <ModalHeader title={`Move ${name}`} labelId="move-title" />
      <ModalBody>
        <Form id="move-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="To" fieldId="move-target">
            <LocationSelect id="move-target" folders={folders} owners={owners} organizationId={organizationId}
              value={target} onChange={setTarget} exclude={exclude} />
          </FormGroup>
          {isFolder && target.team_id !== current.team_id && (
            <Alert variant="info" isInline isPlain title="Its subfolders and templates move to that team too." />
          )}
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="move-form" isLoading={busy} isDisabled={busy || unchanged}>Move</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function DeleteModal({ kind, name, path, onClose, onDone }: Props & { kind: string; name: string; path: string }) {
  const { error, busy, submit } = useSubmit(onClose, onDone);
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="delete-title">
      <ModalHeader title={`Delete ${kind} ${name}?`} labelId="delete-title" titleIconVariant="warning" />
      <ModalBody>
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {kind === "folder" ? "Only empty folders can be deleted." : "Its jobs are kept."}
      </ModalBody>
      <ModalFooter>
        <Button variant="danger" isLoading={busy} isDisabled={busy} onClick={() => submit(() => api.delete(path))}>Delete</Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}
