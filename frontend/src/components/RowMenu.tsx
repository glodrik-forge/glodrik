/** A table row's "…" (AGENTS.md, "Tables": one visible action at most, the rest here). Items can be disabled with
 * a reason, shown as the item's description; danger items come last, after a divider. */
import { useState } from "react";
import { Divider, Dropdown, DropdownItem, DropdownList, MenuToggle } from "@patternfly/react-core";
import EllipsisHIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-h-icon";

export interface RowMenuItem { label: string; onClick: () => void; danger?: boolean; disabled?: string | false }

export function RowMenu({ name, items }: { name: string; items: (RowMenuItem | false | null | undefined)[] }) {
  const [open, setOpen] = useState(false);
  const shown = items.filter((x): x is RowMenuItem => !!x);
  if (!shown.length) return null;
  const plain = shown.filter((x) => !x.danger);
  const danger = shown.filter((x) => x.danger);
  const item = (x: RowMenuItem) => (
    <DropdownItem key={x.label} isDanger={x.danger} isAriaDisabled={!!x.disabled} description={x.disabled || undefined}
      onClick={() => { setOpen(false); x.onClick(); }}>{x.label}</DropdownItem>
  );
  return (
    <Dropdown isOpen={open} onOpenChange={setOpen} popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle ref={ref} variant="plain" className="glodrik-kebab" aria-label={`More actions for ${name}`}
          isExpanded={open} onClick={() => setOpen((o) => !o)}><EllipsisHIcon /></MenuToggle>
      )}>
      <DropdownList>
        {plain.map(item)}
        {plain.length > 0 && danger.length > 0 && <Divider component="li" />}
        {danger.map(item)}
      </DropdownList>
    </Dropdown>
  );
}
