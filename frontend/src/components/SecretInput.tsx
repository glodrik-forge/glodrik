// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A write-only secret's field (AGENTS.md, "Forms"): a stored one shows locked as ENCRYPTED, as AAP does; the key
// unlocks it for a new value, the arrow back locks it again and keeps the stored one.
import {
  Button,
  InputGroup,
  InputGroupItem,
  TextArea,
  TextInput,
  Tooltip,
} from "@patternfly/react-core";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import UndoIcon from "@patternfly/react-icons/dist/esm/icons/undo-icon";
import "./secret-input.css";

export function SecretInput({
  id,
  label,
  value,
  onChange,
  stored,
  unlocked,
  onUnlock,
  multiline,
  mono,
  validated,
}: {
  id?: string;
  /** For the buttons' names ("Replace Password"), and the field's when it has no label of its own. */
  label: string;
  value: string;
  onChange: (v: string) => void;
  /** A value is stored: locked until unlocked. */
  stored: boolean;
  unlocked: boolean;
  /** true: unlock for a new value; false: lock again, keeping the stored one (the typed value is dropped). */
  onUnlock: (on: boolean) => void;
  /** A text area of this many rows (keys, files) instead of a password field. */
  multiline?: number;
  mono?: boolean;
  validated?: "error" | "default";
}) {
  const locked = stored && !unlocked;
  const cls = mono || multiline ? "glodrik-mono" : undefined;
  const field = locked ? (
    <TextInput
      id={id}
      aria-label={id ? undefined : label}
      value="ENCRYPTED"
      isDisabled
      className="glodrik-secret-locked"
    />
  ) : multiline ? (
    <TextArea
      id={id}
      aria-label={id ? undefined : label}
      value={value}
      rows={multiline}
      className={cls}
      autoComplete="off"
      resizeOrientation="vertical"
      onChange={(_e, v) => onChange(v)}
      validated={validated}
    />
  ) : (
    <TextInput
      id={id}
      aria-label={id ? undefined : label}
      type="password"
      value={value}
      autoComplete="new-password"
      className={cls}
      onChange={(_e, v) => onChange(v)}
      validated={validated}
    />
  );
  if (!stored) return field;
  return (
    <InputGroup className="glodrik-secret">
      <InputGroupItem isFill>{field}</InputGroupItem>
      <InputGroupItem>
        {locked ? (
          <Tooltip content="Replace">
            <Button
              variant="control"
              icon={<KeyIcon />}
              aria-label={`Replace ${label}`}
              onClick={() => onUnlock(true)}
            />
          </Tooltip>
        ) : (
          <Tooltip content="Keep the stored one">
            <Button
              variant="control"
              icon={<UndoIcon />}
              aria-label={`Keep the stored ${label}`}
              onClick={() => {
                onChange("");
                onUnlock(false);
              }}
            />
          </Tooltip>
        )}
      </InputGroupItem>
    </InputGroup>
  );
}
