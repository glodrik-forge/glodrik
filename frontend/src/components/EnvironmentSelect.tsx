// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A default execution environment (docs: design/execution-environments.md): the select for a team's or an
// organization's, and how pages show one that's set or inherited.

import { can, type ExecutionEnvironment, type Organization, type Team } from "../api";
import { environmentDefault, environmentLabel, FROM_LABELS } from "../environments";
import type { Owners } from "../owners";
import { KindLink } from "./DetailCard";
import { MenuSelect } from "./FormCard";

const none = (text: string) => <span className="glodrik-muted">{text}</span>;

/** The environments the user may use, plus the one set now; those the owner may not use are greyed out, with why. */
export function EnvironmentSelect({
  id,
  ees,
  value,
  current,
  onChange,
  owners,
  owner,
  none: noneLabel,
}: {
  id: string;
  ees: ExecutionEnvironment[] | undefined;
  value: string;
  current: string | null;
  onChange: (v: string) => void;
  owners: Owners;
  /** Whose default it is: a team's id, null: the organization's. */
  owner: string | null;
  none: string;
}) {
  const shown = (ees ?? []).filter((x) => can(x, "use") || x.id === current);
  return (
    <MenuSelect
      id={id}
      value={value}
      onChange={onChange}
      filter={shown.length > 10}
      options={[
        { value: "", label: noneLabel },
        ...shown.map((x) => ({
          value: x.id,
          label: environmentLabel(x, owners),
          unavailable: x.id === current ? undefined : owners.whyNot(x, owner),
        })),
        ...(value && !shown.some((x) => x.id === value)
          ? [{ value, label: "One you can't see" }]
          : []),
      ]}
    />
  );
}

/** What a team's (or, without one, the organization's) templates run in by default, saying whose default it is when
 * it's inherited. */
export function DefaultEnvironment({
  team,
  org,
  ees,
}: {
  team: Pick<Team, "default_execution_environment_id"> | null;
  org: Pick<Organization, "id" | "default_execution_environment_id"> | null | undefined;
  ees?: ExecutionEnvironment[];
}) {
  const found = environmentDefault(team, org, ees);
  if (!found) return none("None");
  const ee = ees?.find((x) => x.id === found.id);
  const own = found.from === (team ? "team" : "organization");
  return (
    <span>
      {ee ? (
        <KindLink kind="execution_environment" to={`/environments/${ee.id}`}>
          {ee.name}
        </KindLink>
      ) : (
        none("One you can't see")
      )}
      {!own && found.from !== "built_in" && (
        <span className="glodrik-muted"> ({FROM_LABELS[found.from]})</span>
      )}
    </span>
  );
}
