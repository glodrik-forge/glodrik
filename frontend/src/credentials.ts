// Which machine credential a host gets in a template's jobs, and where it comes from: the host, its groups
// (the last in Ansible's merge order that has one), the template, the team's default, the organization's
// default (docs: design/credentials-and-jump-hosts.md). Same order as glodrik-worker's spec.resolve.
import type { Group, Host } from "./api";
import { hostGroups } from "./groups";

export type CredentialFrom = "host" | "group" | "template" | "team" | "organization" | "none";

export interface ResolvedCredential {
  credentialId: string | null;
  from: CredentialFrom;
  /** The group it comes from (from "group"). */
  group?: string;
}

/** The job's default: the template's credential, else the team's default, else the organization's. */
export function defaultCredential(template: string | null, team: string | null, organization: string | null): ResolvedCredential {
  if (template) return { credentialId: template, from: "template" };
  if (team) return { credentialId: team, from: "team" };
  if (organization) return { credentialId: organization, from: "organization" };
  return { credentialId: null, from: "none" };
}

export function resolveCredential(host: Host, groups: Group[], fallback: ResolvedCredential): ResolvedCredential {
  if (host.credential_id) return { credentialId: host.credential_id, from: "host" };
  const withOne = hostGroups(host.name, groups).filter((g) => g.group.credential_id);
  const last = withOne[withOne.length - 1];
  if (last) return { credentialId: last.group.credential_id, from: "group", group: last.group.name };
  return fallback;
}

/** How each source reads, in the order it applies. */
export const FROM_LABEL: Record<CredentialFrom, string> = {
  host: "host", group: "group", template: "template", team: "team default", organization: "organization default",
  none: "none",
};
