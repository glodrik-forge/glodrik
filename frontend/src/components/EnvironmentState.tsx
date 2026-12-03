// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** An execution environment's state as a badge (app.css .glodrik-badge), wherever it shows: the list, its page.
 * As a sync's: ready like synced, inspecting in progress, waiting grey with a clock, never inspected grey with a
 * circle; a failed inspection red, an image that lacks what jobs need dark red (jobs can't run in it), with why
 * as a tooltip. */
import { Tooltip } from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import ExclamationTriangleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-triangle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import type { ExecutionEnvironment } from "../api";
import { type EnvironmentState, stateOf, stateWord } from "../environments";

const LOOK: Record<EnvironmentState, { tone: string; icon: React.ReactNode }> = {
  ready: { tone: "success", icon: <CheckCircleIcon /> },
  lacking: { tone: "error", icon: <ExclamationTriangleIcon /> },
  failed: { tone: "danger", icon: <ExclamationCircleIcon /> },
  inspecting: { tone: "progress", icon: <InProgressIcon /> },
  waiting: { tone: "neutral", icon: <OutlinedClockIcon /> },
  never: { tone: "neutral", icon: <CircleIcon /> },
};

export function EnvironmentStateBadge({ ee }: { ee: ExecutionEnvironment }) {
  const state = stateOf(ee);
  const look = LOOK[state];
  const why =
    state === "failed"
      ? ee.inspection_error
      : state === "lacking"
        ? `Jobs need ${ee.missing.join(", ")}`
        : null;
  const badge = (
    <span
      className={`glodrik-badge glodrik-badge-compact glodrik-badge-${look.tone}`}
      tabIndex={why ? 0 : undefined}
    >
      {look.icon}
      {stateWord(ee)}
    </span>
  );
  return why ? <Tooltip content={why}>{badge}</Tooltip> : badge;
}
