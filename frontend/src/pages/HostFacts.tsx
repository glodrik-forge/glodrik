// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A host page's Facts tab: its facts as the last job with the fact cache stored them (when, by which job, whether
 * jobs still get them), the few that tell what the host is, all of them as a tree to search, and what jobs changed. */

import {
  Button,
  EmptyState,
  EmptyStateBody,
  SearchInput,
  TreeView,
  type TreeViewDataItem,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { Link } from "react-router";
import { api, can, type Host, type HostFactChange, type HostFacts, type Inventory } from "../api";
import { ConfirmModal, DialogObject } from "../components/ConfirmModal";
import { CopyButton } from "../components/CopyButton";
import { Card, Row } from "../components/DetailCard";
import { formatAgo, formatTime } from "../components/format";
import { useLoad } from "../components/useLoad";
import { type FactNode, factSummary, factText, factTree, leafCount } from "../facts";

function treeData(nodes: FactNode[], expanded: boolean): TreeViewDataItem[] {
  return nodes.map((n) => ({
    id: n.id,
    name: n.children ? (
      <span className="glodrik-mono">{n.key}</span>
    ) : (
      <span className="glodrik-mono">
        {n.key}: <span className="glodrik-muted">{n.value}</span>
      </span>
    ),
    ...(n.children && { children: treeData(n.children, expanded), defaultExpanded: expanded }),
  }));
}

function jobLink(id: string | null, number: number | null) {
  return id && number !== null ? (
    <Link to={`/jobs/${id}`}>Job #{number}</Link>
  ) : (
    "a job since removed"
  );
}

export function HostFactsTab({ inventory, host }: { inventory: Inventory; host: Host }) {
  const base = `/inventories/${inventory.id}/hosts/${host.id}`;
  const facts = useLoad((s) => api.get<HostFacts>(`${base}/facts`, s), [base]);
  const changes = useLoad((s) => api.get<HostFactChange[]>(`${base}/fact-changes`, s), [base]);
  const [query, setQuery] = useState("");
  const [clearing, setClearing] = useState(false);
  const f = facts.data?.facts;
  const tree = useMemo(() => (f ? factTree(f, query) : []), [f, query]);
  const json = useMemo(() => (f ? JSON.stringify(f, null, 2) : ""), [f]);
  if (!facts.data || !changes.data) return null;
  const d = facts.data;
  const mayEdit = can(inventory, "edit");
  return (
    <div className="glodrik-project-details">
      {f && d.gathered_at ? (
        <div className="glodrik-card-grid glodrik-card-grid-even">
          <Card
            title="Summary"
            action={
              mayEdit && (
                <Button variant="link" isInline onClick={() => setClearing(true)}>
                  Clear facts
                </Button>
              )
            }
          >
            <Row term="Gathered">
              <span>
                <span title={formatTime(d.gathered_at)}>{formatAgo(d.gathered_at)}</span> by{" "}
                {jobLink(d.job_id, d.job_number)}
                {d.expired && (
                  <>
                    {" "}
                    <span
                      className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral"
                      title={`Older than ${d.max_age_hours} hours: jobs don't get them`}
                    >
                      Expired
                    </span>
                  </>
                )}
              </span>
            </Row>
            {factSummary(f).map(([term, value]) => (
              <Row key={term} term={term}>
                <span className="glodrik-mono">{value}</span>
              </Row>
            ))}
          </Card>
          <Card
            title="All facts"
            subtitle={query ? `${leafCount(tree)} found` : undefined}
            action={<CopyButton text={json} label="Facts" />}
            after={
              <div className="glodrik-facts">
                <SearchInput
                  aria-label="Search facts"
                  placeholder="Search names and values"
                  value={query}
                  onChange={(_e, v) => setQuery(v)}
                  onClear={() => setQuery("")}
                />
                {tree.length ? (
                  <TreeView
                    key={query ? `q:${query}` : "all"}
                    data={treeData(tree, query !== "")}
                    hasGuides
                    className="glodrik-tree glodrik-facts-tree"
                    aria-label="Facts"
                  />
                ) : (
                  <span className="glodrik-muted">None match</span>
                )}
              </div>
            }
          />
        </div>
      ) : (
        <EmptyState titleText="No facts" headingLevel="h2">
          <EmptyStateBody>
            Enable facts gathering in templates
          </EmptyStateBody>
        </EmptyState>
      )}
      <Card
        title="Changes"
        after={
          changes.data.length ? (
            <div className="glodrik-fact-changes">
              {changes.data.map((c) => (
                <section key={c.id} aria-label={`Changes by job ${c.job_number ?? ""}`}>
                  <div className="glodrik-muted">
                    <span title={formatTime(c.time)}>{formatAgo(c.time)}</span> ·{" "}
                    {jobLink(c.job_id, c.job_number)}
                  </div>
                  <Table variant="compact" aria-label="Changed facts">
                    <Thead>
                      <Tr>
                        <Th>Fact</Th>
                        <Th>Before</Th>
                        <Th>After</Th>
                      </Tr>
                    </Thead>
                    <Tbody>
                      {c.changes.map((x) =>
                        x.more ? (
                          <Tr key="more">
                            <Td colSpan={3} className="glodrik-muted">
                              {x.more} more
                            </Td>
                          </Tr>
                        ) : (
                          <Tr key={x.path}>
                            <Td className="glodrik-mono">{x.path}</Td>
                            <Td className="glodrik-mono">
                              {x.before === null ? (
                                <span className="glodrik-muted">–</span>
                              ) : (
                                factText(x.before)
                              )}
                            </Td>
                            <Td className="glodrik-mono">
                              {x.after === null ? (
                                <span className="glodrik-muted">–</span>
                              ) : (
                                factText(x.after)
                              )}
                            </Td>
                          </Tr>
                        ),
                      )}
                    </Tbody>
                  </Table>
                </section>
              ))}
            </div>
          ) : (
            <span className="glodrik-muted">None yet</span>
          )
        }
      />
      {clearing && (
        <ConfirmModal
          title="Clear facts?"
          confirm="Clear facts"
          onClose={() => setClearing(false)}
          action={() => api.delete(`${base}/facts`)}
          onDone={() => {
            setClearing(false);
            facts.reload();
          }}
        >
          <DialogObject kind="host" label="Host" name={host.name} />
        </ConfirmModal>
      )}
    </div>
  );
}
