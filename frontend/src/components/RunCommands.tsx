// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Run commands (the API's commands.py) from an inventory, its hosts or groups: the team's built-in template through
 * the launch wizard, with the inventories and the limit filled in; a job per inventory. The team is chosen in the
 * wizard when several teams' templates could run there. useRunCommands is the one way to start it. */

import { Button, FormGroup, Tooltip } from "@patternfly/react-core";
import TerminalIcon from "@patternfly/react-icons/dist/esm/icons/terminal-icon";
import { useState } from "react";
import { useNavigate } from "react-router";
import { api, type Job, type Template } from "../api";
import { useOrg } from "../org";
import { useOwners } from "../owners";
import { limitFor, runCommandsChoices, type Target } from "../runCommands";
import { MenuSelect } from "./FormCard";
import type { RowAction } from "./RowActions";
import { LaunchWizard } from "./SurveyWizard";
import { useLoad } from "./useLoad";

export const RUN_COMMANDS = "Run commands";
const NONE = "No Run commands template you may run can use this inventory";
const NOTHING = "There's no Run commands template you may run";

interface Asking {
  inventories: Target[];
  limit: string;
  /** The templates it may run with, the one to start from first. */
  first: Template;
  choices: Template[];
}

export function useRunCommands() {
  const owners = useOwners();
  const organizationId = useOrg().current?.id;
  const templates = useLoad((s) => api.get<Template[]>("/templates?built_in=run_commands", s), []);
  const [asking, setAsking] = useState<Asking | null>(null);
  const choicesFor = (inventories: Target[]) =>
    runCommandsChoices(
      templates.data ?? [],
      inventories,
      (id) => owners.team(id)?.organization_id,
      (id) => owners.teamLabel(id),
      organizationId,
    );
  /** Why it can't run on these inventories (none: chosen in the launch), if none of the templates may; null while
   * loading. */
  const problem = (inventories: Target[]): string | null =>
    templates.data && !choicesFor(inventories).length
      ? inventories.length
        ? NONE
        : NOTHING
      : null;
  /** inventories: none to choose one in the launch. names: the hosts or groups chosen, none for every host. */
  const run = (inventories: Target[], names: string[] = []) => {
    const choices = choicesFor(inventories);
    const [first] = choices;
    if (first) setAsking({ inventories, limit: limitFor(names), first, choices });
  };
  /** A row's main action (RowActions) on an inventory, or on one of its hosts or groups (name). */
  const rowAction = (inventory: Target, name?: string): RowAction => ({
    label: RUN_COMMANDS,
    icon: <TerminalIcon />,
    onClick: () => run([inventory], name ? [name] : []),
    disabled: Boolean(problem([inventory])),
  });
  const dialog = asking ? <RunCommandsWizard {...asking} onClose={() => setAsking(null)} /> : null;
  return { run, problem, rowAction, dialog };
}

/** The button for a page's header or a list's toolbar, always there; with rows selected it says how many (selected),
 * as "Sync 2 selected". */
export function RunCommandsButton({
  inventories,
  names,
  runCommands,
  variant = "secondary",
  selected,
}: {
  inventories: Target[];
  names?: string[];
  runCommands: ReturnType<typeof useRunCommands>;
  variant?: "primary" | "secondary";
  selected?: number;
}) {
  const why = runCommands.problem(inventories);
  const button = (
    <Button
      variant={variant}
      icon={<TerminalIcon />}
      isAriaDisabled={Boolean(why)}
      onClick={() => runCommands.run(inventories, names)}
    >
      {selected ? `${RUN_COMMANDS} on ${selected} selected` : RUN_COMMANDS}
    </Button>
  );
  return why ? <Tooltip content={why}>{button}</Tooltip> : button;
}

function RunCommandsWizard({
  inventories,
  limit,
  first,
  choices,
  onClose,
}: Asking & { onClose: () => void }) {
  const owners = useOwners();
  const navigate = useNavigate();
  const [chosen, setChosen] = useState(first);
  const [only] = inventories.length === 1 ? inventories : [];
  // One after the other: a failed launch stops the rest, and the wizard says why.
  async function launch(bodies: object[]) {
    const jobs: Job[] = [];
    for (const body of bodies)
      jobs.push(await api.post<Job>(`/templates/${chosen.id}/launch`, body));
    const [job] = jobs;
    navigate(jobs.length === 1 && job ? `/jobs/${job.id}` : `/templates/${chosen.id}?tab=jobs`);
  }
  return (
    <LaunchWizard
      key={chosen.id}
      template={chosen}
      title={RUN_COMMANDS}
      onClose={onClose}
      onLaunch={launch}
      initial={{ limit, ...(only ? { inventory_id: only.id } : {}) }}
      inventories={only ? undefined : inventories}
      before={
        choices.length > 1 && (
          <FormGroup label="Team" isRequired fieldId="run-commands-team">
            <MenuSelect
              id="run-commands-team"
              value={chosen.id}
              onChange={(id) => setChosen(choices.find((t) => t.id === id) ?? chosen)}
              options={choices.map((t) => ({ value: t.id, label: owners.teamLabel(t.team_id) }))}
            />
          </FormGroup>
        )
      }
    />
  );
}
