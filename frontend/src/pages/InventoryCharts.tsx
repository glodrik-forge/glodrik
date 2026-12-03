// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The charts above an inventory's Hosts and Groups tabs (docs: design/inventory-sources.md, "UI"), as the
 * credentials list's: each counts what the list's other filters leave, and its legend sets its own filter. */

import type { Group } from "../api";
import { ChartCard, HBars, Legend, ShareBar, statusColors, useChartTokens } from "../charts";
import { type EntryOrigin, LAST_RESULT_LABELS, type LastResult, ORIGIN_LABELS } from "../sources";

const plural = (n: number, noun: string) => `${n} ${noun}${n === 1 ? "" : "s"}`;
/** How many groups the size chart names; the rest aren't drawn. */
const LARGEST = 8;

/** Hosts or groups by where they come from: direct, from sources, or both. */
export function OriginCard({
  origins,
  noun,
  chosen,
  onSelect,
}: {
  origins: EntryOrigin[];
  noun: "host" | "group";
  chosen: string[];
  onSelect: (k: string) => void;
}) {
  const t = useChartTokens();
  const colors: Record<EntryOrigin, string> = {
    direct: t.accent,
    sourced: t.infra,
    both: t.infraP95,
  };
  const parts = (Object.keys(ORIGIN_LABELS) as EntryOrigin[]).map((k) => ({
    key: k,
    label: ORIGIN_LABELS[k],
    color: colors[k],
    value: origins.filter((o) => o === k).length,
  }));
  return (
    <ChartCard title="Origin" subtitle={plural(origins.length, noun)}>
      <div className="glodrik-share">
        <ShareBar
          parts={parts}
          label={`${noun[0]!.toUpperCase()}${noun.slice(1)}s by where they come from`}
          onPartClick={onSelect}
        />
        <Legend
          direction="row"
          label={`Where the ${noun}s come from: filter the list`}
          selected={chosen}
          items={parts}
          onSelect={onSelect}
        />
      </div>
    </ChartCard>
  );
}

/** Hosts by their latest result on the inventory (GET /inventories/{id}/host-results). */
export function LastResultCard({
  results,
  chosen,
  onSelect,
}: {
  results: LastResult[];
  chosen: string[];
  onSelect: (k: string) => void;
}) {
  const t = useChartTokens();
  const colors: Record<string, string> = { ...statusColors(t), none: t.neutral };
  const parts = (Object.keys(LAST_RESULT_LABELS) as LastResult[]).map((k) => ({
    key: k,
    label: LAST_RESULT_LABELS[k],
    color: colors[k]!,
    value: results.filter((r) => r === k).length,
  }));
  return (
    <ChartCard title="Last result" subtitle={plural(results.length, "host")}>
      <div className="glodrik-share">
        <ShareBar
          parts={parts}
          label="Hosts by their latest result on this inventory"
          onPartClick={onSelect}
        />
        <Legend
          direction="row"
          label="Hosts by their latest result: filter the list"
          selected={chosen}
          items={parts}
          onSelect={onSelect}
        />
      </div>
    </ChartCard>
  );
}

/** The groups with the most hosts (their own, not their children's); a bar narrows the list to that group. */
export function LargestGroupsCard({
  groups,
  chosen,
  onSelect,
}: {
  groups: Group[];
  chosen: string | null;
  onSelect: (name: string) => void;
}) {
  const t = useChartTokens();
  const largest = [...groups]
    .filter((g) => g.hosts.length > 0)
    .sort((a, b) => b.hosts.length - a.hosts.length || a.name.localeCompare(b.name))
    .slice(0, LARGEST);
  return (
    <ChartCard title="Largest groups" subtitle={`of ${plural(groups.length, "group")}`}>
      {largest.length ? (
        <HBars
          label="Hosts per group, the largest first; select one to filter the list"
          categories={largest.map((g) => g.name)}
          series={[
            {
              key: "hosts",
              label: "Hosts",
              color: t.infra,
              data: largest.map((g) => g.hosts.length),
            },
          ]}
          height={Math.max(80, largest.length * 26)}
          onBarClick={(i) => {
            const g = largest[i];
            if (g) onSelect(g.name);
          }}
          chosen={largest.flatMap((g, i) => (g.name === chosen ? [i] : []))}
        />
      ) : (
        <p className="glodrik-muted">No group holds hosts</p>
      )}
    </ChartCard>
  );
}
