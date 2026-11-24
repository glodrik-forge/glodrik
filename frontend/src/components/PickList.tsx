/** Choosing several things in a form (a source's credentials, a host's groups, a group's members): what's chosen
 * as a short table with Remove, and a select to add more. Rows can be locked with a reason (a source put them
 * there). Short lists of a fixed kind in a form, so no table footer (AGENTS.md, "Tables"). */
import { Button, FormGroup, FormSelect, FormSelectOption, Tooltip } from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { Helper } from "./FormCard";

export interface PickItem { id: string; label: string; detail?: string; locked?: string }

export function PickList({ id, label, items, options, onAdd, onRemove, columns = ["Name"], help, disabled }: {
  id: string; label: string; items: PickItem[]; options: { id: string; label: string }[];
  onAdd: (id: string) => void; onRemove: (id: string) => void;
  /** The heading of the label column, and of the detail column if items have one. */
  columns?: [string] | [string, string]; help?: React.ReactNode; disabled?: boolean;
}) {
  return (
    <div className="glodrik-picklist">
      {items.length > 0 && (
        <Table aria-label={label} variant="compact">
          <Thead><Tr>{columns.map((c, i) => <Th key={c} width={i === 0 ? 70 : undefined}>{c}</Th>)}<Th screenReaderText="Actions" /></Tr></Thead>
          <Tbody>
            {items.map((x) => (
              <Tr key={x.id}>
                <Td dataLabel={columns[0]}>{x.label}</Td>
                {columns[1] && <Td dataLabel={columns[1]}>{x.detail ?? "–"}</Td>}
                <Td isActionCell modifier="nowrap" className="glodrik-row-action">
                  {x.locked ? <Tooltip content={x.locked}><span tabIndex={0} className="glodrik-muted glodrik-small">From a source</span></Tooltip>
                    : !disabled && <Button variant="link" isInline isDanger onClick={() => onRemove(x.id)}>Remove</Button>}
                </Td>
              </Tr>
            ))}
          </Tbody>
        </Table>
      )}
      {!disabled && (
        <FormGroup label={`Add ${label.toLowerCase()}`} fieldId={id}>
          <FormSelect id={id} value="" onChange={(_e, v) => { if (v) onAdd(v); }}>
            <FormSelectOption value="" label={options.length ? "Choose one" : "None left to add"} isPlaceholder />
            {options.map((o) => <FormSelectOption key={o.id} value={o.id} label={o.label} />)}
          </FormSelect>
          {help && <Helper>{help}</Helper>}
        </FormGroup>
      )}
    </div>
  );
}
