// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** One icon and one colour (tone) per kind of object, wherever a kind is shown: the navigation, search and
 * content. A kind's icon and tone are chosen here only, so they can't differ between places. */

import ArchiveIcon from "@patternfly/react-icons/dist/esm/icons/archive-icon";
import BellIcon from "@patternfly/react-icons/dist/esm/icons/bell-icon";
import BookIcon from "@patternfly/react-icons/dist/esm/icons/book-icon";
import BoxesIcon from "@patternfly/react-icons/dist/esm/icons/boxes-icon";
import BuildingIcon from "@patternfly/react-icons/dist/esm/icons/building-icon";
import CertificateIcon from "@patternfly/react-icons/dist/esm/icons/certificate-icon";
import ClipboardListIcon from "@patternfly/react-icons/dist/esm/icons/clipboard-list-icon";
import CloudDownloadAltIcon from "@patternfly/react-icons/dist/esm/icons/cloud-download-alt-icon";
import CloudIcon from "@patternfly/react-icons/dist/esm/icons/cloud-icon";
import CodeIcon from "@patternfly/react-icons/dist/esm/icons/code-icon";
import CubeIcon from "@patternfly/react-icons/dist/esm/icons/cube-icon";
import CubesIcon from "@patternfly/react-icons/dist/esm/icons/cubes-icon";
import DesktopIcon from "@patternfly/react-icons/dist/esm/icons/desktop-icon";
import EnvelopeIcon from "@patternfly/react-icons/dist/esm/icons/envelope-icon";
import ExchangeAltIcon from "@patternfly/react-icons/dist/esm/icons/exchange-alt-icon";
import FileCodeIcon from "@patternfly/react-icons/dist/esm/icons/file-code-icon";
import HashtagIcon from "@patternfly/react-icons/dist/esm/icons/hashtag-icon";
import IdBadgeIcon from "@patternfly/react-icons/dist/esm/icons/id-badge-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LayerGroupIcon from "@patternfly/react-icons/dist/esm/icons/layer-group-icon";
import MonitoringIcon from "@patternfly/react-icons/dist/esm/icons/monitoring-icon";
import CalendarIcon from "@patternfly/react-icons/dist/esm/icons/outlined-calendar-alt-icon";
import FolderIcon from "@patternfly/react-icons/dist/esm/icons/outlined-folder-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import RouteIcon from "@patternfly/react-icons/dist/esm/icons/route-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import ShieldAltIcon from "@patternfly/react-icons/dist/esm/icons/shield-alt-icon";
import SitemapIcon from "@patternfly/react-icons/dist/esm/icons/sitemap-icon";
import SyncAltIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import UserFriendsIcon from "@patternfly/react-icons/dist/esm/icons/user-friends-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import WarehouseIcon from "@patternfly/react-icons/dist/esm/icons/warehouse-icon";
import { type ComponentType, createElement } from "react";
import type { CredentialKind, Notifier, SearchKind } from "./api";

/** The colour families (theme.css --glodrik-kind-*): blue for automation (what runs), teal for infrastructure
 * (where and with what it runs), copper for the Library (the content jobs install), neutral silver for
 * administration and utilities. */
export type KindTone = "automation" | "infra" | "library" | "admin";

/** The kinds with an icon: the searchable ones, schedules (their form's title), notifiers, the organization, its
 * teams and groups, and users. */
export type IconKind =
  | SearchKind
  | "schedule"
  | "remote_source"
  | "notifier"
  | "gateway"
  | "organization"
  | "team"
  | "group"
  | "user";

export const KIND_TONES: Record<IconKind, KindTone> = {
  template: "automation",
  project: "automation",
  job: "automation",
  schedule: "automation",
  namespace: "library",
  collection: "library",
  role: "library",
  remote_source: "library",
  inventory: "infra",
  host: "infra",
  credential: "infra",
  execution_environment: "infra",
  notifier: "infra",
  gateway: "infra",
  organization: "admin",
  team: "admin",
  group: "admin",
  user: "admin",
};

/** An object's tone by its type, also for types without an icon (a folder: the automation blue, as the workspace). */
export const scopeTone = (type: string): KindTone => KIND_TONES[type as IconKind] ?? "automation";

/** An icon in its tone's colour (theme.css .glodrik-tone-*). */
export const toneClass = (tone: KindTone) => `glodrik-tone-${tone}`;

export const KIND_ICONS: Record<IconKind, typeof CubeIcon> = {
  template: LayerGroupIcon,
  project: FolderIcon,
  inventory: ServerIcon,
  host: DesktopIcon,
  credential: KeyIcon,
  execution_environment: CubeIcon,
  job: PlayIcon,
  schedule: CalendarIcon,
  namespace: BookIcon,
  collection: ArchiveIcon,
  role: CubesIcon,
  remote_source: CloudDownloadAltIcon,
  notifier: BellIcon,
  gateway: RouteIcon,
  organization: BuildingIcon,
  team: UsersIcon,
  group: UserFriendsIcon,
  user: UserIcon,
};

/** One icon per notifier type, wherever a notifier shows (its page, links, menus, lists, a place's Notifications
 * tab): generic icons, not the services' logos (their brand rules forbid recolouring them). In the infrastructure
 * tone, like the kind; the navigation has the kind's bell. */
type Toned = ComponentType<{ className?: string }>;

/** A kind's icon in its tone, as the navigation shows it, for what takes an icon component and colours it
 * itself otherwise (EmptyState's icon). One component per kind, made once. */
const toned = (kind: IconKind): Toned => {
  const Icon = KIND_ICONS[kind];
  const tone = toneClass(KIND_TONES[kind]);
  return (props) =>
    createElement(Icon, {
      ...props,
      className: props.className ? `${props.className} ${tone}` : tone,
    });
};
const TONED_ICONS = Object.fromEntries(
  (Object.keys(KIND_ICONS) as IconKind[]).map((kind) => [kind, toned(kind)]),
) as Record<IconKind, Toned>;
export const tonedIcon = (kind: IconKind): Toned => TONED_ICONS[kind];

export const NOTIFIER_ICONS: Record<Notifier["kind"], typeof CubeIcon> = {
  email: EnvelopeIcon,
  teams: UsersIcon,
  slack: HashtagIcon,
};
export const notifierIcon = (kind?: string) =>
  NOTIFIER_ICONS[kind as Notifier["kind"]] ?? KIND_ICONS.notifier;

/** A run's icon and tone wherever it shows (a jobs list's row, a job's heading, the cancel dialog): a sync has the
 * sync icon (an inventory's in the infrastructure tone), every other run the job's. */
export function runIcon(j: { kind: string }): { Icon: typeof CubeIcon; tone: KindTone } {
  if (j.kind === "library_import") return { Icon: ArchiveIcon, tone: KIND_TONES.collection };
  if (j.kind === "library_sync") return { Icon: SyncAltIcon, tone: KIND_TONES.remote_source };
  if (j.kind === "project_sync" || j.kind === "inventory_sync") {
    return {
      Icon: SyncAltIcon,
      tone: j.kind === "inventory_sync" ? KIND_TONES.inventory : KIND_TONES.project,
    };
  }
  return { Icon: KIND_ICONS.job, tone: KIND_TONES.job };
}

/** A template's survey and its sections (the survey map), in the automation tone. */
export const SurveyIcon = ClipboardListIcon;

/** One icon per credential type, wherever a credential shows (its page, links, menus, lists, search); the
 * navigation and a credential of unknown type have the kind's key. In the infrastructure tone, like the kind. */
export const CREDENTIAL_ICONS: Record<CredentialKind, typeof CubeIcon> = {
  ssh: KeyIcon,
  scm: CodeIcon,
  proxy: ExchangeAltIcon,
  ca: CertificateIcon,
  galaxy: BoxesIcon,
  netbox: SitemapIcon,
  foreman: ServerIcon,
  aws: CloudIcon,
  checkmk: MonitoringIcon,
  environment: FileCodeIcon,
  smtp: EnvelopeIcon,
  entra: IdBadgeIcon,
  vault: ShieldAltIcon,
  registry: WarehouseIcon,
};

export const credentialIcon = (kind: string | null | undefined): typeof CubeIcon =>
  CREDENTIAL_ICONS[kind as CredentialKind] ?? KIND_ICONS.credential;
