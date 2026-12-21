// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Choosing several things in a form (a source's credentials, a host's groups, a group's members): what's chosen
 * under its label as a short table with Remove, and a select to add more. Rows can be locked with a reason (a source put them
 * there). With `custom`, entries can also be typed (a template's delegate patterns). Short lists of a fixed kind
 * in a form, so no table footer (AGENTS.md, "Tables"). */

import {
  Button,
  Flex,
  FlexItem,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  TextInput,
  Tooltip,
} from "@patternfly/react-core";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { FieldHelp, MenuSelect, SmallTag } from "./FormCard";

export interface PickItem {
  id: string;
  label: string;
  detail?: string;
  locked?: string;
  icon?: React.ReactNode;
  /** A tag after the label: its owner (MenuOption badge). */
  badge?: string;
}

/** A typed entry besides the select: its field's label, and a check that returns the problem or null. */
export interface PickCustom {
  label: string;
  placeholder?: string;
  check: (v: string) => string | null;
}

export function PickList({
  id,
  label,
  items,
  options,
  onAdd,
  onRemove,
  columns = ["Name"],
  help,
  disabled,
  custom,
  beside,
}: {
  id: string;
  label: string;
  items: PickItem[];
  /** unavailable: shown greyed out with this reason (MenuOption). */
  options: {
    id: string;
    label: string;
    icon?: React.ReactNode;
    unavailable?: string;
    badge?: string;
  }[];
  onAdd: (id: string) => void;
  onRemove: (id: string) => void;
  /** The heading of the label column, and of the detail column if items have one. */
  columns?: [string] | [string, string];
  help?: React.ReactNode;
  disabled?: boolean;
  custom?: PickCustom;
  /** At the right of the add menu, such as the template form's PromptToggle. */
  beside?: React.ReactNode;
}) {
  const [typed, setTyped] = useState("");
  const value = typed.trim();
  const problem = value
    ? items.some((x) => x.id === value)
      ? "Already in the list"
      : (custom?.check(value) ?? null)
    : null;
  const addTyped = () => {
    if (value && !problem) {
      onAdd(value);
      setTyped("");
    }
  };
  const labelHelp = help ? <FieldHelp label={label}>{help}</FieldHelp> : undefined;
  return (
    <div className="glodrik-picklist">
      <FormGroup label={label} fieldId={id} labelHelp={labelHelp}>
        {items.length > 0 && (
          <Table aria-label={label} variant="compact">
            <Thead>
              <Tr>
                {columns.map((c, i) => (
                  <Th key={c} width={i === 0 ? 70 : undefined}>
                    {c}
                  </Th>
                ))}
                <Th screenReaderText="Actions" />
              </Tr>
            </Thead>
            <Tbody>
              {items.map((x) => (
                <Tr key={x.id}>
                  <Td dataLabel={columns[0]}>
                    {x.icon ? (
                      <span className="glodrik-kind-link">
                        {x.icon}
                        <span>{x.label}</span>
                      </span>
                    ) : (
                      x.label
                    )}
                    {x.badge && (
                      <>
                        {" "}
                        <SmallTag>{x.badge}</SmallTag>
                      </>
                    )}
                  </Td>
                  {columns[1] && <Td dataLabel={columns[1]}>{x.detail ?? "–"}</Td>}
                  <Td isActionCell modifier="nowrap" className="glodrik-row-action">
                    {x.locked ? (
                      <Tooltip content={x.locked}>
                        <span tabIndex={0} className="glodrik-muted glodrik-small">
                          From a source
                        </span>
                      </Tooltip>
                    ) : (
                      !disabled && (
                        <Tooltip content="Remove">
                          <Button
                            variant="plain"
                            isDanger
                            icon={<TrashIcon />}
                            aria-label={`Remove ${x.label}`}
                            onClick={() => onRemove(x.id)}
                          />
                        </Tooltip>
                      )
                    )}
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        )}
        <div className={beside ? "glodrik-prompt-field" : undefined}>
          <div className={beside ? "glodrik-prompt-field-main" : undefined}>
            {!disabled && (
              <MenuSelect
                id={id}
                value=""
                filter={options.length > 10}
                isDisabled={!options.length}
                ariaLabel={`Add ${label.toLowerCase()}`}
                placeholder={
                  options.some((o) => !o.unavailable)
                    ? `Add ${label.toLowerCase()}…`
                    : "None left to add"
                }
                options={options.map((o) => ({
                  value: o.id,
                  label: o.label,
                  icon: o.icon,
                  unavailable: o.unavailable,
                  badge: o.badge,
                }))}
                onChange={(v) => {
                  if (v) onAdd(v);
                }}
              />
            )}
            {disabled && !items.length && <span className="glodrik-muted">None</span>}
          </div>
          {beside}
        </div>
      </FormGroup>
      {!disabled && custom && (
        <FormGroup label={custom.label} fieldId={`${id}-custom`}>
          <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
            <FlexItem grow={{ default: "grow" }}>
              <TextInput
                id={`${id}-custom`}
                value={typed}
                onChange={(_e, v) => setTyped(v)}
                placeholder={custom.placeholder}
                className="glodrik-mono"
                validated={problem ? "error" : "default"}
                onKeyDown={(e) => {
                  if (e.key === "Enter") {
                    e.preventDefault();
                    addTyped();
                  }
                }}
              />
            </FlexItem>
            <Button variant="secondary" onClick={addTyped} isDisabled={!value || !!problem}>
              Add
            </Button>
          </Flex>
          {problem && (
            <FormHelperText>
              <HelperText>
                <HelperTextItem variant="error">{problem}</HelperTextItem>
              </HelperText>
            </FormHelperText>
          )}
        </FormGroup>
      )}
    </div>
  );
}
