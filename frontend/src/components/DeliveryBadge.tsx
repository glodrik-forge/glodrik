// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A notification's status as a badge (app.css .glodrik-badge), as a job's (StatusLabel): sent like successful,
 * failed red, waiting to be sent grey with a clock, not "running". */
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import OutlinedClockIcon from "@patternfly/react-icons/dist/esm/icons/outlined-clock-icon";
import { DELIVERY_LABELS, type Delivery } from "../notifications";

const LOOK: Record<Delivery, { tone: string; icon: React.ReactNode }> = {
  sent: { tone: "success", icon: <CheckCircleIcon /> },
  failed: { tone: "danger", icon: <ExclamationCircleIcon /> },
  pending: { tone: "neutral", icon: <OutlinedClockIcon /> },
};

export function DeliveryBadge({ status }: { status: Delivery }) {
  const look = LOOK[status];
  return (
    <span className={`glodrik-badge glodrik-badge-compact glodrik-badge-${look.tone}`}>
      {look.icon}
      {DELIVERY_LABELS[status]}
    </span>
  );
}
