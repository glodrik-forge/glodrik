// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Copying an object (components/CopyModal.tsx): where the API makes the copy, the page that opens it, and what
 * the copy has, for each kind that can be copied. */

export type CopyKind =
  | "template"
  | "inventory"
  | "project"
  | "credential"
  | "gateway"
  | "execution_environment"
  | "notifier";

const STAYS = "Schedules, permissions and notifications stay with the original.";

export const COPIES: Record<
  CopyKind,
  { label: string; api: string; page: (id: string) => string; note: string }
> = {
  template: {
    label: "template",
    api: "/templates",
    page: (id) => `/templates/${id}`,
    note: `With its settings, prompts and survey. ${STAYS}`,
  },
  inventory: {
    label: "inventory",
    api: "/inventories",
    page: (id) => `/inventories/${id}`,
    note: `With its hosts, groups, variables and sources as they are now. ${STAYS}`,
  },
  project: {
    label: "project",
    api: "/projects",
    page: (id) => `/projects/${id}`,
    note: "With its source and settings; a Git copy syncs once. Webhook secrets, schedules, permissions and notifications stay with the original.",
  },
  credential: {
    label: "credential",
    api: "/credentials",
    page: (id) => `/credentials/${id}`,
    note: "With its settings and stored secrets. Permissions stay with the original.",
  },
  gateway: {
    label: "gateway",
    api: "/gateways",
    page: (id) => `/topology/gateways/${id}/edit`,
    note: "With its address, port and route, or a group's members.",
  },
  execution_environment: {
    label: "execution environment",
    api: "/execution-environments",
    page: (id) => `/environments/${id}`,
    note: "With its image, pull policy and registry login. Permissions stay with the original.",
  },
  notifier: {
    label: "notifier",
    api: "/notifiers",
    page: (id) => `/notifications/${id}`,
    note: "With its settings, recipients and webhook URL. Its subscriptions and permissions stay with the original.",
  },
};

/** A copy's suggested name. */
export function copyName(name: string): string {
  return `${name} (copy)`;
}
