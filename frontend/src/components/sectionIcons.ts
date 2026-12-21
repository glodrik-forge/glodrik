// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** One icon per form card title, so a card named alike has the same icon on every form (FormCard.tsx Section). Cards
 * whose title depends on a type (a credential's, a notifier's) pass that type's icon themselves. */

import CodeBranchIcon from "@patternfly/react-icons/dist/esm/icons/code-branch-icon";
import CodeIcon from "@patternfly/react-icons/dist/esm/icons/code-icon";
import CogsIcon from "@patternfly/react-icons/dist/esm/icons/cogs-icon";
import CubeIcon from "@patternfly/react-icons/dist/esm/icons/cube-icon";
import EnvelopeOpenTextIcon from "@patternfly/react-icons/dist/esm/icons/envelope-open-text-icon";
import FileCodeIcon from "@patternfly/react-icons/dist/esm/icons/file-code-icon";
import HistoryIcon from "@patternfly/react-icons/dist/esm/icons/history-icon";
import InfoCircleIcon from "@patternfly/react-icons/dist/esm/icons/info-circle-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import ListUlIcon from "@patternfly/react-icons/dist/esm/icons/list-ul-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import MonitoringIcon from "@patternfly/react-icons/dist/esm/icons/monitoring-icon";
import NetworkIcon from "@patternfly/react-icons/dist/esm/icons/network-icon";
import ClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import PuzzlePieceIcon from "@patternfly/react-icons/dist/esm/icons/puzzle-piece-icon";
import RocketIcon from "@patternfly/react-icons/dist/esm/icons/rocket-icon";
import ServerIcon from "@patternfly/react-icons/dist/esm/icons/server-icon";
import SignInAltIcon from "@patternfly/react-icons/dist/esm/icons/sign-in-alt-icon";
import SitemapIcon from "@patternfly/react-icons/dist/esm/icons/sitemap-icon";
import SlidersHIcon from "@patternfly/react-icons/dist/esm/icons/sliders-h-icon";
import SyncAltIcon from "@patternfly/react-icons/dist/esm/icons/sync-alt-icon";
import UserIcon from "@patternfly/react-icons/dist/esm/icons/user-icon";
import UserShieldIcon from "@patternfly/react-icons/dist/esm/icons/user-shield-icon";
import UsersIcon from "@patternfly/react-icons/dist/esm/icons/users-icon";
import { SurveyIcon } from "../kindIcons";

export const SECTION_ICONS: Record<string, typeof CubeIcon> = {
  General: InfoCircleIcon,
  "Job configuration": FileCodeIcon,
  Execution: ServerIcon,
  "Run options": SlidersHIcon,
  Options: SlidersHIcon,
  "Question settings": SlidersHIcon,
  "Section settings": SlidersHIcon,
  "Plugin options": PuzzlePieceIcon,
  Credentials: KeyIcon,
  "More credentials": KeyIcon,
  Variables: CodeIcon,
  "Extra variables": CodeIcon,
  Connection: NetworkIcon,
  "Source control": CodeBranchIcon,
  "Sync behavior": SyncAltIcon,
  "What to sync": ListUlIcon,
  Image: CubeIcon,
  Members: UsersIcon,
  Message: EnvelopeOpenTextIcon,
  "Single sign-on": SignInAltIcon,
  "Jobs and workers": CogsIcon,
  Monitoring: MonitoringIcon,
  Retention: HistoryIcon,
  Launch: RocketIcon,
  When: ClockIcon,
  Account: UserIcon,
  Password: LockIcon,
  Role: UserShieldIcon,
  "Questions at launch": SurveyIcon,
  Sections: SitemapIcon,
};
