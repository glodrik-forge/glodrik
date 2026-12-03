// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Jobs page: the tree of teams and folders (src/components/FolderTree.tsx) and the job runs of the chosen
// place (JobRunsTab) in one explorer panel, as on the templates page, with the charts above. A job is where its template is now; syncs and jobs whose template
// is gone are at their team's top level, an organization's own syncs only under "All jobs". The place and the
// subfolder switch are in the URL (?team= or ?folder=, ?sub=0), with the list's filters; the tree counts the runs
// of the list's period.

import {
  Alert,
  Breadcrumb,
  BreadcrumbItem,
  Flex,
  PageSection,
  Switch,
  Title,
} from "@patternfly/react-core";
import { useCallback, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { api, type Folder, type JobPlaceCount } from "../api";
import {
  FolderTree,
  ShowFoldersButton,
  TreeDivider,
  useTreeHidden,
  useTreeWidth,
} from "../components/FolderTree";
import { LiveUpdates } from "../components/LiveUpdates";
import { useLoad } from "../components/useLoad";
import { useOrg } from "../org";
import { useInTeam, useOwners } from "../owners";
import { useTeamsShown } from "../teamsShown";
import { placeCounts, TEAM, TOP } from "../tree";
import { JOBS_LIVE_MS, JobRunsTab, RunsPeriodSelect, runsPeriod } from "./JobRuns";

/** The list's own parameters that a new place keeps: the period and the filters (not the search or the page). */
const KEEP = [
  "range",
  "from",
  "to",
  "status",
  "template",
  "inventory",
  "trigger",
  "sort",
  "dir",
  "rows",
  "sub",
];

export function JobsPage() {
  const [params, setParams] = useSearchParams();
  const { current: org } = useOrg();
  const owners = useOwners();
  const showTeams = useTeamsShown();
  const [hidden, setHidden] = useTreeHidden();
  const [treeWidth, setTreeWidth] = useTreeWidth();
  const [live, setLive] = useState(true);
  const folders = useInTeam(
    useLoad(
      (s) => (org ? api.get<Folder[]>(`/folders?organization=${org.id}`, s) : Promise.resolve([])),
      [org?.id],
    ),
    owners,
  );
  const allFolders = useMemo(() => folders.data ?? [], [folders.data]);
  const byId = useMemo(() => new Map(allFolders.map((f) => [f.id, f])), [allFolders]);

  // The place: a folder, a team, or everything; without teams shown and subfolders, the root is the top levels.
  const folder = params.get("folder") ? (byId.get(params.get("folder")!) ?? null) : null;
  const teamId = folder?.team_id ?? params.get("team");
  const place = folder ? folder.id : teamId ? TEAM + teamId : TOP;
  const sub = params.get("sub") !== "0";
  const everything = place === TOP && (showTeams || sub);
  const go = (p: string) => {
    const next = new URLSearchParams();
    for (const k of KEEP) for (const v of params.getAll(k)) next.append(k, v);
    if (p.startsWith(TEAM)) next.set("team", p.slice(TEAM.length));
    else if (p !== TOP) next.set("folder", p);
    setParams(next);
  };
  const setSub = (on: boolean) =>
    setParams(
      (old) => {
        const next = new URLSearchParams(old);
        if (on) next.delete("sub");
        else next.set("sub", "0");
        next.delete("page");
        return next;
      },
      { replace: true },
    );

  const runParams: Record<string, string> = {
    ...(org ? { organization: org.id } : {}),
    ...(folder
      ? { folder: folder.id, recursive: String(sub) }
      : teamId
        ? { team: teamId, ...(sub ? {} : { folder: "top", recursive: "false" }) }
        : {
            ...(everything ? {} : { folder: "top", recursive: "false" }),
            ...(owners.chosenTeam ? { team: owners.chosenTeam } : {}),
          }),
  };

  // The tree's counts: the runs of the list's period in each place.
  const [tick, setTick] = useState(0);
  const refresh = useCallback(() => setTick((n) => n + 1), []);
  const minute = Math.floor(Date.now() / 60e3) * 60e3;
  const per = runsPeriod(params, minute);
  const countQuery = new URLSearchParams({
    ...(org ? { organization: org.id } : {}),
    ...(per.start ? { start: per.start } : {}),
    ...(per.end ? { end: per.end } : {}),
  }).toString();
  const places = useInTeam(
    useLoad(
      (s) =>
        org ? api.get<JobPlaceCount[]>(`/job-runs/places?${countQuery}`, s) : Promise.resolve([]),
      [countQuery, tick],
    ),
    owners,
  );
  const counts = useMemo(() => placeCounts(places.data ?? [], byId), [places.data, byId]);

  const ancestors: Folder[] = [];
  for (let f = folder; f; f = f.parent_id ? (byId.get(f.parent_id) ?? null) : null)
    ancestors.unshift(f);

  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Jobs</Title>
            <p className="glodrik-muted">List of all executed jobs.</p>
          </div>
          <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }}>
            <LiveUpdates
              active={live}
              interval={JOBS_LIVE_MS}
              onToggle={() => setLive((on) => !on)}
            />
            <RunsPeriodSelect />
          </Flex>
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {(folders.error || owners.error) && (
          <Alert variant="danger" isInline title={folders.error ?? owners.error} />
        )}
        {org && (
          <JobRunsTab
            key={`${place}|${sub}`}
            scope={{ kind: "place", key: `${place}|${sub}`, params: runParams }}
            live={live}
            onRefresh={refresh}
            toolbarStart={hidden && <ShowFoldersButton onShow={() => setHidden(false)} />}
            toolbar={
              (place !== TOP || !showTeams) && (
                <Switch
                  id="jobs-sub"
                  label="Include subfolders"
                  isChecked={sub}
                  onChange={(_e, on) => setSub(on)}
                />
              )
            }
            frame={(list) => (
              // One explorer panel, as on Templates: the folders, a divider that sets their width, the list.
              <div
                className={`glodrik-panel glodrik-explorer${hidden ? " glodrik-explorer-wide" : ""}`}
                style={{ "--glodrik-tree-width": `${treeWidth}px` } as React.CSSProperties}
              >
                {!hidden && (
                  <>
                    <FolderTree
                      rootLabel="All jobs"
                      folders={allFolders}
                      counts={counts}
                      selected={place}
                      onSelect={go}
                      framed={false}
                      teams={owners.listTeams.map((t) => ({
                        id: t.id,
                        label: owners.teamLabel(t.id),
                      }))}
                      onHide={() => setHidden(true)}
                    />
                    <TreeDivider width={treeWidth} onWidth={setTreeWidth} />
                  </>
                )}
                <div className="glodrik-explorer-main">
                  {place !== TOP && (
                    <div className="glodrik-explorer-head">
                      <Breadcrumb>
                        <BreadcrumbItem
                          to="#"
                          onClick={(e) => {
                            e.preventDefault();
                            go(TOP);
                          }}
                        >
                          All jobs
                        </BreadcrumbItem>
                        {teamId && (showTeams || !folder) && (
                          <BreadcrumbItem
                            to="#"
                            isActive={!folder}
                            onClick={(e) => {
                              e.preventDefault();
                              go(TEAM + teamId);
                            }}
                          >
                            {owners.teamLabel(teamId)}
                          </BreadcrumbItem>
                        )}
                        {ancestors.map((f) => (
                          <BreadcrumbItem
                            key={f.id}
                            to="#"
                            isActive={f.id === folder?.id}
                            onClick={(e) => {
                              e.preventDefault();
                              go(f.id);
                            }}
                          >
                            {f.name}
                          </BreadcrumbItem>
                        ))}
                      </Breadcrumb>
                    </div>
                  )}
                  {list}
                </div>
              </div>
            )}
          />
        )}
      </PageSection>
    </>
  );
}
