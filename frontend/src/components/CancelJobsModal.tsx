// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Cancelling runs, from a job's page or a jobs list (one or the selected): a waiting or pending one at once, a
 * running one through its worker (a sync also cancels the jobs waiting for it). The dialog blueprint: the runs as
 * the bordered list, what happens, "Keep running" beside the action. */
import BanIcon from "@patternfly/react-icons/dist/esm/icons/ban-icon";
import { api, type Job } from "../api";
import { runIcon, toneClass } from "../kindIcons";
import { ConfirmModal } from "./ConfirmModal";
import { StatusLabel } from "./StatusLabel";

export function CancelJobsModal({
  jobs,
  onClose,
  onDone,
}: {
  jobs: Job[];
  onClose: () => void;
  onDone: () => void;
}) {
  const several = jobs.length > 1;
  const syncs = jobs.every((j) => j.kind !== "playbook" && j.kind !== "external");
  const noun = syncs ? (several ? "syncs" : "sync") : several ? "jobs" : "job";
  const title = several ? (
    <span className="glodrik-dialog-head">
      Cancel {noun}? <span className="glodrik-count-chip">{jobs.length}</span>
    </span>
  ) : (
    `Cancel ${noun}?`
  );
  const running = jobs.some((j) => j.status === "running");
  const anySync = jobs.some((j) => j.kind === "project_sync" || j.kind === "inventory_sync");
  return (
    <ConfirmModal
      title={title}
      confirm={`Cancel ${noun}`}
      icon={<BanIcon />}
      dismiss="Keep running"
      action={() => Promise.all(jobs.map((j) => api.post(`/jobs/${j.id}/cancel`, {})))}
      onClose={onClose}
      onDone={() => {
        onDone();
        onClose();
      }}
    >
      <ul className="glodrik-panel glodrik-dialog-list" aria-label={several ? "Runs" : "Run"}>
        {jobs.map((j) => {
          const { Icon, tone } = runIcon(j);
          return (
            <li key={j.id}>
              <Icon className={toneClass(tone)} aria-hidden />
              <span className="glodrik-break">
                <span className="glodrik-strong">{j.template_name}</span>
                <span className="glodrik-muted"> · #{j.number}</span>
              </span>
              <span className="glodrik-dialog-chip">
                <StatusLabel status={j.status} />
              </span>
            </li>
          );
        })}
      </ul>
      <p>
        {running
          ? "The worker stops what runs; tasks running on hosts right now may be cut off halfway."
          : several
            ? "They won't run."
            : "It won't run."}
        {anySync && " Jobs waiting for a sync are canceled too."}
      </p>
    </ConfirmModal>
  );
}
