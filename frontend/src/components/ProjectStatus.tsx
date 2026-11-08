import { Link } from "react-router";
import CheckCircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-check-circle-icon";
import ExclamationCircleIcon from "@patternfly/react-icons/dist/esm/icons/exclamation-circle-icon";
import CircleIcon from "@patternfly/react-icons/dist/esm/icons/outlined-circle-icon";
import InProgressIcon from "@patternfly/react-icons/dist/esm/icons/in-progress-icon";
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import type { Project } from "../api";
import { projectState, STATE_LABELS } from "../projects";
import "./project-status.css";

/** A project's state as an icon and a word in its colour: the state it's counted and filtered by. */
export function ProjectStatus({ p, badge = false }: { p: Project; badge?: boolean }) {
  const state = projectState(p);
  const label = state === "failed" ? "Sync failed" : STATE_LABELS[state];
  const icon = state === "synced" ? <CheckCircleIcon /> : state === "failed" ? <ExclamationCircleIcon />
    : state === "syncing" ? <InProgressIcon /> : <CircleIcon />;
  if (badge) {
    const tone = state === "synced" ? "success" : state === "syncing" ? "info" : state === "failed" ? "danger" : "neutral";
    return <span className={`sindri-badge sindri-badge-${tone}`}>{icon}{label}</span>;
  }
  return <span className={`sindri-project-status sindri-project-status-${state}`}>{icon}{label}</span>;
}

export function CanceledNote({ p }: { p: Project }) {
  return p.sync_status === "canceled"
    ? <div className="sindri-project-status-note sindri-muted sindri-small"><BanIcon /> Last sync canceled</div>
    : null;
}

/** A running sync's step of the sync playbook, or a bar without a number when there's nothing to go by
 * (git reports no overall progress; none is made up). */
export function SyncProgress({ p }: { p: Project }) {
  const st = p.sync_step;
  if (p.sync_status !== "running") {
    return <div className="sindri-muted sindri-small">Waiting for a worker</div>;
  }
  const known = st && st.steps;
  return (
    <div className="sindri-sync-progress">
      <div className={`sindri-bar${known ? "" : " sindri-bar-indeterminate"}`} role="progressbar"
        aria-label={`Sync of ${p.name}`} aria-valuemin={known ? 0 : undefined}
        aria-valuemax={known ? st.steps! : undefined} aria-valuenow={known ? st.step : undefined}
        aria-valuetext={st ? `step ${st.step}${st.steps ? ` of ${st.steps}` : ""}: ${st.task ?? ""}` : "starting"}>
        <span style={known ? { width: `${(100 * st.step) / st.steps!}%` } : undefined} />
      </div>
      <div className="sindri-muted sindri-small sindri-ellipsis" title={st?.task ?? undefined}>
        {st ? <>Step {st.step}{st.steps ? ` of ${st.steps}` : ""}{st.task ? `: ${st.task}` : ""}</> : "Starting"}
      </div>
    </div>
  );
}

export function StateCell({ p }: { p: Project }) {
  // A canceled last sync leaves the commit before it in use (synced) or none (not synced), noted below.
  const status = <ProjectStatus p={p} />;
  return (
    <div>
      {p.sync_job_id ? <Link className="sindri-project-status-link" to={`/jobs/${p.sync_job_id}`}>{status}</Link> : status}
      {projectState(p) === "syncing" && <SyncProgress p={p} />}
      <CanceledNote p={p} />
    </div>
  );
}
