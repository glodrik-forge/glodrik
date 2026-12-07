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

/** A gateway as a choice in a menu: name, address and owner. */
export function gatewayOption(g: Gateway, ownerLabel: (g: Gateway) => string) {
  return { value: g.id, label: `${g.name}: ${g.address} (${ownerLabel(g)})` };
}
