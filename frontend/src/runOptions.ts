// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** ansible-playbook's options of templates and jobs (job type, tags, diff mode, verbosity, forks, start at task, force
 * handlers, become): their labels, tags as lists, the tags a playbook has, and one line saying how a run ran. */

import type { ContentPlaybook, RunOptions } from "./api";

export const RUN_OPTION_LABELS: Record<keyof RunOptions, string> = {
  check_mode: "Job type",
  job_tags: "Job tags",
  skip_tags: "Skip tags",
  diff_mode: "Diff mode",
  verbosity: "Verbosity",
  forks: "Forks",
  start_at_task: "Start at task",
  force_handlers: "Force handlers",
  become: "Become",
};

/** The job types, as check_mode: Run changes the hosts, Check (--check) only reports what it would change. */
export const JOB_TYPES = [
  { value: "run", label: "Run" },
  { value: "check", label: "Check" },
];

export const jobType = (checkMode: boolean) => (checkMode ? "check" : "run");

export const jobTypeLabel = (checkMode: boolean) => (checkMode ? "Check" : "Run");

/** Ansible's names for -v to -vvvvv, as AWX shows them. */
export const VERBOSITY_LABELS = [
  "0 (Normal)",
  "1 (Verbose)",
  "2 (More verbose)",
  "3 (Debug)",
  "4 (Connection debug)",
  "5 (WinRM debug)",
];

/** The API's "web,db" as a list. */
export function splitTags(tags: string): string[] {
  return tags
    .split(",")
    .map((t) => t.trim())
    .filter(Boolean);
}

export function joinTags(tags: string[]): string {
  return tags.join(",");
}

/** Why a typed tag can't be one, if it can't: Ansible separates tags by commas. */
export function checkTag(tag: string): string | null {
  if (tag.includes(",")) return "One tag per entry: no commas";
  if (/\s/.test(tag)) return "No spaces";
  return null;
}

/** The tags a playbook's plays have, as the sync listed them (none if it couldn't), sorted. */
export function playbookTags(playbooks: ContentPlaybook[] | undefined, path: string): string[] {
  const pb = playbooks?.find((p) => p.path === path);
  return [...new Set((pb?.tags ?? []).flatMap((p) => p.tags))].sort();
}

/** How a run ran, in one line ("check · diff · tags: web, not slow · -vvv"); empty: Ansible's defaults. Glodrik's
 * jobs and the runs the glodrik.report collection reports alike. */
export function optionsText(o: {
  check_mode?: boolean;
  diff_mode?: boolean;
  tags?: string[];
  skip_tags?: string[];
  verbosity?: number;
  forks?: number;
  start_at_task?: string;
  force_handlers?: boolean;
  become?: boolean;
}): string {
  const tags = [...(o.tags ?? []), ...(o.skip_tags ?? []).map((t) => `not ${t}`)];
  return [
    o.check_mode && "check",
    o.diff_mode && "diff",
    tags.length > 0 && `tags: ${tags.join(", ")}`,
    o.verbosity && `-${"v".repeat(o.verbosity)}`,
    o.forks && `${o.forks} forks`,
    o.start_at_task && `start at “${o.start_at_task}”`,
    o.force_handlers && "force handlers",
    o.become && "become",
  ]
    .filter(Boolean)
    .join(" · ");
}

/** optionsText of a template's or a job's RunOptions. */
export function runOptionsText(o: RunOptions): string {
  return optionsText({ ...o, tags: splitTags(o.job_tags), skip_tags: splitTags(o.skip_tags) });
}
