import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import PendingIcon from "@patternfly/react-icons/dist/esm/icons/pending-icon";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import type { JobStatus } from "../api";

type Tone = "success" | "progress" | "danger" | "neutral";

const LOOK: Record<JobStatus, { tone: Tone; icon: React.ReactNode }> = {
  waiting: { tone: "neutral", icon: <PendingIcon /> },
  pending: { tone: "neutral", icon: <PendingIcon /> },
  running: { tone: "progress", icon: <InProgressIcon /> },
  successful: { tone: "success", icon: <CheckCircleIcon /> },
  failed: { tone: "danger", icon: <ExclamationCircleIcon /> },
  error: { tone: "danger", icon: <ExclamationCircleIcon /> },
  canceled: { tone: "neutral", icon: <BanIcon /> },
};

/** A job's status as a compact badge (app.css .glodrik-badge); with onClick a button. */
export function StatusLabel({ status, onClick }: { status: JobStatus; onClick?: () => void }) {
  const look = LOOK[status] ?? LOOK.pending;
  const className = `glodrik-badge glodrik-badge-compact glodrik-badge-${look.tone} glodrik-job-status`;
  return onClick
    ? <button type="button" className={className} onClick={onClick}>{look.icon}{status}</button>
    : <span className={className}>{look.icon}{status}</span>;
}
