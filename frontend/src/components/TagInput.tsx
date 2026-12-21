// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Free-text values as removable labels in one field, such as a template's job tags: pick from the suggestions or type
 * a new one and press Enter; Backspace in the empty field removes the last. check says why a typed value can't be
 * one. For objects (credentials, hosts with their kind) PickList's table stays. */

import {
  Label,
  LabelGroup,
  MenuToggle,
  type MenuToggleElement,
  Select,
  SelectList,
  SelectOption,
  TextInputGroup,
  TextInputGroupMain,
} from "@patternfly/react-core";
import { useState } from "react";
import { Helper } from "./FormCard";

const CREATE = "\u0000create";

export function TagInput({
  id,
  label,
  value,
  suggestions,
  onChange,
  check,
  placeholder,
}: {
  id: string;
  /** The field's name, for the labels' group and their remove buttons. */
  label: string;
  value: string[];
  suggestions: string[];
  onChange: (value: string[]) => void;
  check: (typed: string) => string | null;
  placeholder: string;
}) {
  const [open, setOpen] = useState(false);
  const [typed, setTyped] = useState("");
  const [focused, setFocused] = useState(-1);
  const text = typed.trim();
  const problem = text ? (value.includes(text) ? "Already added" : check(text)) : null;
  const shown = suggestions.filter(
    (s) => !value.includes(s) && s.toLowerCase().includes(text.toLowerCase()),
  );
  const create = !!text && !problem && !suggestions.includes(text);
  const choices = [...shown, ...(create ? [CREATE] : [])];
  const add = (tag: string) => {
    onChange([...value, tag]);
    setTyped("");
    setFocused(-1);
  };
  const pick = (choice: string) => {
    if (choice === CREATE) add(text);
    else if (!value.includes(choice)) add(choice);
  };
  const onKeyDown = (e: React.KeyboardEvent<HTMLInputElement>) => {
    if (e.key === "Enter") {
      e.preventDefault();
      if (focused >= 0 && choices[focused]) pick(choices[focused]);
      else if (text && !problem) add(text);
    } else if (e.key === "ArrowDown" || e.key === "ArrowUp") {
      e.preventDefault();
      setOpen(true);
      if (choices.length) {
        const step = e.key === "ArrowDown" ? 1 : -1;
        setFocused((f) => (f + step + choices.length) % choices.length);
      }
    } else if (e.key === "Backspace" && !typed && value.length) {
      onChange(value.slice(0, -1));
    } else if (e.key === "Escape") {
      setOpen(false);
    }
  };
  const toggle = (ref: React.Ref<MenuToggleElement>) => (
    <MenuToggle
      ref={ref}
      variant="typeahead"
      isFullWidth
      isExpanded={open}
      onClick={() => setOpen((o) => !o)}
      aria-label={`${label}: show the choices`}
    >
      <TextInputGroup isPlain>
        <TextInputGroupMain
          inputId={id}
          value={typed}
          onClick={() => setOpen(true)}
          onChange={(_e, v) => {
            setTyped(v);
            setFocused(-1);
            setOpen(true);
          }}
          onKeyDown={onKeyDown}
          autoComplete="off"
          placeholder={value.length ? undefined : placeholder}
          role="combobox"
          isExpanded={open}
          aria-controls={`${id}-choices`}
        >
          {value.length > 0 && (
            <LabelGroup aria-label={label} numLabels={12}>
              {value.map((tag) => (
                <Label
                  key={tag}
                  variant="outline"
                  className="glodrik-mono"
                  onClose={(e) => {
                    e.stopPropagation();
                    onChange(value.filter((x) => x !== tag));
                  }}
                  closeBtnAriaLabel={`Remove ${tag}`}
                >
                  {tag}
                </Label>
              ))}
            </LabelGroup>
          )}
        </TextInputGroupMain>
      </TextInputGroup>
    </MenuToggle>
  );
  return (
    <>
      <Select
        id={`${id}-choices`}
        isOpen={open && choices.length > 0}
        selected={value}
        onSelect={(_e, v) => v !== undefined && pick(String(v))}
        onOpenChange={setOpen}
        toggle={toggle}
        popperProps={{ minWidth: "trigger" }}
        isScrollable
        maxMenuHeight="16rem"
        variant="typeahead"
      >
        <SelectList>
          {choices.map((c, i) => (
            <SelectOption key={c} value={c} isFocused={i === focused}>
              {c === CREATE ? `Add “${text}”` : c}
            </SelectOption>
          ))}
        </SelectList>
      </Select>
      {problem && <Helper variant="error">{problem}</Helper>}
    </>
  );
}
