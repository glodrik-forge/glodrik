// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A host's facts on its Facts tab (pages/HostFacts.tsx): the few that tell what it is, and all of them as a tree to
 * search. Linux and Windows hosts name some facts differently; a row shows when its facts exist. */

type Facts = Record<string, unknown>;

const str = (v: unknown): string | null =>
  typeof v === "string" && v.trim() ? v : typeof v === "number" ? String(v) : null;

/** A fact's value as text: strings as they are, everything else as JSON. */
export function factText(v: unknown): string {
  if (typeof v === "string") return v;
  if (v === undefined) return "";
  return JSON.stringify(v);
}

function memory(mb: unknown): string | null {
  if (typeof mb !== "number" || mb <= 0) return null;
  return mb >= 1024 ? `${(mb / 1024).toFixed(1).replace(/\.0$/, "")} GiB` : `${mb} MiB`;
}

function addresses(f: Facts): string | null {
  const all = [f.ansible_all_ipv4_addresses, f.ansible_all_ipv6_addresses]
    .flatMap((x) => (Array.isArray(x) ? x : []))
    .filter((x): x is string => typeof x === "string" && !x.startsWith("fe80:"));
  return all.length ? all.join(", ") : null;
}

function system(f: Facts): string | null {
  const windows = str(f.ansible_os_name);
  if (windows) return windows;
  const name = str(f.ansible_distribution);
  if (!name) return null;
  const version = str(f.ansible_distribution_version);
  return version && version !== "NA" ? `${name} ${version}` : name;
}

function virtualization(f: Facts): string | null {
  const type = str(f.ansible_virtualization_type);
  const role = str(f.ansible_virtualization_role);
  if (!type || type === "NA") return null;
  return role && role !== "NA" ? `${type} (${role})` : type;
}

/** The facts that tell what the host is: [term, value], those it has. */
export function factSummary(f: Facts): [string, string][] {
  const cpus = str(f.ansible_processor_vcpus) ?? str(f.ansible_processor_count);
  const rows: [string, string | null][] = [
    ["Operating system", system(f)],
    ["Kernel", str(f.ansible_kernel)],
    ["Architecture", str(f.ansible_architecture)],
    ["CPUs", cpus],
    ["Memory", memory(f.ansible_memtotal_mb)],
    ["FQDN", str(f.ansible_fqdn)],
    ["IP addresses", addresses(f)],
    ["Virtualization", virtualization(f)],
    ["Python", str(f.ansible_python_version)],
  ];
  return rows.filter((r): r is [string, string] => r[1] !== null);
}

/** One node of the facts tree: a dict's or list's entry; leaves have a value. */
export interface FactNode {
  id: string;
  key: string;
  value?: string;
  children?: FactNode[];
}

/** The facts as a tree, sorted by name; with a query, only the entries whose path or value hold it (case ignored),
 * with the branches leading to them. */
export function factTree(f: Facts, query = ""): FactNode[] {
  const q = query.trim().toLowerCase();
  const walk = (value: unknown, key: string, path: string): FactNode | null => {
    const hit = !q || path.toLowerCase().includes(q);
    if (value !== null && typeof value === "object") {
      const entries = Array.isArray(value)
        ? value.map((v, i) => [String(i), v] as const)
        : Object.entries(value as Facts).sort(([a], [b]) => a.localeCompare(b));
      const children = entries
        .map(([k, v]) => walk(v, k, `${path}.${k}`))
        .filter((n): n is FactNode => n !== null);
      return children.length || hit ? { id: path, key, children } : null;
    }
    const text = factText(value);
    return hit || text.toLowerCase().includes(q) ? { id: path, key, value: text } : null;
  };
  return Object.keys(f)
    .sort((a, b) => a.localeCompare(b))
    .map((k) => walk(f[k], k, k))
    .filter((n): n is FactNode => n !== null);
}

/** How many leaves a tree has: the search's count. */
export function leafCount(nodes: FactNode[]): number {
  return nodes.reduce((n, x) => n + (x.children ? leafCount(x.children) : 1), 0);
}
