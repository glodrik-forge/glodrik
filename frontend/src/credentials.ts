// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Credential kinds: what each holds and is for, its secrets' labels, and where one is used (docs:
// design/credentials-and-jump-hosts.md). Shared by the credentials list, form and page.
import {
  CREDENTIAL_KINDS,
  type Credential,
  type CredentialKind,
  type CredentialUse,
  type Organization,
  type Team,
} from "./api";

/** The credential kinds whose variables and files go into a job's environment: an inventory source's
 * credentials, a template's application credentials. */
export const ENVIRONMENT_KINDS: CredentialKind[] = [
  "netbox",
  "foreman",
  "aws",
  "checkmk",
  "environment",
];

/** The kinds as menu options, by name: the form's Type and the list's Type filter. */
export const KIND_OPTIONS = Object.entries(CREDENTIAL_KINDS)
  .map(([value, label]) => ({ value, label }))
  .sort((a, b) => a.label.localeCompare(b.label));

export const SECRETS = {
  ssh_private_key: "SSH private key",
  password: "Password",
  become_password: "Become password",
  ssh_key_passphrase: "Key passphrase",
} as const;
export type SecretField = keyof typeof SECRETS;

/** Each kind's secrets, in the form's order. */
export const SECRET_FIELDS: Record<CredentialKind, SecretField[]> = {
  ssh: ["ssh_private_key", "ssh_key_passphrase", "password", "become_password"],
  scm: ["ssh_private_key", "ssh_key_passphrase", "password"],
  proxy: ["password"],
  ca: [],
  galaxy: ["password"],
  netbox: ["password"],
  foreman: ["password"],
  aws: ["password"],
  checkmk: ["password"],
  environment: [],
  smtp: ["password"],
  entra: ["password"],
  vault: ["password"],
  registry: ["password"],
};

/** What a kind is for: the Type's help. */
export const KIND_HELP: Record<CredentialKind, string> = {
  ssh: "Logs in to hosts; set on hosts and groups, a template or as a default.",
  scm: "Fetches git projects: a token or password for HTTPS, or an SSH key.",
  proxy:
    "An HTTP(S) proxy, with a login if it needs one. Projects and inventory sources choose it.",
  ca: "Certificate authorities for servers with a private CA, added to the EE's. Not secret: everyone who can see the credential sees them.",
  galaxy:
    "A Galaxy server, an Automation Hub or another Glodrik's Library: for projects' requirements files (organizations list theirs, in order) and remote sources.",
  netbox:
    "A NetBox server for inventory sources and templates, given to the job as NETBOX_API and NETBOX_TOKEN.",
  foreman:
    "A Foreman or Red Hat Satellite server for inventory sources and templates, given to the job as FOREMAN_SERVER, FOREMAN_USER and FOREMAN_PASSWORD.",
  aws: "An access key for inventory sources and templates, given to the job as AWS_ACCESS_KEY_ID and AWS_SECRET_ACCESS_KEY.",
  checkmk:
    "A Checkmk site for inventory sources and templates, given to the job as CHECKMK_VAR_SERVER_URL, CHECKMK_VAR_SITE, CHECKMK_VAR_API_USER and CHECKMK_VAR_API_SECRET.",
  environment:
    "Variables and files for inventory sources and templates, such as API tokens, cloud keys or a kubeconfig.",
  smtp: "A mail server notifications are sent through, with a login if it needs one.",
  entra:
    "An app registered in Microsoft Entra ID: Teams notifiers send its token to Workflows that only accept your tenant.",
  vault:
    "An Ansible Vault password for templates and test runs. What it decrypts in the project is masked in the jobs' output.",
  registry: "A container registry's login: workers pull execution environments' images with it.",
};

/** The title of the card with a kind's settings, in the form and on the page. */
export const KIND_CARD: Record<CredentialKind, string> = {
  ssh: "Login",
  scm: "Login",
  proxy: "Proxy",
  ca: "Certificates",
  galaxy: "Server",
  netbox: "Server",
  foreman: "Server",
  aws: "Access key",
  checkmk: "Site",
  environment: "Variables and files",
  smtp: "Mail server",
  entra: "App registration",
  vault: "Vault",
  registry: "Registry",
};

/** Kinds whose password is a token. */
const TOKEN_KINDS: CredentialKind[] = ["galaxy", "netbox"];

export function secretLabel(kind: CredentialKind, f: SecretField): string {
  if (f !== "password") return SECRETS[f];
  if (kind === "entra") return "Client secret";
  if (kind === "aws") return "Secret access key";
  if (kind === "checkmk") return "Automation secret";
  if (kind === "vault") return "Vault password";
  if (kind === "registry") return "Password or token";
  return TOKEN_KINDS.includes(kind) ? "Token" : SECRETS[f];
}

/** What a kind's username is called. */
export const usernameLabel = (kind: CredentialKind) =>
  kind === "aws" ? "Access key ID" : kind === "checkmk" ? "Automation user" : "Username";

/** Secrets a kind can't do without. */
export const secretRequired = (kind: CredentialKind, f: SecretField) =>
  f === "password" &&
  ["netbox", "foreman", "aws", "checkmk", "entra", "vault", "registry"].includes(kind);

export function isSet(c: Credential, f: SecretField): boolean {
  return {
    ssh_private_key: c.has_ssh_private_key,
    password: c.has_password,
    become_password: c.has_become_password,
    ssh_key_passphrase: c.has_ssh_key_passphrase,
  }[f];
}

/** What a list row says about a credential besides its name and type. */
export function credentialSummary(c: Credential, certificates: number): string {
  if (c.url) return `${c.url}${c.username ? ` (${c.username})` : ""}`;
  if (c.kind === "ca") return `${certificates} certificate${certificates === 1 ? "" : "s"}`;
  if (c.kind === "environment") {
    const n = c.environment?.length ?? 0;
    return `${n} entr${n === 1 ? "y" : "ies"}`;
  }
  if (c.kind === "vault") return `Vault ID ${c.username || "default"}`;
  return c.username || "–";
}

export const USE_KINDS: Record<string, string> = {
  organization: "Organization",
  team: "Team",
  project: "Project",
  template: "Template",
  inventory_source: "Inventory source",
  host: "Host",
  group: "Group",
  execution_environment: "Execution environment",
  notifier: "Notifier",
};

/** Where a place that uses a credential opens. */
export function placeLink(u: CredentialUse): string {
  switch (u.kind) {
    case "organization":
      return "/organization";
    case "team":
      return `/templates?team=${u.id}`;
    case "project":
      return `/projects/${u.id}`;
    case "template":
      return `/templates/${u.id}`;
    case "inventory_source":
      return `/inventories/${u.inventory_id}?tab=sources`;
    case "host":
      return `/inventories/${u.inventory_id}/hosts/${u.id}`;
    case "group":
      return `/inventories/${u.inventory_id}?tab=groups`;
    case "execution_environment":
      return `/environments/${u.id}`;
    case "notifier":
      return `/notifications/${u.id}`;
    default:
      return "/notifications";
  }
}

/** A vault credential's vault ID: Ansible's "default" without one. */
export const vaultIdOf = (c: Pick<Credential, "username">) => c.username || "default";

/** A default vault credential a job also gets, and whose default it is. */
export interface InheritedVault {
  id: string;
  from: "team" | "organization";
}

/** The defaults a job gets besides its own vault credentials (docs: design/vault.md): its team's, then its
 * organization's, each for a vault ID nothing before it has. One the user can't see counts as its own vault ID. */
export function inheritedVaults(
  own: string[],
  defaults: { from: InheritedVault["from"]; ids: string[] }[],
  byId: Map<string, Credential>,
): InheritedVault[] {
  const taken = new Set(own.map((id) => (byId.get(id) ? vaultIdOf(byId.get(id)!) : id)));
  const out: InheritedVault[] = [];
  for (const { from, ids } of defaults) {
    for (const id of ids) {
      const key = byId.get(id) ? vaultIdOf(byId.get(id)!) : id;
      if (taken.has(key)) continue;
      taken.add(key);
      out.push({ id, from });
    }
  }
  return out;
}

/** A team's and its organization's default vault credentials, in the order they apply (inheritedVaults). */
export function vaultDefaults(
  team: Pick<Team, "default_vault_credential_ids"> | null | undefined,
  org: Pick<Organization, "default_vault_credential_ids"> | null | undefined,
): { from: InheritedVault["from"]; ids: string[] }[] {
  return [
    { from: "team", ids: team?.default_vault_credential_ids ?? [] },
    { from: "organization", ids: org?.default_vault_credential_ids ?? [] },
  ];
}
