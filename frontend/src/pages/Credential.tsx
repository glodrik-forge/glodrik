// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A credential's page, laid out as the inventory's: its settings as the form sets them (secrets only as set or not),
// where it's used, its recent changes; the jobs and syncs given it; and its permissions.

import {
  Alert,
  Button,
  Dropdown,
  DropdownItem,
  DropdownList,
  Flex,
  Label,
  MenuToggle,
  PageSection,
  Tab,
  Tabs,
  TabTitleText,
} from "@patternfly/react-core";
import EllipsisVIcon from "@patternfly/react-icons/dist/esm/icons/ellipsis-v-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  CREDENTIAL_KINDS,
  type Credential,
  type CredentialUsage,
  can,
  countCertificates,
} from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ChartTone } from "../charts";
import { CopyModal } from "../components/CopyModal";
import { Card, KindLink, Row, SettingStatus } from "../components/DetailCard";
import { History, useAuditLink } from "../components/History";
import { KindTitle } from "../components/KindTitle";
import { LiveUpdates } from "../components/LiveUpdates";
import { PermissionsView } from "../components/Permissions";
import { useLoad } from "../components/useLoad";
import {
  connectionFields,
  connectionLabel,
  defaultPort,
  isSet,
  KIND_CARD,
  placeLink,
  platformLabel,
  secretFields,
  secretLabel,
  USE_KINDS,
  usernameLabel,
} from "../credentials";
import { credentialIcon, type IconKind, KIND_ICONS } from "../kindIcons";
import { useOwners } from "../owners";
import { DeleteCredentialModal } from "./Credentials";
import { JOBS_LIVE_MS, JobRunsTab } from "./JobRuns";
import "./project-detail.css";
import { ErrorPage } from "../components/ErrorPage";
import { useSort } from "../components/useSort";
import { failedLoad } from "../errorPages";

const TABS = ["details", "jobs", "permissions"] as const;
type TabKey = (typeof TABS)[number];
const none = (text = "–") => <span className="glodrik-muted">{text}</span>;

export function CredentialPage() {
  const { id = "" } = useParams();
  const navigate = useNavigate();
  const owners = useOwners();
  const credential = useLoad((s) => api.get<Credential>(`/credentials/${id}`, s), [id]);
  const usage = useLoad((s) => api.get<CredentialUsage>(`/credentials/${id}/usage`, s), [id]);
  const [menu, setMenu] = useState(false);
  const [deleting, setDeleting] = useState(false);
  const [copying, setCopying] = useState(false);
  const [params, setParams] = useSearchParams();
  const tab: TabKey = TABS.find((t) => t === params.get("tab")) ?? "details";
  const [live, setLive] = useState(true);
  const c = credential.data;
  useBreadcrumb([{ label: c?.name ?? "…" }]);
  const auditLink = useAuditLink(c);
  const edit = c && can(c, "edit") ? () => navigate(`/credentials/${c.id}/edit`) : undefined;
  const failed = failedLoad(credential);
  if (failed) return <ErrorPage {...failed} />;
  return (
    <>
      <PageSection className="glodrik-project-detail-head">
        {c && (
          <Flex
            justifyContent={{ default: "justifyContentSpaceBetween" }}
            alignItems={{ default: "alignItemsFlexStart" }}
            flexWrap={{ default: "wrap" }}
            gap={{ default: "gapMd" }}
          >
            <div className="glodrik-project-title">
              <KindTitle kind="credential" icon={{ Icon: credentialIcon(c.kind), tone: "infra" }}>
                {c.name}
              </KindTitle>
              <div className="glodrik-muted glodrik-project-path">
                Owner: {owners.ownerLabel(c)}
              </div>
            </div>
            {(edit || tab === "jobs") && (
              <Flex gap={{ default: "gapSm" }}>
                {tab === "jobs" && (
                  <LiveUpdates
                    active={live}
                    interval={JOBS_LIVE_MS}
                    onToggle={() => setLive((v) => !v)}
                  />
                )}
                {edit && (
                  <Button icon={<PencilAltIcon />} onClick={edit}>
                    Edit credential
                  </Button>
                )}
                {edit && (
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
                        onClick={() => {
                          setMenu(false);
                          setCopying(true);
                        }}
                      >
                        Copy credential
                      </DropdownItem>
                      <DropdownItem
                        isDanger
                        onClick={() => {
                          setMenu(false);
                          setDeleting(true);
                        }}
                      >
                        Delete credential
                      </DropdownItem>
                    </DropdownList>
                  </Dropdown>
                )}
              </Flex>
            )}
          </Flex>
        )}
        {c && (
          <Tabs
            activeKey={tab}
            onSelect={(_e, k) =>
              setParams(k === "details" ? {} : { tab: String(k) }, { replace: true })
            }
            aria-label="Credential"
          >
            <Tab eventKey="details" title={<TabTitleText>Details</TabTitleText>} />
            <Tab eventKey="jobs" title={<TabTitleText>Jobs</TabTitleText>} />
            <Tab eventKey="permissions" title={<TabTitleText>Permissions</TabTitleText>} />
          </Tabs>
        )}
      </PageSection>
      <ChartTone tone="infra">
        <PageSection isFilled>
          {credential.error && <Alert variant="danger" isInline title={credential.error} />}
          {c && tab === "details" && (
            <>
              <div className="glodrik-card-grid glodrik-card-grid-even">
                <Card title={KIND_CARD[c.kind]} onEdit={edit}>
                  <Row term="Type">{CREDENTIAL_KINDS[c.kind] ?? c.kind}</Row>
                  <KindRows c={c} />
                </Card>
                <div className="glodrik-card-column">
                  <UsedBy usage={usage.data} error={usage.error} />
                </div>
              </div>
              <History
                title="Recent changes"
                owner="credential"
                path={`/credentials/${c.id}/history`}
                auditLink={auditLink}
              />
            </>
          )}
          {c && tab === "jobs" && (
            <JobRunsTab scope={{ kind: "credential", credential: c }} live={live} />
          )}
          {c && tab === "permissions" && (
            <>
              <PermissionsView
                organizationName={
                  owners.organizations.find((o) => o.id === c.organization_id)?.name
                }
                scope={{
                  type: "credential",
                  id: c.id,
                  name: c.name,
                  organizationId: c.organization_id,
                  ownerTeam: c.team_id,
                  canAdmin: can(c, "admin"),
                }}
              />
              <History
                title="Recent changes"
                owner="credential"
                path={`/credentials/${c.id}/history?topic=access`}
                auditLink={auditLink}
              />
            </>
          )}
        </PageSection>
      </ChartTone>
      {copying && c && <CopyModal kind="credential" item={c} onClose={() => setCopying(false)} />}
      {deleting && c && (
        <DeleteCredentialModal
          credential={c}
          usage={usage.data}
          onClose={() => setDeleting(false)}
          onDone={() => navigate("/credentials")}
        />
      )}
    </>
  );
}

/** The kind's settings, with the form's labels in its order; secrets only as set or not. */
function KindRows({ c }: { c: Credential }) {
  const mono = (v: string | null | undefined, empty?: string) =>
    v ? <span className="glodrik-mono glodrik-break">{v}</span> : none(empty);
  const certs = countCertificates(c.certificates ?? "");
  const settings = c.connection ?? {};
  const shown = c.kind === "ssh" ? connectionFields(c.platform, settings) : [];
  const validated = shown.includes("cert_validation");
  return (
    <>
      {c.kind === "proxy" && <Row term="Proxy URL">{mono(c.url)}</Row>}
      {c.kind === "galaxy" && (
        <>
          <Row term="Server URL">{mono(c.url)}</Row>
          <Row term="Auth URL">{mono(c.auth_url, "None")}</Row>
        </>
      )}
      {["netbox", "foreman", "checkmk"].includes(c.kind) && <Row term="URL">{mono(c.url)}</Row>}
      {c.kind === "registry" && <Row term="Registry">{mono(c.url)}</Row>}
      {c.kind === "smtp" && <Row term="Server">{mono(c.url)}</Row>}
      {c.kind === "entra" && (
        <>
          <Row term="Tenant ID">{mono((c.url ?? "").split("/").pop())}</Row>
          <Row term="Client ID">{mono(c.username)}</Row>
        </>
      )}
      {c.kind === "vault" && <Row term="Vault ID">{mono(c.username, "None: the default ID")}</Row>}
      {["ssh", "scm", "proxy", "foreman", "aws", "checkmk", "smtp", "registry"].includes(
        c.kind,
      ) && (
        <Row term={usernameLabel(c.kind)}>
          {c.username || none(c.kind === "scm" ? "None: the URL names it" : "None")}
        </Row>
      )}
      {c.kind === "ssh" && <Row term="Platform">{platformLabel(c.platform)}</Row>}
      {shown.includes("type") && <Row term="Connection">{connectionLabel(settings, "type")}</Row>}
      {shown.includes("auth") && <Row term="Login method">{connectionLabel(settings, "auth")}</Row>}
      {secretFields(c.kind, c.platform, settings).map((f) => (
        <Row key={f} term={secretLabel(c.kind, f)}>
          {c.ask_at_launch.includes(f) ? (
            <SettingStatus enabled>Prompt on launch</SettingStatus>
          ) : (
            <SettingStatus enabled={isSet(c, f)}>{isSet(c, f) ? "Set" : "Not set"}</SettingStatus>
          )}
        </Row>
      ))}
      {shown.includes("protocol") && (
        <Row term="Protocol">{connectionLabel(settings, "protocol")}</Row>
      )}
      {shown.includes("port") && (
        <Row term="Port">{settings.port ?? `Default: ${defaultPort(c.platform, settings)}`}</Row>
      )}
      {shown.includes("shell_type") && (
        <Row term="Shell">{connectionLabel(settings, "shell_type")}</Row>
      )}
      {shown.includes("message_encryption") && (
        <Row term="Message encryption">{connectionLabel(settings, "message_encryption")}</Row>
      )}
      {shown.includes("domain_controllers") && (
        <Row term="Domain controllers">
          {mono(settings.domain_controllers?.join(", "), "None: DNS finds them")}
        </Row>
      )}
      {(c.kind === "ca" || c.kind === "smtp" || validated) && (
        <Row term={c.kind === "ca" ? "Certificates" : "Server certificate authorities"}>
          {certs ? `${certs} certificate${certs === 1 ? "" : "s"}` : none("None: the system's")}
        </Row>
      )}
      {validated && (
        <Row term="Ignore certificate validation">
          <SettingStatus enabled={settings.cert_validation === false} />
        </Row>
      )}
      {c.kind === "environment" && (
        <Row term="Entries">
          {c.environment?.length ? (
            <span className="glodrik-tags">
              {c.environment.map((e) => (
                <Label key={e.name} isCompact className="glodrik-mono">
                  {e.name}
                  {e.file ? " (file)" : ""}
                </Label>
              ))}
            </span>
          ) : (
            none()
          )}
        </Row>
      )}
    </>
  );
}

/** Where it's set, as what; places the user can't see are counted. */
function UsedBy({ usage, error }: { usage?: CredentialUsage; error: string | null }) {
  const uses = usage?.uses ?? [];
  const { sorted, th } = useSort(uses, {
    where: (u) => u.name,
    kind: (u) => USE_KINDS[u.kind] ?? u.kind,
    as: (u) => u.role,
  });
  return (
    <>
      <Card
        title="Used by"
        subtitle={
          usage?.hidden
            ? `and ${usage.hidden} place${usage.hidden === 1 ? "" : "s"} you can't see`
            : undefined
        }
        after={
          uses.length > 0 && (
            <Table aria-label="Used by" variant="compact">
              <Thead>
                <Tr>
                  <Th sort={th("where")}>Where</Th>
                  <Th sort={th("kind")}>Kind</Th>
                  <Th sort={th("as")}>As</Th>
                </Tr>
              </Thead>
              <Tbody>
                {sorted.map((u) => (
                  <Tr key={`${u.kind}:${u.id}:${u.role}`}>
                    <Td dataLabel="Where">
                      {u.kind in KIND_ICONS ? (
                        <KindLink kind={u.kind as IconKind} to={placeLink(u)}>
                          {u.name}
                        </KindLink>
                      ) : (
                        <Link to={placeLink(u)}>{u.name}</Link>
                      )}
                    </Td>
                    <Td dataLabel="Kind">{USE_KINDS[u.kind] ?? u.kind}</Td>
                    <Td dataLabel="As">{u.role}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {usage && !uses.length ? (
          <Row term="Places">{none(usage.hidden ? "None you can see" : "Nothing uses it yet")}</Row>
        ) : undefined}
      </Card>
      {error && <Alert variant="danger" isInline isPlain title={error} />}
    </>
  );
}
