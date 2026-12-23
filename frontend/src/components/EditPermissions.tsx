// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import {
  Alert,
  Button,
  Checkbox,
  Form,
  FormGroup,
  Modal,
  ModalBody,
  ModalFooter,
  ModalHeader,
  Radio,
} from "@patternfly/react-core";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import { useState } from "react";
import { api, type Grant, type Removable, type Role } from "../api";
import { assignmentPermissions, updateRestrictions } from "../removals";
import { CAPABILITY_LABELS, ROLE_LABELS, type Scope } from "./Access";

export async function savePermissions(
  scope: Scope,
  principal: Grant,
  direct: Grant | undefined,
  removes: Removable[],
  role?: Role,
) {
  if (direct?.role === "removal" && !removes.length) {
    await api.delete(`/grants/${direct.id}`);
  } else if (direct) {
    await api.patch(`/grants/${direct.id}`, { removes, ...(role ? { role } : {}) });
  } else if (removes.length) {
    await api.post("/grants", {
      role: "removal",
      removes,
      scope_type: scope.type,
      scope_id: scope.id,
      ...(principal.group_id ? { group_id: principal.group_id } : { user_id: principal.user_id }),
    });
  }
}

export function EditPermissionsModal({
  scope,
  grants,
  principal,
  roles,
  assignment,
  onClose,
  onDone,
}: {
  scope: Scope;
  grants: Grant[];
  principal: Grant;
  roles: { role: Role; help: string }[];
  assignment: React.ReactNode;
  onClose: () => void;
  onDone: () => void;
}) {
  const original = assignmentPermissions(grants, principal, scope);
  const originalRole = original.direct?.role === "removal" ? undefined : original.direct?.role;
  const [role, setRole] = useState(originalRole);
  const [removes, setRemoves] = useState<Removable[]>(original.direct?.removes ?? []);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);
  const current = assignmentPermissions(grants, principal, scope, role);
  const canClearOverride =
    original.direct?.role === "removal" && (!current.available.length || current.admin);
  const checked = current.available.filter(
    (p) => current.admin || (!removes.includes("view") && !removes.includes(p)),
  );
  const roleOptions =
    originalRole && !roles.some((entry) => entry.role === originalRole)
      ? [{ role: originalRole, help: "" }, ...roles]
      : roles;
  const changed =
    role !== originalRole ||
    removes.length !== (original.direct?.removes?.length ?? 0) ||
    removes.some((p) => !original.direct?.removes?.includes(p));

  function toggle(permission: Removable, on: boolean) {
    const allowed = on ? [...checked, permission] : checked.filter((p) => p !== permission);
    setRemoves(updateRestrictions(removes, current.available, allowed));
  }

  async function submit(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !changed) return;
    setError(null);
    setBusy(true);
    try {
      await savePermissions(
        scope,
        principal,
        original.direct,
        removes,
        role === originalRole ? undefined : role,
      );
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
      aria-labelledby="edit-permissions-title"
    >
      <ModalHeader labelId="edit-permissions-title" title="Edit permissions" />
      <ModalBody className="glodrik-dialog-body">
        {error && <Alert variant="danger" isInline isPlain title={error} />}
        {assignment}
        <Form id="edit-permissions-form" onSubmit={(event) => void submit(event)}>
          <FormGroup label="Permissions" role="group">
            {canClearOverride ? (
              <Checkbox
                id="edit-permission-inherit"
                label="Use inherited permissions"
                isChecked={!removes.length}
                isDisabled={busy}
                onChange={(_event, on) => setRemoves(on ? [] : (original.direct?.removes ?? []))}
              />
            ) : current.available.length > 0 ? (
              <ul className="glodrik-panel glodrik-dialog-list glodrik-role-choices">
                {current.available.map((permission) => (
                  <li
                    key={permission}
                    className={checked.includes(permission) ? "glodrik-role-chosen" : undefined}
                  >
                    <Checkbox
                      id={`edit-permission-${permission}`}
                      label={CAPABILITY_LABELS[permission]}
                      isChecked={checked.includes(permission)}
                      isDisabled={
                        busy ||
                        current.admin ||
                        (permission !== "view" && !checked.includes("view"))
                      }
                      onChange={(_event, on) => toggle(permission, on)}
                    />
                  </li>
                ))}
              </ul>
            ) : (
              <p>No permissions available at this scope.</p>
            )}
          </FormGroup>
          {originalRole && (
            <details>
              <summary>Change role</summary>
              <FormGroup label="Role" role="radiogroup">
                <ul className="glodrik-panel glodrik-dialog-list glodrik-role-choices">
                  {roleOptions.map((option) => (
                    <li key={option.role}>
                      <Radio
                        id={`edit-permissions-role-${option.role}`}
                        name="edit-permissions-role"
                        label={ROLE_LABELS[option.role]}
                        description={option.help || undefined}
                        isChecked={role === option.role}
                        isDisabled={busy}
                        onChange={() => {
                          setRole(option.role);
                          if (option.role === "admin") setRemoves([]);
                        }}
                      />
                    </li>
                  ))}
                </ul>
              </FormGroup>
            </details>
          )}
        </Form>
      </ModalBody>
      <ModalFooter className="glodrik-dialog-footer">
        <Button variant="secondary" onClick={onClose} isDisabled={busy}>
          Cancel
        </Button>
        <Button
          type="submit"
          form="edit-permissions-form"
          icon={<CheckIcon />}
          isLoading={busy}
          isDisabled={busy || !changed}
        >
          Save
        </Button>
      </ModalFooter>
    </Modal>
  );
}
