// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The pieces of an object's form page (project, inventory): titled cards and field help. The layout (main column,
 * side column, footer bar) is in pages/project-form.css, shared by every form page. */

import {
  Checkbox,
  ExpandableSection,
  FormGroupLabelHelp,
  FormHelperText,
  HelperText,
  HelperTextItem,
  InputGroup,
  InputGroupItem,
  InputGroupText,
  MenuToggle,
  Popover,
  Select,
  SelectList,
  SelectOption,
  TextInput,
  TextInputGroup,
  TextInputGroupMain,
  Title,
} from "@patternfly/react-core";
import { useState } from "react";
import "../pages/project-form.css";

/** A field's help beside its label (FormGroup's labelHelp, a checkbox's label): an info icon opening a popover, so
 * the form shows only what's needed to fill it in. */
export function FieldHelp({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <Popover headerContent={label} bodyContent={children}>
      <FormGroupLabelHelp aria-label="More info" />
    </Popover>
  );
}

/** A checkbox with its help beside the label (outside it, so the checkbox's name stays its label). */
export function HelpCheckbox({
  id,
  label,
  help,
  isChecked,
  onChange,
}: {
  id: string;
  label: string;
  help: React.ReactNode;
  isChecked: boolean;
  onChange: (e: unknown, on: boolean) => void;
}) {
  return (
    <span className="glodrik-check-help">
      <Checkbox id={id} label={label} isChecked={isChecked} onChange={onChange} />
      <FieldHelp label={label}>{help}</FieldHelp>
    </span>
  );
}

/** Less common options of a form card, folded: their names (or values, once set) beside the title. Open from the start
 * when one is set, so nothing set hides. */
export function MoreOptions({
  title,
  summary,
  set,
  children,
}: {
  title: string;
  summary: string;
  set: boolean;
  children: React.ReactNode;
}) {
  const [open, setOpen] = useState(set);
  return (
    <ExpandableSection
      className="glodrik-panel glodrik-form-more"
      isExpanded={open}
      onToggle={(_e, v) => setOpen(v)}
      toggleContent={
        <span className="glodrik-form-more-toggle">
          <span className="glodrik-strong">{title}</span>
          <span className="glodrik-muted">{summary}</span>
        </span>
      }
    >
      {children}
    </ExpandableSection>
  );
}

/** A menu's choice; icon: its kind's or type's (a credential's, CredentialIcon), in the menu and the chosen toggle. */
export interface MenuOption {
  value: string;
  label: string;
  icon?: React.ReactNode;
  /** Why it can't be chosen: shown greyed out, with this below its label. */
  unavailable?: string;
}

/** A form's choice as Glodrik's own menu (PatternFly's Select), not the browser's: native menus take the system's
 * colours, whatever the theme. The label's fieldId names the toggle. With filter (long lists, such as time zones) the
 * toggle is a text field narrowing the menu to what's typed. */
export function MenuSelect({
  id,
  value,
  options,
  onChange,
  placeholder,
  isDisabled,
  filter,
  ariaLabel,
}: {
  id: string;
  value: string;
  options: MenuOption[];
  onChange: (v: string) => void;
  placeholder?: string;
  isDisabled?: boolean;
  filter?: boolean;
  /** An accessible name, where the select has no form label (a table's cell). */
  ariaLabel?: string;
}) {
  const [open, setOpen] = useState(false);
  const [query, setQuery] = useState<string | null>(null); // null: show the chosen one
  const chosen = options.find((o) => o.value === value);
  const q = query?.trim().toLowerCase() ?? "";
  // Those that can't be chosen come last.
  const shown = (q ? options.filter((o) => o.label.toLowerCase().includes(q)) : options).toSorted(
    (a, b) => Number(!!a.unavailable) - Number(!!b.unavailable),
  );
  const close = (v: boolean) => {
    setOpen(v);
    if (!v) setQuery(null);
  };
  return (
    <Select
      isOpen={open}
      onOpenChange={close}
      selected={value}
      popperProps={{ minWidth: "trigger" }}
      isScrollable={filter}
      maxMenuHeight={filter ? "20rem" : undefined}
      onSelect={(_e, v) => {
        if (v !== undefined) onChange(String(v));
        close(false);
      }}
      toggle={(ref) =>
        filter ? (
          <MenuToggle
            ref={ref}
            variant="typeahead"
            isFullWidth
            isExpanded={open}
            isDisabled={isDisabled}
            onClick={() => close(!open)}
            className="glodrik-menu-select"
          >
            <TextInputGroup isPlain>
              <TextInputGroupMain
                inputId={id}
                value={query ?? chosen?.label ?? ""}
                autoComplete="off"
                // Empty: the form's label names it (PatternFly's default "Type to filter" would hide it).
                aria-label={ariaLabel ?? ""}
                placeholder={chosen ? undefined : placeholder}
                onClick={() => setOpen(true)}
                onChange={(_e, v) => {
                  setQuery(v);
                  setOpen(true);
                }}
                role="combobox"
                isExpanded={open}
                aria-controls={`${id}-menu`}
              />
            </TextInputGroup>
          </MenuToggle>
        ) : (
          <MenuToggle
            ref={ref}
            id={id}
            isFullWidth
            isExpanded={open}
            isDisabled={isDisabled}
            aria-label={ariaLabel}
            onClick={() => setOpen((o) => !o)}
            className="glodrik-menu-select"
            icon={chosen?.icon}
          >
            {chosen ? (
              chosen.label
            ) : (
              <span className="glodrik-muted">{placeholder ?? "Choose"}</span>
            )}
          </MenuToggle>
        )
      }
    >
      <SelectList id={`${id}-menu`} aria-label={chosen?.label ?? placeholder}>
        {shown.length ? (
          shown.map((o) => (
            <SelectOption
              key={o.value}
              value={o.value}
              icon={o.icon}
              isDisabled={!!o.unavailable}
              description={o.unavailable}
            >
              {o.label}
            </SelectOption>
          ))
        ) : (
          <SelectOption isDisabled>No match</SelectOption>
        )}
      </SelectList>
    </Select>
  );
}

export function Helper({
  children,
  variant,
}: {
  children: React.ReactNode;
  variant?: "warning" | "error";
}) {
  return (
    <FormHelperText>
      <HelperText>
        <HelperTextItem variant={variant}>{children}</HelperTextItem>
      </HelperText>
    </FormHelperText>
  );
}

/** A form card: a titled section of the page. */
export function Section({
  title,
  icon,
  aside,
  actions,
  children,
}: {
  title: string;
  /** Before the title, in the accent colour. */
  icon?: React.ReactNode;
  aside?: React.ReactNode;
  /** At the right of the title, such as the template form's "Prompt on launch". */
  actions?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <section className="glodrik-panel glodrik-form-card" aria-label={title}>
      <header className="glodrik-form-card-head">
        <Title headingLevel="h2" size="xl" className="glodrik-form-card-title">
          {icon && (
            <span className="glodrik-form-card-icon" aria-hidden>
              {icon}
            </span>
          )}
          {title}
        </Title>
        {aside && <span className="glodrik-muted glodrik-small">{aside}</span>}
        {actions}
      </header>
      {children}
    </section>
  );
}

export const MAX_SECONDS = 86400;

/** A number with its unit after the field: seconds unless told otherwise. */
export function Seconds({
  id,
  value,
  onChange,
  valid,
  disabled,
  unit = "seconds",
  min = 0,
  max = MAX_SECONDS,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  valid: boolean;
  disabled?: boolean;
  unit?: string;
  min?: number;
  max?: number;
}) {
  return (
    <InputGroup className="glodrik-input-unit">
      <InputGroupItem isFill>
        <TextInput
          id={id}
          type="number"
          min={min}
          max={max}
          value={value}
          isDisabled={disabled}
          validated={valid ? "default" : "error"}
          onChange={(_e, v) => onChange(v)}
        />
      </InputGroupItem>
      <InputGroupText>{unit}</InputGroupText>
    </InputGroup>
  );
}
