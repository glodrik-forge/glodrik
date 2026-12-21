// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A team's page (docs: design/users-and-permissions.md), laid out as the organization's: what it holds, its default
// credential and recent changes; the notifiers attached to it; its permissions.

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Flex,
  MenuToggle,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  type Credential,
  can,
  type ExecutionEnvironment,
  type PlaceSummary,
  type Team,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { CountTiles } from "../components/CountTiles";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, Row } from "../components/DetailCard";
import { DefaultEnvironment } from "../components/EnvironmentSelect";
import { SmallTag } from "../components/FormCard";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { NotificationsTab } from "../components/NotificationsCard";
import { PermissionsView } from "../components/Permissions";
import { useLoad } from "../components/useLoad";
import { VaultCredentialList } from "../components/VaultCredentialsPick";
import { vaultDefaults } from "../credentials";
import { useOrg } from "../org";
import { countTiles, roleOf } from "../organization";
import { useOwners } from "../owners";
import { DeleteTeamModal } from "./Organization";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { failedLoad } from "../errorPages";

const TABS = ["details", "notifications", "permissions"] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

export function TeamPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const { current: org, selectTeam } = useOrg();
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const team = useLoad((s) => api.get<Team>(`/teams/${id}`, s), [id]);
  const summary = useLoad((s) => api.get<PlaceSummary>(`/teams/${id}/summary`, s), [id]);
  const t = team.data;
  const ees = useLoad(
    (s) =>
      t
        ? api.get<ExecutionEnvironment[]>(
            `/execution-environments?organization=${t.organization_id}`,
            s,
          )
        : Promise.resolve([]),
    [t?.organization_id],
  );
  const creds = useLoad(
    (s) =>
      t
        ? api.get<Credential[]>(`/credentials?organization=${t.organization_id}`, s)
        : Promise.resolve([]),
    [t?.organization_id],
  );
  useBreadcrumb([{ label: t?.name ?? "…" }]);
  const auditLink = useAuditLink(t ? { ...t, organization_id: t.organization_id } : null);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const orgAdmin = can(org ?? undefined, "admin");
  const edit = t && can(t, "admin") ? () => navigate(`/teams/${t.id}/edit`) : undefined;
  const credential = (cid: string | null) => creds.data?.find((c) => c.id === cid);
  const owners = useOwners();
  // Without a default of its own: the organization's, when there's one.
  const orgCredentialId = org?.default_credential_id ?? null;
  const orgCredentialShown = credential(orgCredentialId);
  const orgCredential = orgCredentialId ? (
    <span>
      {orgCredentialShown ? <CredentialLink c={orgCredentialShown} /> : none("One you can't see")}{" "}
      <SmallTag>{owners.inheritedTag("organization", null, org?.id)}</SmallTag>
    </span>
  ) : (
    none("None")
  );
  // A count opens its list with the team chosen in the sidebar, which lists filter by (only teams one may create in).
  const open =
    t && can(t, "edit")
      ? (to: string) => {
          selectTeam(t.id);
          navigate(to);
        }
      : undefined;

  const failed = failedLoad(team);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {team.error && <Alert variant="danger" isInline title={team.error} />}
        {t && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <KindTitle kind="team">{t.name}</KindTitle>
              {t.description && <p className="glodrik-project-description">{t.description}</p>}
              <div className="glodrik-muted glodrik-project-path">
                Your role: {roleOf(t.access) ?? "only inside it"}
              </div>
            </div>
            {(edit || orgAdmin) && (
              <Flex gap={{ default: "gapSm" }}>
                {edit && (
                  <Button icon={<PencilAltIcon />} onClick={edit}>
                    Edit team
                  </Button>
                )}
                {orgAdmin && (
                  <Dropdown
                    isOpen={menu}
                    onOpenChange={setMenu}
                    popperProps={{ position: "end" }}
                    toggle={(ref) => (
                      <MenuToggle
                        ref={ref}
                        variant="plain"
                        className="glodrik-kebab"
                        aria-label="More actions"
                        isExpanded={menu}
                        onClick={() => setMenu((o) => !o)}
                      >
                        <EllipsisVIcon />
                      </MenuToggle>
                    )}
                  >
                    <DropdownList>
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete team
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
            )}
          </Flex>
        )}
        {t && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Team"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="notifications" title={<TabTitleText>Notifications</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <PageSection isFilled>
        {t && tab === "details" && (
          <div className="glodrik-project-details">
            {summary.data && (
              <CountTiles
                label="What it holds"
                tiles={countTiles(summary.data, true)}
                onOpen={open && ((x) => open(x.to))}
              />
            )}
            <div className="glodrik-card-grid glodrik-card-grid-even">
              <Card
                title="Defaults"
                onEdit={orgAdmin ? () => navigate("/organization?tab=credentials") : undefined}
              >
                <Row term="Machine credential">
                  {t.default_credential_id ? (
                    credential(t.default_credential_id) ? (
                      <CredentialLink c={credential(t.default_credential_id)!} />
                    ) : (
                      none("One you can't see")
                    )
                  ) : (
                    orgCredential
                  )}
                </Row>
                <Row term="Vault credentials">
                  <VaultCredentialList
                    own={t.default_vault_credential_ids}
                    defaults={vaultDefaults(null, org)}
                    fromTag={(from) => owners.inheritedTag(from, t.id)}
                    creds={creds.data}
                  />
                </Row>
                <Row term="Execution environment">
                  <DefaultEnvironment team={t} org={org} ees={ees.data} owners={owners} />
                </Row>
              </Card>
            </div>
            <History
              title="Recent changes"
              owner="team"
              path={`/teams/${t.id}/history`}
              auditLink={auditLink}
            />
          </div>
        )}
        {t && tab === "notifications" && (
          <NotificationsTab
            scope={{ type: "team", id: t.id }}
            organizationId={t.organization_id}
            ownerTeam={t.id}
            canEdit={can(t, "edit")}
            history={{ path: `/teams/${t.id}/history`, owner: "team" }}
          />
        )}
        {t && tab === "permissions" && (
          <>
            <PermissionsView
              organizationName={org?.name}
              scope={{
                type: "team",
                id: t.id,
                name: t.name,
                organizationId: t.organization_id,
                canAdmin: can(t, "admin"),
              }}
            />
            <History
              title="Recent changes"
              owner="team"
              path={`/teams/${t.id}/history?topic=access`}
              auditLink={auditLink}
            />
          </>
        )}
      </PageSection>
      {deleting && t && (
        <DeleteTeamModal
          team={t}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/organization?tab=teams")}
        />
      )}
    </>
  );
}
