// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  MenuToggle,
  Select,
  SelectList,
  SelectOption,
  ToolbarFilter,
} from "@patternfly/react-core";
import { useState } from "react";

/** A multiple choice filter in the toolbar: a menu of options with checkboxes, its choices as labels. */
export function FilterSelect({
  category,
  options,
  chosen,
  onChange,
}: {
  category: string;
  options: { value: string; label: string }[];
  chosen: string[];
  onChange: (chosen: string[]) => void;
}) {
  const [open, setOpen] = useState(false);
  const label = (v: string) => options.find((o) => o.value === v)?.label ?? v;
  return (
    <ToolbarFilter
      categoryName={category}
      labels={chosen.map((v) => ({ key: v, node: label(v) }))}
      deleteLabel={(_c, l) =>
        onChange(chosen.filter((v) => v !== (typeof l === "string" ? l : l.key)))
      }
      deleteLabelGroup={() => onChange([])}
    >
      <Select
        role="menu"
        isOpen={open}
        onOpenChange={setOpen}
        selected={chosen}
        onSelect={(_e, v) => {
          const value = String(v);
          onChange(chosen.includes(value) ? chosen.filter((x) => x !== value) : [...chosen, value]);
        }}
        toggle={(ref) => (
          <MenuToggle
            ref={ref}
            onClick={() => setOpen((o) => !o)}
            isExpanded={open}
            badge={
              chosen.length ? (
                <span className="glodrik-filter-count">{chosen.length}</span>
              ) : undefined
            }
          >
            {category}
          </MenuToggle>
        )}
      >
        <SelectList>
          {options.map((o) => (
            <SelectOption
              key={o.value}
              value={o.value}
              hasCheckbox
              isSelected={chosen.includes(o.value)}
            >
              {o.label}
            </SelectOption>
          ))}
        </SelectList>
      </Select>
    </ToolbarFilter>
  );
}
