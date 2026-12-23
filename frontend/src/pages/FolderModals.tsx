// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Templates tree's dialogs: a new or renamed folder, moving folders and templates, deleting them. Laid out
// like the dialog blueprint (AGENTS.md, "Dialogs"): Cancel then the action at the right, what it's about as a list.

import {
  Alert,
  Button,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  TextInput,
} from "@patternfly/react-core";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/folder-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { useMemo, useState } from "react";
import { api, can, type Folder, type Template } from "../api";
import { ConfirmModal } from "../components/ConfirmModal";
import { CopyModal } from "../components/CopyModal";
import { MenuSelect } from "../components/FormCard";
import { KIND_ICONS, toneClass } from "../kindIcons";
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
export function FolderModal({
  folder,
  parent,
  teamId,
  owners,
  onClose,
  onDone,
}: Props & {
  folder?: Folder;
  parent?: Folder | null;
  teamId?: string | null;
  owners: Owners;
}) {
  const [name, setName] = useState(folder?.name ?? "");
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const showTeams = useTeamsShown();
  const title = folder ? "Rename folder" : "New folder";
  // At the root: the team to put it in, asked for only if there's a choice.
  const editable = owners.teams.filter((t) => can(t, "edit"));
  const ask = !folder && !parent && !teamId && editable.length > 1;
  const [chosen, setChosen] = useState(
    owners.chosenTeam ?? (editable.length === 1 ? editable[0]!.id : ""),
  );
  const team = parent?.team_id ?? teamId ?? (chosen || null);
  const save = () =>
    submit(() =>
      folder
        ? api.patch(`/folders/${folder.id}`, { name })
        : api.post("/folders", parent ? { name, parent_id: parent.id } : { name, team_id: team }),
    );
  return (
    <Modal
      isOpen
      onClose={busy ? undefined : onClose}
      variant="small"
      aria-labelledby="folder-title"
    >
      <ModalHeader title={title} labelId="folder-title" />
      <ModalBody className="glodrik-dialog-body">
        <Form
          id="folder-form"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          {!folder && !ask && (
            <ul className="glodrik-panel glodrik-dialog-list" aria-label="Where">
              <li>
                <FolderIcon className={toneClass("automation")} aria-hidden />
                <span className="glodrik-break">
                  {placeLabel(owners.teamLabel(team), parent?.path ?? [], showTeams)}
                </span>
              </li>
            </ul>
          )}
          <FormGroup label="Name" isRequired fieldId="folder-name">
            <TextInput
              id="folder-name"
              value={name}
              onChange={(_e, v) => setName(v)}
              isRequired
              autoFocus
              maxLength={127}
            />
          </FormGroup>
          {ask && (
            <FormGroup label="Team" isRequired fieldId="folder-team">
              <MenuSelect
                id="folder-team"
                value={chosen}
                onChange={setChosen}
                placeholder="Select a team"
                options={editable.map((t) => ({ value: t.id, label: owners.teamLabel(t.id) }))}
              />
            </FormGroup>
          )}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="folder-form"
          icon={folder ? <CheckIcon /> : <PlusIcon />}
          isLoading={busy}
          isDisabled={busy || !name.trim() || (!folder && !team)}
        >
          {folder ? "Rename folder" : "Create folder"}
        </Button>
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
export function LocationSelect({
  id,
  folders,
  owners,
  organizationId,
  value,
  onChange,
  exclude,
  teamId,
}: {
  id: string;
  folders: Folder[];
  owners: Owners;
  organizationId?: string;
  value: Location | null;
  onChange: (v: Location) => void;
  exclude?: Set<string>;
  /** Only this team's places. */
  teamId?: string;
}) {
  const teams = owners.teams.filter(
    (t) =>
      (!organizationId || t.organization_id === organizationId) && (!teamId || t.id === teamId),
  );
  const byId = new Map(folders.map((f) => [f.id, f]));
  // Without teams shown, one team's places read "Top level", "Network / Routers"; with several the team stays in
  // the label, as it decides who sees what's there.
  const showTeams = useTeamsShown() || teams.length > 1;
  const options = teams.flatMap((t) => [
    { value: `team:${t.id}`, label: placeLabel(owners.teamLabel(t.id), [], showTeams) },
    ...folders
      .filter((f) => f.team_id === t.id && !exclude?.has(f.id))
      .map((f) => ({
        value: `folder:${f.id}`,
        label: placeLabel(owners.teamLabel(t.id), f.path, showTeams),
      })),
  ]);
  return (
    <MenuSelect
      id={id}
      value={value ? encode(value) : ""}
      options={options}
      filter={options.length > 10}
      placeholder={showTeams ? "Select a team or folder" : "Select a folder"}
      onChange={(v) => {
        const [kind, ref] = v.split(":");
        if (kind === "team") onChange({ team_id: ref!, folder_id: null });
        else if (ref && byId.has(ref))
          onChange({ team_id: byId.get(ref)!.team_id, folder_id: ref });
      }}
    />
  );
}

/** Move a folder or a template to another folder or team (of the same organization). */
export function MoveModal({
  what,
  folders,
  owners,
  onClose,
  onDone,
}: Props & {
  /** A folder, or one or more templates (of one organization). */
  what: { folder: Folder } | { templates: Template[] };
  folders: Folder[];
  owners: Owners;
}) {
  const isFolder = "folder" in what;
  const first = isFolder ? null : what.templates[0]!;
  const name = isFolder
    ? what.folder.name
    : what.templates.length === 1
      ? first!.name
      : `${what.templates.length} templates`;
  const current: Location = isFolder
    ? { team_id: what.folder.team_id, folder_id: what.folder.parent_id }
    : { team_id: first!.team_id, folder_id: first!.folder_id };
  const [target, setTarget] = useState<Location>(current);
  // A folder can't move into itself or its subfolders.
  const exclude = useMemo(
    () => (isFolder ? subtreeIds(folders, what.folder.id) : undefined),
    [isFolder, folders, what],
  );
  const organizationId = owners.team(current.team_id)?.organization_id;
  const { error, busy, submit } = useSubmit(onClose, onDone);
  const save = () =>
    submit(() =>
      isFolder
        ? api.patch(`/folders/${what.folder.id}`, {
            parent_id: target.folder_id,
            team_id: target.team_id,
          })
        : Promise.all(
            what.templates.map((t) =>
              api.patch(`/templates/${t.id}`, {
                folder_id: target.folder_id,
                team_id: target.team_id,
              }),
            ),
          ),
    );
  const unchanged = isFolder
    ? target.team_id === current.team_id && target.folder_id === current.folder_id
    : what.templates.every((t) => t.team_id === target.team_id && t.folder_id === target.folder_id);
  return (
    <Modal isOpen onClose={busy ? undefined : onClose} variant="small" aria-labelledby="move-title">
      <ModalHeader
        labelId="move-title"
        title={
          isFolder ? (
            "Move folder"
          ) : (
            <span className="glodrik-dialog-head">
              {what.templates.length === 1 ? (
                "Move template"
              ) : (
                <>
                  Templates to move{" "}
                  <span className="glodrik-count-chip">{what.templates.length}</span>
                </>
              )}
            </span>
          )
        }
      />
      <ModalBody className="glodrik-dialog-body">
        <Form
          id="move-form"
          onSubmit={(e) => {
            e.preventDefault();
            save();
          }}
        >
          {error && <Alert variant="danger" isInline isPlain title={error} />}
          <ThingsList
            folder={isFolder ? what.folder : undefined}
            templates={isFolder ? undefined : what.templates}
            label={name}
          />
          <FormGroup label="To" fieldId="move-target">
            <LocationSelect
              id="move-target"
              folders={folders}
              owners={owners}
              organizationId={organizationId}
              value={target}
              onChange={setTarget}
              exclude={exclude}
              teamId={
                !isFolder && what.templates.some((t) => t.built_in) ? current.team_id : undefined
              }
            />
          </FormGroup>
          {isFolder && target.team_id !== current.team_id && (
            <Alert
              variant="info"
              isInline
              isPlain
              title="Its subfolders and templates move to that team too."
            />
          )}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="move-form"
          icon={<ArrowRightIcon />}
          isLoading={busy}
          isDisabled={busy || unchanged}
        >
          {isFolder
            ? "Move folder"
            : what.templates.length === 1
              ? "Move template"
              : "Move templates"}
        </Button>
      </ModalFooter>
    </Modal>
  );
}

/** What a dialog is about, as the blueprint's bordered list: a folder, or templates with their icon. */
export function ThingsList({
  folder,
  templates,
  label,
}: {
  folder?: Folder;
  templates?: Template[];
  label: string;
}) {
  const TemplateIcon = KIND_ICONS.template;
  return (
    <ul className="glodrik-panel glodrik-dialog-list" aria-label={label}>
      {folder && (
        <li>
          <FolderIcon className={toneClass("automation")} aria-hidden />
          <span className="glodrik-strong glodrik-break">{folder.name}</span>
        </li>
      )}
      {templates?.map((t) => (
        <li key={t.id}>
          <TemplateIcon className={toneClass("automation")} aria-hidden />
          <span className="glodrik-strong glodrik-break">{t.name}</span>
        </li>
      ))}
    </ul>
  );
}

/** Deleting a folder (only an empty one) or templates (their jobs stay). */
export function DeleteModal({
  folder,
  templates,
  onClose,
  onDone,
}: Props & { folder?: Folder; templates?: Template[] }) {
  const several = (templates?.length ?? 0) > 1;
  const what = folder ? "folder" : several ? "templates" : "template";
  const title = folder ? (
    "Delete folder?"
  ) : several ? (
    <span className="glodrik-dialog-head">
      Delete templates? <span className="glodrik-count-chip">{templates!.length}</span>
    </span>
  ) : (
    "Delete template?"
  );
  return (
    <ConfirmModal
      title={title}
      confirm={`Delete ${what}`}
      icon={<TrashIcon />}
      onClose={onClose}
      onDone={() => {
        onDone();
        onClose();
      }}
      action={() =>
        folder
          ? api.delete(`/folders/${folder.id}`)
          : Promise.all(templates!.map((t) => api.delete(`/templates/${t.id}`)))
      }
    >
      <ThingsList
        folder={folder}
        templates={templates}
        label={folder ? "Folder" : several ? "Templates" : "Template"}
      />
      <p>
        {folder
          ? "Only an empty folder can be deleted."
          : several
            ? "Their jobs and output are kept."
            : "Its jobs and output are kept."}
      </p>
    </ConfirmModal>
  );
}

/** Copy a template: its name, and a folder of its team. */
export function CopyTemplateModal({
  template,
  folders,
  owners,
  onClose,
}: {
  template: Template;
  folders: Folder[];
  owners: Owners;
  onClose: () => void;
}) {
  const [place, setPlace] = useState<Location>({
    team_id: template.team_id,
    folder_id: template.folder_id,
  });
  return (
    <CopyModal
      kind="template"
      item={template}
      extra={{ folder_id: place.folder_id }}
      onClose={onClose}
    >
      <FormGroup label="Folder" fieldId="copy-folder">
        <LocationSelect
          id="copy-folder"
          folders={folders}
          owners={owners}
          teamId={template.team_id}
          value={place}
          onChange={setPlace}
        />
      </FormGroup>
    </CopyModal>
  );
}
