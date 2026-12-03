// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A table row's "⋮" (AGENTS.md, "Tables": one visible action at most, the rest here). Items can be disabled with
 * a reason, shown as the item's description; warning items (Disable) are orange; danger items come last, after a
 * divider. */

import { Divider, Dropdown, DropdownItem, DropdownList, MenuToggle } from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import { useState } from "react";

export interface RowMenuItem {
  label: string;
  onClick: () => void;
  danger?: boolean;
  warning?: boolean;
  disabled?: string | false;
}

export function RowMenu({
  name,
  items,
}: {
  name: string;
  items: (RowMenuItem | false | null | undefined)[];
}) {
  const [open, setOpen] = useState(false);
  const shown = items.filter((x): x is RowMenuItem => !!x);
  if (!shown.length) return null;
  const plain = shown.filter((x) => !x.danger);
  const danger = shown.filter((x) => x.danger);
  const item = (x: RowMenuItem) => (
    <DropdownItem
      key={x.label}
      isDanger={x.danger}
      className={x.warning ? "glodrik-menu-warning" : undefined}
      isAriaDisabled={!!x.disabled}
      description={x.disabled || undefined}
      onClick={() => {
        setOpen(false);
        x.onClick();
      }}
    >
      {x.label}
    </DropdownItem>
  );
  return (
    <Dropdown
      isOpen={open}
      onOpenChange={setOpen}
      popperProps={{ position: "end" }}
      toggle={(ref) => (
        <MenuToggle
          ref={ref}
          variant="plain"
          aria-label={`More actions for ${name}`}
          isExpanded={open}
          onClick={() => setOpen((o) => !o)}
        >
          <EllipsisVIcon />
        </MenuToggle>
      )}
    >
      <DropdownList>
        {plain.map(item)}
        {plain.length > 0 && danger.length > 0 && <Divider component="li" />}
        {danger.map(item)}
      </DropdownList>
    </Dropdown>
  );
}
