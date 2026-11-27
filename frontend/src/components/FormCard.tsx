/** The pieces of an object's form page (project, inventory): titled cards and field help. The layout (main column,
 * side column, footer bar) is in pages/project-form.css, shared by every form page. */
import { useState } from "react";
import {
  Checkbox, ExpandableSection, MenuToggle, Select, SelectList, SelectOption, FormGroupLabelHelp, FormHelperText, HelperText, HelperTextItem, InputGroup, InputGroupItem,
  InputGroupText, Popover, TextInput, Title,
} from "@patternfly/react-core";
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
export function HelpCheckbox({ id, label, help, isChecked, onChange }: {
  id: string; label: string; help: React.ReactNode; isChecked: boolean; onChange: (e: unknown, on: boolean) => void;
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
export function MoreOptions({ title, summary, set, children }: {
  title: string; summary: string; set: boolean; children: React.ReactNode;
}) {
  const [open, setOpen] = useState(set);
  return (
    <ExpandableSection className="glodrik-panel glodrik-form-more" isExpanded={open} onToggle={(_e, v) => setOpen(v)}
      toggleContent={<span className="glodrik-form-more-toggle"><span className="glodrik-strong">{title}</span>
        <span className="glodrik-muted">{summary}</span></span>}>
      {children}
    </ExpandableSection>
  );
}

/** A form's choice as Glodrik's own menu (PatternFly's Select), not the browser's: native menus take the system's
 * colours, whatever the theme. The label's fieldId names the toggle. */
export function MenuSelect({ id, value, options, onChange, placeholder, isDisabled }: {
  id: string; value: string; options: { value: string; label: string }[]; onChange: (v: string) => void;
  placeholder?: string; isDisabled?: boolean;
}) {
  const [open, setOpen] = useState(false);
  const chosen = options.find((o) => o.value === value);
  return (
    <Select isOpen={open} onOpenChange={setOpen} selected={value} popperProps={{ width: "trigger" }}
      onSelect={(_e, v) => { onChange(String(v)); setOpen(false); }}
      toggle={(ref) => (
        <MenuToggle ref={ref} id={id} isFullWidth isExpanded={open} isDisabled={isDisabled}
          onClick={() => setOpen((o) => !o)} className="glodrik-menu-select">
          {chosen ? chosen.label : <span className="glodrik-muted">{placeholder ?? "Choose"}</span>}
        </MenuToggle>
      )}>
      <SelectList aria-label={chosen?.label ?? placeholder}>
        {options.map((o) => <SelectOption key={o.value} value={o.value}>{o.label}</SelectOption>)}
      </SelectList>
    </Select>
  );
}

export function Helper({ children, variant }: { children: React.ReactNode; variant?: "warning" }) {
  return <FormHelperText><HelperText><HelperTextItem variant={variant}>{children}</HelperTextItem></HelperText></FormHelperText>;
}

/** A form card: a titled section of the page. */
export function Section({ title, aside, children }: { title: string; aside?: React.ReactNode; children: React.ReactNode }) {
  return (
    <section className="glodrik-panel glodrik-form-card" aria-label={title}>
      <header className="glodrik-form-card-head">
        <Title headingLevel="h2" size="xl">{title}</Title>
        {aside && <span className="glodrik-muted glodrik-small">{aside}</span>}
      </header>
      {children}
    </section>
  );
}

export const MAX_SECONDS = 86400;

/** Seconds, with the unit after the field. */
export function Seconds({ id, value, onChange, valid, disabled }: {
  id: string; value: string; onChange: (v: string) => void; valid: boolean; disabled?: boolean;
}) {
  return (
    <InputGroup className="glodrik-input-unit">
      <InputGroupItem isFill>
        <TextInput id={id} type="number" min={0} max={MAX_SECONDS} value={value} isDisabled={disabled}
          validated={valid ? "default" : "error"} onChange={(_e, v) => onChange(v)} />
      </InputGroupItem>
      <InputGroupText>seconds</InputGroupText>
    </InputGroup>
  );
}
