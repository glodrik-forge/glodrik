// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import ExclamationTriangleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-triangle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import type { JobStatus } from "../api";

type Tone = "success" | "progress" | "danger" | "error" | "neutral";

const LOOK: Record<JobStatus, { tone: Tone; icon: React.ReactNode }> = {
  // Waiting isn't running: grey with a clock.
  waiting: { tone: "neutral", icon: <OutlinedClockIcon /> },
  pending: { tone: "neutral", icon: <OutlinedClockIcon /> },
  running: { tone: "progress", icon: <InProgressIcon /> },
  successful: { tone: "success", icon: <CheckCircleIcon /> },
  failed: { tone: "danger", icon: <ExclamationCircleIcon /> },
  // Error: the job couldn't run (Glodrik or its setup), apart from a failed playbook.
  error: { tone: "error", icon: <ExclamationTriangleIcon /> },
  canceled: { tone: "neutral", icon: <BanIcon /> },
};

/** The word for a status where it isn't the status itself. */
const WORDS: Partial<Record<JobStatus, string>> = { pending: "queued" };

/** A job's status as a compact badge (app.css .glodrik-badge), everywhere a job's status shows; with onClick a
 * button. label: another word for it (a running job being canceled: "canceling"). */
export function StatusLabel({
  status,
  label,
  onClick,
}: {
  status: JobStatus;
  label?: string;
  onClick?: () => void;
}) {
  const look = LOOK[status] ?? LOOK.pending;
  const word = label ?? WORDS[status] ?? status;
  const className = `glodrik-badge glodrik-badge-compact glodrik-badge-${look.tone} glodrik-job-status`;
  return onClick ? (
    <button type="button" className={className} onClick={onClick}>
      {look.icon}
      {word}
    </button>
  ) : (
    <span className={className}>
      {look.icon}
      {word}
    </span>
  );
}
