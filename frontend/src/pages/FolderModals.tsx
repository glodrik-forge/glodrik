import { useMemo, useState } from "react";
import {
  Alert, Button, Form, FormGroup, FormSelect, FormSelectOption, Modal, ModalBody, ModalFooter, ModalHeader, TextInput,
} from "@patternfly/react-core";
import { api, type Folder, type Template } from "../api";
import { pathLabel, subtreeIds } from "../tree";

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

/** New folder (in parent), or rename an existing one. */
export function FolderModal({ folder, parent, onClose, onDone }: Props & { folder?: Folder; parent?: Folder | null }) {
  const [name, setName] = useState(folder?.name ?? "");
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const title = folder ? `Rename ${folder.name}` : "New folder";
  const save = () => submit(() => folder
    ? api.patch(`/folders/${folder.id}`, { name })
    : api.post("/folders", { name, parent_id: parent?.id ?? null }));
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="folder-title">
      <ModalHeader title={title} labelId="folder-title"
        description={folder ? undefined : `In ${pathLabel(parent?.path ?? [])}`} />
      <ModalBody>
        <Form id="folder-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="Name" isRequired fieldId="folder-name">
            <TextInput id="folder-name" value={name} onChange={(_e, v) => setName(v)} isRequired autoFocus maxLength={127} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="folder-form" isLoading={busy} isDisabled={busy || !name.trim()}>
          {folder ? "Rename" : "Create"}
        </Button>
        <Button variant="link" onClick={onClose}>Cancel</Button>
      </ModalFooter>
    </Modal>
  );
}

export function FolderSelect({ id, folders, value, onChange, exclude }: {
  id: string; folders: Folder[]; value: string | null; onChange: (v: string | null) => void; exclude?: Set<string>;
}) {
  const options = folders.filter((f) => !exclude?.has(f.id));
  return (
    <FormSelect id={id} value={value ?? ""} onChange={(_e, v) => onChange(v || null)}>
      <FormSelectOption value="" label={pathLabel([])} />
      {options.map((f) => <FormSelectOption key={f.id} value={f.id} label={pathLabel(f.path)} />)}
    </FormSelect>
  );
}

/** Move a folder or a template to another folder. */
export function MoveModal({ what, folders, onClose, onDone }: Props & {
  what: { folder: Folder } | { template: Template }; folders: Folder[];
}) {
  const isFolder = "folder" in what;
  const name = isFolder ? what.folder.name : what.template.name;
  const currentParent = isFolder ? what.folder.parent_id : what.template.folder_id;
  const [target, setTarget] = useState<string | null>(currentParent);
  // A folder can't move into itself or its subfolders.
  const exclude = useMemo(() => (isFolder ? subtreeIds(folders, what.folder.id) : undefined), [isFolder, folders, what]);
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const save = () => submit(() => isFolder
    ? api.patch(`/folders/${what.folder.id}`, { parent_id: target })
    : api.patch(`/templates/${what.template.id}`, { folder_id: target }));
  return (
    <Modal isOpen onClose={onClose} variant="small" aria-labelledby="move-title">
      <ModalHeader title={`Move ${name}`} labelId="move-title" />
      <ModalBody>
        <Form id="move-form" onSubmit={(e) => { e.preventDefault(); save(); }}>
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <FormGroup label="To folder" fieldId="move-target">
            <FolderSelect id="move-target" folders={folders} value={target} onChange={setTarget} exclude={exclude} />
          </FormGroup>
        </Form>
      </ModalBody>
      <ModalFooter>
        <Button type="submit" form="move-form" isLoading={busy} isDisabled={busy || target === currentParent}>Move</Button>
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
