// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// The Schedules page: every schedule of the organization whose target the user sees (docs: design/schedules.md).

import { Button, Flex, PageSection, Title } from "@patternfly/react-core";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import { useNavigate } from "react-router";
import { can } from "../api";
import { SchedulesList } from "../components/SchedulesList";
import { useOrg } from "../org";
import { useOwners } from "../owners";

export function SchedulesPage() {
  const navigate = useNavigate();
  const { current: org } = useOrg();
  const owners = useOwners();
  // Anyone who may launch or use something here may schedule it; the form offers only what they may.
  const mayCreate =
    owners.teams.some((t) => can(t, "run") || can(t, "use")) ||
    owners.organizations.some((o) => can(o, "use"));
  return (
    <>
      <PageSection>
        <Flex
          justifyContent={{ default: "justifyContentSpaceBetween" }}
          alignItems={{ default: "alignItemsFlexStart" }}
        >
          <div>
            <Title headingLevel="h1">Schedules</Title>
            <p className="glodrik-muted">
              Launches and syncs at set times, each in its own time zone.
            </p>
          </div>
          {mayCreate && (
            <Button icon={<PlusIcon />} onClick={() => navigate("/schedules/new")}>
              New schedule
            </Button>
          )}
        </Flex>
      </PageSection>
      <PageSection isFilled>
        {org && (
          <SchedulesList scope={{ kind: "organization", id: org.id }} mayCreate={mayCreate} />
        )}
      </PageSection>
    </>
  );
}
