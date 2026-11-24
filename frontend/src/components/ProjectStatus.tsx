import { Link } from "react-router";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import type { Project } from "../api";
import { projectState, STATE_LABELS, type ProjectState } from "../projects";
import "./project-status.css";

/** A project's state as an icon and a word in its colour: the state it's counted and filtered by. */
export function ProjectStatus({ p, badge = false }: { p: Project; badge?: boolean }) {
  return <SyncStatus state={projectState(p)} badge={badge} />;
}

/** A sync state (a project's or an inventory source's) as an icon and a word in its colour, or as a badge. */
export function SyncStatus({ state, badge = false, label: text }: { state: ProjectState; badge?: boolean; label?: string }) {
  const label = text ?? (state === "failed" ? "Sync failed" : STATE_LABELS[state]);
  const icon = state === "synced" ? <CheckCircleIcon /> : state === "failed" ? <ExclamationCircleIcon />
    : state === "syncing" ? <InProgressIcon /> : <CircleIcon />;
  if (badge) {
    const tone = state === "synced" ? "success" : state === "syncing" ? "info" : state === "failed" ? "danger" : "neutral";
    return <span className={`glodrik-badge glodrik-badge-${tone}`}>{icon}{label}</span>;
  }
  return <span className={`glodrik-project-status glodrik-project-status-${state}`}>{icon}{label}</span>;
}

/** What CanceledNote and SyncProgress need: a project or an inventory source. */
type Syncing = { name: string; sync_status: string | null; sync_step?: Project["sync_step"] };

export function CanceledNote({ p }: { p: Pick<Syncing, "sync_status"> }) {
  return p.sync_status === "canceled"
    ? <div className="glodrik-project-status-note glodrik-muted glodrik-small"><BanIcon /> Last sync canceled</div>
    : null;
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
      <div className={`glodrik-bar${known ? "" : " glodrik-bar-indeterminate"}`} role="progressbar"
        aria-label={`Sync of ${p.name}`} aria-valuemin={known ? 0 : undefined}
        aria-valuemax={known ? st.steps! : undefined} aria-valuenow={known ? st.step : undefined}
        aria-valuetext={st ? `step ${st.step}${st.steps ? ` of ${st.steps}` : ""}: ${st.task ?? ""}` : "starting"}>
        <span style={known ? { width: `${(100 * st.step) / st.steps!}%` } : undefined} />
      </div>
      <div className="glodrik-muted glodrik-small glodrik-ellipsis" title={st?.task ?? undefined}>
        {st ? <>Step {st.step}{st.steps ? ` of ${st.steps}` : ""}{st.task ? `: ${st.task}` : ""}</> : "Starting"}
      </div>
    </div>
  );
}

export function StateCell({ p }: { p: Project }) {
  return <SyncStateCell state={projectState(p)} p={p} />;
}

/** A list's status cell: the state linking to the latest sync, its progress while it runs, a canceled note.
 * A canceled last sync leaves the result before it in use (synced) or none (not synced). */
export function SyncStateCell({ state, p }: { state: ProjectState; p: Syncing & { sync_job_id: string | null } }) {
  const status = <SyncStatus state={state} />;
  return (
    <div>
      {p.sync_job_id ? <Link className="glodrik-project-status-link" to={`/jobs/${p.sync_job_id}`}>{status}</Link> : status}
      {state === "syncing" && <SyncProgress p={p} />}
      <CanceledNote p={p} />
    </div>
  );
}
