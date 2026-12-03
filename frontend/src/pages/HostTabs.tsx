// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A host page's own tabs (Host.tsx): Groups and Variables; Details' charts, Jobs and Statistics are EntryTabs.tsx. */

import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { Link } from "react-router";
import { can, type Group, type Host, type Inventory } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { KindLink } from "../components/DetailCard";
import { RowMenu } from "../components/RowMenu";
import { usePaging } from "../components/TableFooter";
import { useSort } from "../components/useSort";
import { VarsBlock } from "../components/VarsBlock";
import type { HostGroup } from "../groups";
import { AddMemberDialog, groupPage, MemberPanel, setMembers, withMember } from "./EntryTabs";

/** The host's variables as the inventory's Variables tab shows its own: what its jobs get (hostvars), then the
 * layers in Ansible's order, a later one replacing a variable whole: the inventory's group_vars/all, its groups'
 * that set any (groups.ts order) and its own. */
export function HostVariablesTab({
  inventory,
  host,
  groups,
}: {
  inventory: Inventory;
  host: Host;
  groups: HostGroup[];
}) {
  const all = inventory.vars_in_effect ?? inventory.vars;
  const withVars = groups.filter((g) => Object.keys(g.group.vars).length > 0);
  const effective = Object.assign(
    {},
    all,
    ...withVars.map((g) => g.group.vars),
    host.vars,
  ) as Record<string, unknown>;
  const own = host.sources.length
    ? `From ${host.sources.map((x) => x.name).join(", ")}${host.manual ? " and direct" : ""}`
    : "Direct";
  return (
    <div className="glodrik-card-grid">
      <VarsBlock
        title={`hostvars['${host.name}']`}
        subtitle="group_vars/all, its groups, then host_vars"
        vars={effective}
      />
      <div className="glodrik-card-column">
        <VarsBlock
          title="group_vars/all"
          subtitle={<Link to={`/inventories/${inventory.id}?tab=variables`}>Inventory</Link>}
          vars={all}
        />
        {withVars.map((g) => (
          <VarsBlock
            key={g.group.id}
            title={`group_vars/${g.group.name}`}
            vars={g.group.vars}
            subtitle={
              <Link to={groupPage(inventory.id, g.group)}>
                {[
                  "Group",
                  ...(g.group.priority !== null ? [`priority ${g.group.priority}`] : []),
                  ...(g.via ? [`via ${g.via}`] : []),
                ].join(" · ")}
              </Link>
            }
          />
        ))}
        <VarsBlock title={`host_vars/${host.name}`} subtitle={own} vars={host.vars} />
      </div>
    </div>
  );
}

/** The groups it's in, in the order their variables apply (groups.ts): directly, or through a child group; and
 * how it got in (a source, or direct). Join group adds it to one in a small dialog; a row's "⋮" leaves one. */
export function HostGroupsTab({
  inventory,
  host,
  groups,
  inGroups,
  onChange,
}: {
  inventory: Inventory;
  host: Host;
  groups: Group[];
  inGroups: HostGroup[];
  onChange: () => void;
}) {
  const [joining, setJoining] = useState(false);
  const [leaving, setLeaving] = useState<Group | null>(null);
  const mayEdit = can(inventory, "edit");
  const sourced = (g: Group) => g.sourced_hosts.includes(host.name);
  const join = (g: Group, member: boolean) =>
    setMembers(inventory, g, { hosts: withMember(g, "hosts", host.name, member) });
  // In Ansible's order until a header is clicked.
  const { sorted, th } = useSort(inGroups, {
    group: (x) => x.group.name,
    priority: (x) => x.group.priority,
    member: (x) => x.via ?? "",
    from: (x) =>
      x.via ? "" : sourced(x.group) ? x.group.sources.map((s) => s.name).join(",") : "direct",
  });
  const paging = usePaging(sorted);
  return (
    <>
      <MemberPanel
        add={mayEdit ? { label: "Join group", onClick: () => setJoining(true) } : undefined}
        empty={inGroups.length ? null : "In no group"}
        footer={paging.footer}
      >
        <Table aria-label="Groups of this host" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("group")}>Group</Th>
              <Th sort={th("priority")} className="glodrik-number">
                Priority
              </Th>
              <Th sort={th("member")}>Member</Th>
              <Th sort={th("from")}>From</Th>
              {mayEdit && <Th screenReaderText="Actions" />}
            </Tr>
          </Thead>
          <Tbody>
            {paging.shown.map((x) => (
              <Tr key={x.group.id}>
                <Td dataLabel="Group">
                  <KindLink
                    kind="inventory"
                    to={groupPage(inventory.id, x.group)}
                    className="glodrik-name-link"
                  >
                    {x.group.name}
                  </KindLink>
                </Td>
                <Td dataLabel="Priority" className="glodrik-number">
                  {x.group.priority ?? <span className="glodrik-muted">–</span>}
                </Td>
                <Td dataLabel="Member">
                  {x.via ? (
                    <>
                      through{" "}
                      <Link
                        to={groupPage(
                          inventory.id,
                          groups.find((g) => g.name === x.via) ?? { id: "" },
                        )}
                        className="glodrik-mono"
                      >
                        {x.via}
                      </Link>
                    </>
                  ) : (
                    "directly"
                  )}
                </Td>
                <Td dataLabel="From">
                  <MembershipOrigin
                    via={x.via}
                    sources={sourced(x.group) ? x.group.sources : null}
                  />
                </Td>
                {mayEdit && (
                  <Td dataLabel="Actions" isActionCell className="glodrik-row-action">
                    <RowMenu
                      name={x.group.name}
                      items={[
                        {
                          label: "Leave group",
                          danger: true,
                          onClick: () => setLeaving(x.group),
                          disabled: x.via
                            ? `Through its child group ${x.via}: leave that one`
                            : sourced(x.group)
                              ? "A source put it there: change it in git"
                              : false,
                        },
                      ]}
                    />
                  </Td>
                )}
              </Tr>
            ))}
          </Tbody>
        </Table>
      </MemberPanel>
      {joining && (
        <AddMemberDialog
          title="Join group"
          about={{ kind: "host", label: "Host", name: host.name }}
          field="Group"
          options={groups
            .filter((g) => !g.hosts.includes(host.name))
            .map((g) => ({ value: g.id, label: g.name }))}
          onAdd={(id) => join(groups.find((g) => g.id === id)!, true)}
          onClose={() => setJoining(false)}
          onDone={() => {
            setJoining(false);
            onChange();
          }}
        />
      )}
      {leaving && (
        <ConfirmModal
          title="Leave group?"
          confirm="Leave group"
          onClose={() => setLeaving(null)}
          action={() => join(leaving, false)}
          onDone={() => {
            setLeaving(null);
            onChange();
          }}
        >
          <DialogObject
            kind="inventory"
            label="Group"
            name={leaving.name}
            detail={`${host.name} leaves it`}
          />
        </ConfirmModal>
      )}
    </>
  );
}

/** How a membership came about: through a child group (–), the sources that made it, or direct. */
export function MembershipOrigin({
  via,
  sources,
}: {
  via?: string;
  sources: { id: string; name: string }[] | null;
}) {
  if (via) return <span className="glodrik-muted">–</span>;
  if (sources)
    return (
      <span className="glodrik-tags">
        {sources.map((s) => (
          <span key={s.id} className="glodrik-tag glodrik-mono">
            {s.name}
          </span>
        ))}
      </span>
    );
  return <span className="glodrik-muted">Direct</span>;
}
