// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A host's variables on its page: each with the value in effect and where it comes from (the inventory, a group,
// the host), the values it replaced beneath, or all of them as the YAML the playbook starts with.
import { useMemo, useState } from "react";
import { Flex, SearchInput, Title, ToggleGroup, ToggleGroupItem } from "@patternfly/react-core";
import { FieldHelp } from "../components/FormCard";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import type { HostGroup } from "../groups";
import { hostVars, merged, type VarOrigin } from "../hostvars";
import { VarsView, yamlValue } from "../components/VarsField";
import { useSort } from "../components/useSort";

function From({ from }: { from: VarOrigin }) {
  if (from.kind !== "group") return <span className="glodrik-tag">{from.kind === "host" ? "this host" : "inventory"}</span>;
  return (
    <span className="glodrik-tag glodrik-mono" title={from.via ? `Through its child group ${from.via}` : undefined}>
      {from.name}
      {from.priority !== null && <span className="glodrik-muted"> · priority {from.priority}</span>}
    </span>
  );
}

const Value = ({ value }: { value: unknown }) => <pre className="glodrik-mono glodrik-var-value">{yamlValue(value)}</pre>;

export function HostVariables({ inventoryVars, groups, own }: {
  inventoryVars: Record<string, unknown>; groups: HostGroup[]; own: Record<string, unknown>;
}) {
  const [view, setView] = useState<"table" | "yaml">("table");
  const [find, setFind] = useState("");
  const vars = useMemo(() => hostVars(inventoryVars, groups, own), [inventoryVars, groups, own]);
  const shown = find ? vars.filter((v) => v.name.toLowerCase().includes(find.toLowerCase())) : vars;
  const { sorted, th } = useSort(shown, {
    name: (v) => v.name, value: (v) => JSON.stringify(v.value),
    from: (v) => (v.from.kind === "group" ? `group ${v.from.name}` : v.from.kind === "host" ? "this host" : "inventory"),
  });
  return (
    <section aria-label="Variables">
      <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapMd" }} className="pf-v6-u-mb-sm">
        <Flex alignItems={{ default: "alignItemsCenter" }} gap={{ default: "gapXs" }}>
          <Title headingLevel="h2" size="lg">Variables</Title>
          <FieldHelp label="Variables">What the inventory gives this host's jobs: the inventory's variables, then its
            groups' in the order shown above, then its own; a later one replaces a value whole. When a job runs, the
            playbook's own (group_vars/ and host_vars/ next to it, play and role variables, set_fact) and the template's
            extra variables can still change them.</FieldHelp>
        </Flex>
        {vars.length > 0 && (
          <ToggleGroup aria-label="Show variables as" isCompact>
            <ToggleGroupItem text="By origin" buttonId="vars-table" isSelected={view === "table"} onChange={() => setView("table")} />
            <ToggleGroupItem text="YAML" buttonId="vars-yaml" isSelected={view === "yaml"} onChange={() => setView("yaml")} />
          </ToggleGroup>
        )}
        {view === "table" && vars.length > 10 && (
          <SearchInput aria-label="Find a variable" placeholder="Variable name" value={find}
            onChange={(_e, v) => setFind(v)} onClear={() => setFind("")} />
        )}
      </Flex>
      {!vars.length ? (
        <p className="glodrik-muted">None: the host, its groups and the inventory set no variables.</p>
      ) : view === "yaml" ? (
        <VarsView vars={merged(vars)} />
      ) : (
        <div className="glodrik-panel">
          <Table aria-label="Variables in effect" variant="compact">
            <Thead><Tr><Th sort={th("name")} modifier="fitContent">Variable</Th><Th sort={th("value")}>Value</Th><Th sort={th("from")} modifier="fitContent">From</Th></Tr></Thead>
            <Tbody>
              {sorted.map((v) => (
                <Tr key={v.name}>
                  <Td dataLabel="Variable" className="glodrik-mono">{v.name}</Td>
                  <Td dataLabel="Value">
                    <Value value={v.value} />
                    {v.overridden.map((o, i) => (
                      <div key={i} className="glodrik-var-overridden">
                        <span className="glodrik-muted">replaces</span> <s><Value value={o.value} /></s>{" "}
                        <span className="glodrik-muted">from</span> <From from={o.from} />
                      </div>
                    ))}
                  </Td>
                  <Td dataLabel="From"><From from={v.from} /></Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        </div>
      )}
    </section>
  );
}
