import { Label } from "@patternfly/react-core";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import PendingIcon from "@patternfly/react-icons/dist/esm/icons/pending-icon";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import type { JobStatus } from "../api";

const LOOK: Record<JobStatus, { status?: "success" | "danger" | "info"; color?: "grey" | "blue"; icon: React.ReactNode }> = {
  waiting: { color: "grey", icon: <PendingIcon /> },
  pending: { color: "grey", icon: <PendingIcon /> },
  running: { color: "blue", icon: <InProgressIcon /> },
  successful: { status: "success", icon: <CheckCircleIcon /> },
  failed: { status: "danger", icon: <ExclamationCircleIcon /> },
  error: { status: "danger", icon: <ExclamationCircleIcon /> },
  canceled: { color: "grey", icon: <BanIcon /> },
};

export function StatusLabel({ status, onClick }: { status: JobStatus; onClick?: () => void }) {
  const look = LOOK[status] ?? LOOK.pending;
  return (
    <Label status={look.status} color={look.color} icon={look.icon} isCompact onClick={onClick}>
      {status}
    </Label>
  );
}
