// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { Button } from "@patternfly/react-core";

/** Toggle polling while keeping the current results visible. */
export function LiveUpdates({
  active,
  onToggle,
  interval,
}: {
  active: boolean;
  onToggle: () => void;
  interval: number;
}) {
  return (
    <Button
      variant="plain"
      size="sm"
      aria-pressed={active}
      onClick={onToggle}
      title={
        active ? `Refreshing every ${interval / 1000} s. Click to pause.` : "Resume live updates."
      }
      icon={
        <span
          className={active ? "glodrik-live-dot" : "glodrik-live-dot glodrik-live-off"}
          aria-hidden
        />
      }
    >
      {active ? "Live updates" : "Paused"}
    </Button>
  );
}
