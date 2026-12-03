// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import MinusCircleIcon from "@patternfly/react-icons/dist/esm/icons/minus-circle-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import { Link } from "react-router";
import type { Project } from "../api";
import { type ProjectState, projectState, STATE_LABELS } from "../projects";
import "./project-status.css";

/** A project's state as a badge: the state it's counted and filtered by. compact: in a table. */
export function ProjectStatus({ p, compact = false }: { p: Project; compact?: boolean }) {
  return <SyncStatus state={projectState(p)} compact={compact} />;
}

/** A sync state (a project's, an inventory's or an inventory source's) as a filled badge with its icon, the same
 * look and icons as a job's (StatusLabel): Synced like Successful. Colours as in the charts. compact: in a table. */
export function SyncStatus({
  state,
  compact = false,
  label: text,
}: {
  state: ProjectState;
  compact?: boolean;
  label?: string;
}) {
  const label = text ?? (state === "failed" ? "Sync failed" : STATE_LABELS[state]);
  const icon =
    state === "synced" ? (
      <CheckCircleIcon />
    ) : state === "failed" ? (
      <ExclamationCircleIcon />
    ) : state === "syncing" ? (
      <InProgressIcon />
    ) : state === "local" ? (
      <MinusCircleIcon />
    ) : (
      <CircleIcon />
    );
  // Local (and an inventory without sources) needs no sync: grey like never synced, told apart by its icon.
  const tone =
    state === "synced"
      ? "success"
      : state === "syncing"
        ? "progress"
        : state === "failed"
          ? "danger"
          : "neutral";
  return (
    <span
      className={`glodrik-badge${compact ? " glodrik-badge-compact" : ""} glodrik-badge-${tone}`}
    >
      {icon}
      {label}
    </span>
  );
}

/** What CanceledNote and SyncProgress need: a project or an inventory source. */
type Syncing = { name: string; sync_status: string | null; sync_step?: Project["sync_step"] };

export function CanceledNote({ p }: { p: Pick<Syncing, "sync_status"> }) {
  return p.sync_status === "canceled" ? (
    <div className="glodrik-project-status-note glodrik-muted glodrik-small">
      <BanIcon /> Last sync canceled
    </div>
  ) : null;
}

/** A running sync's step of the sync playbook, or a bar without a number when there's nothing to go by
 * (git reports no overall progress; none is made up). */
export function SyncProgress({ p }: { p: Syncing }) {
  const st = p.sync_step;
  if (p.sync_status !== "running") {
    return <div className="glodrik-muted glodrik-small">Waiting for a worker</div>;
  }
  const known = st && st.steps;
  return (
    <div className="glodrik-sync-progress">
      <div
        className={`glodrik-bar${known ? "" : " glodrik-bar-indeterminate"}`}
        role="progressbar"
        aria-label={`Sync of ${p.name}`}
        aria-valuemin={known ? 0 : undefined}
        aria-valuemax={known ? st.steps! : undefined}
        aria-valuenow={known ? st.step : undefined}
        aria-valuetext={
          st ? `step ${st.step}${st.steps ? ` of ${st.steps}` : ""}: ${st.task ?? ""}` : "starting"
        }
      >
        <span style={known ? { width: `${(100 * st.step) / st.steps!}%` } : undefined} />
      </div>
      <div className="glodrik-muted glodrik-small glodrik-ellipsis" title={st?.task ?? undefined}>
        {st ? (
          <>
            Step {st.step}
            {st.steps ? ` of ${st.steps}` : ""}
            {st.task ? `: ${st.task}` : ""}
          </>
        ) : (
          "Starting"
        )}
      </div>
    </div>
  );
}

export function StateCell({ p }: { p: Project }) {
  return <SyncStateCell state={projectState(p)} p={p} />;
}

/** A list's status cell: the state linking to the latest sync, its progress while it runs, a canceled note.
 * A canceled last sync leaves the result before it in use (synced) or none (not synced). */
export function SyncStateCell({
  state,
  p,
}: {
  state: ProjectState;
  p: Syncing & { sync_job_id: string | null };
}) {
  const status = <SyncStatus state={state} compact />;
  return (
    <div>
      {p.sync_job_id ? (
        <Link className="glodrik-project-status-link" to={`/jobs/${p.sync_job_id}`}>
          {status}
        </Link>
      ) : (
        status
      )}
      {state === "syncing" && <SyncProgress p={p} />}
      <CanceledNote p={p} />
    </div>
  );
}
