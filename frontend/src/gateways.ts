// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Gateways (jump hosts) in forms: the gateway form (pages/GatewayForm.tsx) and where hosts, groups and other
 * gateways choose one (docs: design/credentials-and-jump-hosts.md). Gateways have no page of their own: they're
 * listed on the topology's Gateways tab. */
import { can, type Gateway, usableBy } from "./api";

/** A host name or IP address, as the API takes it (schemas.ADDRESS_RE). */
export const GATEWAY_ADDRESS = /^[A-Za-z0-9.:_-]{1,253}$/;

export function validPort(text: string): boolean {
  const n = Number(text.trim());
  return /^\d+$/.test(text.trim()) && n >= 1 && n <= 65535;
}

/** The topology's Gateways tab, with the gateway chosen if one is given. */
export function gatewaysUrl(id?: string): string {
  const q: Record<string, string> = { tab: "gateways" };
  if (id) q.component = `gateway:${id}`;
  return `/topology?${new URLSearchParams(q)}`;
}

/** The gateways an object owned by owner (a team's id, null: the organization's) may choose: those the user may
 * use and the owner may refer to, and the one set now (current) in any case; never the object itself (except). */
export function choosableGateways(
  all: Gateway[],
  owner: string | null | undefined,
  current?: string | null,
  except?: string,
): Gateway[] {
  return all.filter(
    (g) => g.id !== except && ((can(g, "use") && usableBy(g, owner)) || g.id === current),
  );
}

/** The gateways a gateway group may have as members: gateways (groups don't nest) as choosableGateways offers
 * them, and those it has now (current) in any case. */
export function choosableMembers(
  all: Gateway[],
  owner: string | null | undefined,
  current: string[],
  except?: string,
): Gateway[] {
  return all.filter(
    (g) =>
      g.kind !== "group" &&
      g.id !== except &&
      ((can(g, "use") && usableBy(g, owner)) || current.includes(g.id)),
  );
}

/** Where a gateway is: address:port; for a group how many members it has. */
export function gatewayTarget(
  g: Pick<Gateway, "kind" | "address" | "port" | "member_ids">,
): string {
  if (g.kind === "group") {
    const n = g.member_ids.length;
    return `group of ${n} ${n === 1 ? "gateway" : "gateways"}`;
  }
  return `${g.address}:${g.port}`;
}

/** A gateway as a choice in a menu: name and address (a group: its size), its owner as the tag. */
export function gatewayOption(g: Gateway, ownerTag: (g: Gateway) => string) {
  const where = g.kind === "group" ? gatewayTarget(g) : g.address;
  return { value: g.id, label: `${g.name}: ${where}`, badge: ownerTag(g) };
}

/** A gateway on the topology: what the map and the Gateways tab need to place it. */
export interface GatewayNode {
  id: string;
  name: string;
  kind?: "gateway" | "group";
  via_id: string | null;
  member_ids?: string[];
  status?: string;
}

/** How many gateways stand between the workers and this one: 0 for those they connect to directly; a group is as
 * deep as its deepest member. */
export function gatewayDepth(g: GatewayNode, all: GatewayNode[], seen = new Set<string>()): number {
  if (seen.has(g.id)) return 0;
  const next = new Set(seen).add(g.id);
  const byId = (id: string) => all.find((x) => x.id === id);
  if (g.kind === "group") {
    return Math.max(
      0,
      ...(g.member_ids ?? []).map((id) => {
        const m = byId(id);
        return m ? gatewayDepth(m, all, next) : 0;
      }),
    );
  }
  const via = g.via_id ? byId(g.via_id) : undefined;
  if (!via) return 0;
  return 1 + gatewayDepth(via, all, next);
}

/** The gateways a line on the map comes from to g: the one it's reached through, or each member of that group. */
export function reachedFrom(g: GatewayNode, all: GatewayNode[]): string[] {
  const via = g.via_id ? all.find((x) => x.id === g.via_id) : undefined;
  if (!via) return [];
  return via.kind === "group" ? (via.member_ids ?? []) : [via.id];
}

/** A group's members with their states, and how many are reachable (ok or warning) of those checked. */
export function groupMembers(g: GatewayNode, all: GatewayNode[]) {
  const members = (g.member_ids ?? []).map(
    (id) => all.find((x) => x.id === id) ?? { id, name: "one you can't see", via_id: null },
  );
  const checked = members.filter((m) => m.status && m.status !== "off");
  const up = checked.filter((m) => m.status === "ok" || m.status === "warning").length;
  return { members, up, checked: checked.length };
}

/** The gateway groups g is a member of. */
export function groupsOf<T extends GatewayNode>(g: { id: string }, all: T[]): T[] {
  return all.filter((x) => x.kind === "group" && (x.member_ids ?? []).includes(g.id));
}
