// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { api, type Job } from "../api";
import { JobProgress } from "./JobProgress";

const now = Date.parse("2026-12-14T12:01:05Z");
const job = {
  status: "pending",
  pending_reason: null,
  assigned_worker: "w1",
  sync_job_id: null,
  inventory_sync_ids: [] as string[],
} as Job;

function show(changes: Partial<Job>) {
  return render(
    <MemoryRouter>
      <JobProgress job={{ ...job, ...changes }} live={false} now={now} />
    </MemoryRouter>,
  ).container;
}

describe("JobProgress", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows what a running job's worker does and for how long", () => {
    const step = { step: "Pulling the image x", step_started_at: "2026-12-14T12:00:00Z" };
    expect(show({ status: "running", ...step }).textContent).toBe("Pulling the image x · 1m 5s");
    expect(show({ status: "running" }).textContent).toBe("");
  });

  it("names the worker a job is queued on, unless the page gives a reason", () => {
    expect(show({}).textContent).toBe("Queued on the worker w1");
    expect(show({ pending_reason: "no online worker takes playbooks" }).textContent).toBe("");
  });

  it("links the syncs a job waits for, without the finished ones and the names of hidden ones", async () => {
    const syncs: Record<string, Partial<Job>> = {
      "/jobs/p": {
        status: "running",
        template_name: "Web",
        number: 7,
        step: "Pulling the image x",
      },
      "/jobs/done": { status: "successful", template_name: "Done", number: 8 },
    };
    vi.spyOn(api, "get").mockImplementation(async (path: string) => {
      if (path.endsWith("/tasks")) return [];
      if (!syncs[path]) throw new Error("404");
      return syncs[path] as never;
    });
    const container = show({
      status: "waiting",
      sync_job_id: "p",
      inventory_sync_ids: ["done", "hidden"],
    });
    const link = await screen.findByRole("link", { name: "Web #7" });
    expect(link.getAttribute("href")).toBe("/jobs/p");
    expect(container.textContent).toBe(
      "Syncing the project first: Web #7 · Pulling the image xSyncing the inventory first",
    );
  });
});
