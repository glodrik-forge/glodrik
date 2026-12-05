// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The About page (docs: design/ui-cli-and-tui.md, "About"): Glodrik's version as this UI was built and as the API
 * runs it, with Glodrik's links, for everyone; for system admins also every component's version (the topology's),
 * those differing from the API's marked. */
import { PageSection, Title } from "@patternfly/react-core";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { api, type User } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { Card, Row } from "../components/DetailCard";
import { formatDateTime } from "../components/format";
import { LogoMark } from "../components/Logo";
import { OpenListLink } from "../components/OpenListLink";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { COLLECTION_URL, DOCUMENTATION_URL, ISSUES_URL, SOURCE_URL } from "../links";
import { ICONS, services, type Topology } from "./Topology";
import "./about.css";

const UI_VERSION = String(import.meta.env.VITE_GLODRIK_VERSION ?? "unknown");
const COMMIT = String(import.meta.env.VITE_GLODRIK_COMMIT ?? "");
const BUILT = String(import.meta.env.VITE_GLODRIK_BUILT ?? "");
const LICENSE = "AGPL-3.0-or-later";
const COPYRIGHT = "2026 René Koch";

const external = (href: string, text: string) => (
  <a href={href} target="_blank" rel="noopener noreferrer">
    {text} <ExternalLinkAltIcon className="glodrik-about-external" />
  </a>
);

interface Part {
  key: string;
  kind: keyof typeof ICONS;
  name: string;
  sub: string;
  version: string;
}

/** Every component with its version: the services as the topology lists them, then the workers. */
function Components({
  topology,
  apiVersion,
}: {
  topology: Topology;
  apiVersion: string | undefined;
}) {
  const parts: Part[] = [
    ...services(topology).map((s) => ({
      key: s.key,
      kind: s.kind,
      name: s.name,
      sub: s.sub,
      version: s.version,
    })),
    ...topology.workers.map((w) => ({
      key: `worker:${w.id}`,
      kind: "worker" as const,
      name: "Worker",
      sub: w.name,
      version: w.version ?? "–",
    })),
  ];
  const { sorted, th } = useSort(parts, {
    component: (p) => p.name,
    where: (p) => p.sub,
    version: (p) => p.version,
  });
  // Glodrik's own parts share the API's version; PostgreSQL and Valkey have their own.
  const ours = (p: Part) => p.kind === "api" || p.kind === "worker";
  return (
    <Card
      title="Components"
      action={<OpenListLink to="/topology" list="topology" />}
      after={
        <Table aria-label="Components" variant="compact">
          <Thead>
            <Tr>
              <Th sort={th("component")}>Component</Th>
              <Th sort={th("where")}>Where</Th>
              <Th sort={th("version")}>Version</Th>
            </Tr>
          </Thead>
          <Tbody>
            {sorted.map((p) => {
              const Icon = ICONS[p.kind];
              const differs =
                ours(p) && apiVersion && p.version !== "–" && p.version !== apiVersion;
              return (
                <Tr key={p.key}>
                  <Td dataLabel="Component">
                    <span className="glodrik-about-part">
                      <Icon aria-hidden /> {p.name}
                    </span>
                  </Td>
                  <Td dataLabel="Where" className="glodrik-break">
                    {p.sub}
                  </Td>
                  <Td dataLabel="Version">
                    <span className="glodrik-mono">{p.version}</span>
                    {differs && (
                      <>
                        {" "}
                        <span className="glodrik-badge glodrik-badge-compact glodrik-badge-progress">
                          differs from the backend
                        </span>
                      </>
                    )}
                  </Td>
                </Tr>
              );
            })}
          </Tbody>
        </Table>
      }
    />
  );
}

interface ThirdParty {
  name: string;
  version: string;
  license: string;
}

/** The open source packages in this UI's build, as the build lists them (vite.config.ts); their texts beside them. */
function ThirdPartyCard() {
  const list = useLoad(async (signal) => {
    const r = await fetch("/third-party-licenses.json", { signal });
    // The development server answers with the page itself: the list exists in production builds only.
    return r.ok && r.headers.get("content-type")?.includes("json")
      ? ((await r.json()) as ThirdParty[])
      : null;
  }, []);
  const rows = list.data ?? [];
  const { sorted, th } = useSort(
    rows,
    { name: (p) => p.name, version: (p) => p.version, license: (p) => p.license },
    { key: "name", dir: "asc" },
  );
  const paging = usePaging(sorted, "");
  if (list.data === undefined) return null;
  return (
    <div>
      <Card
        title="Open source components"
        subtitle={list.data ? "In this UI's build" : undefined}
        action={list.data && external(`/third-party-licenses.txt`, "License texts")}
        after={
          list.data && (
            <Table aria-label="Open source components" variant="compact">
              <Thead>
                <Tr>
                  <Th sort={th("name")}>Package</Th>
                  <Th sort={th("version")}>Version</Th>
                  <Th sort={th("license")}>License</Th>
                </Tr>
              </Thead>
              <Tbody>
                {paging.shown.map((p) => (
                  <Tr key={`${p.name}@${p.version}`}>
                    <Td dataLabel="Package" className="glodrik-mono">
                      {p.name}
                    </Td>
                    <Td dataLabel="Version" className="glodrik-mono">
                      {p.version}
                    </Td>
                    <Td dataLabel="License">{p.license}</Td>
                  </Tr>
                ))}
              </Tbody>
            </Table>
          )
        }
      >
        {!list.data ? (
          <Row term="Packages">
            <span className="glodrik-muted">Listed in production builds</span>
          </Row>
        ) : undefined}
      </Card>
      {list.data && <TableFooter {...paging.footer} />}
    </div>
  );
}

export function AboutPage({ me }: { me: User }) {
  useBreadcrumb([{ label: "About" }]);
  const about = useLoad((s) => api.get<{ version: string }>("/about", s), []);
  const topology = useLoad(
    (s) => (me.is_admin ? api.get<Topology>("/topology", s) : Promise.resolve(undefined)),
    [me.is_admin],
  );
  const apiVersion = about.data?.version;
  return (
    <>
      <PageSection>
        <div className="glodrik-about-head">
          <LogoMark size={56} />
          <div>
            <Title headingLevel="h1">Glodrik</Title>
            <p className="glodrik-muted">An automation platform for Ansible.</p>
          </div>
        </div>
      </PageSection>
      <PageSection isFilled>
        <div className="glodrik-about-body">
          <div className="glodrik-card-grid glodrik-card-grid-even">
            <Card title="Version">
              <Row term="Glodrik">
                {apiVersion ? <span className="glodrik-mono">{apiVersion}</span> : "–"}
              </Row>
              <Row term="This UI">
                <span className="glodrik-mono">
                  {import.meta.env.DEV ? "development build" : UI_VERSION}
                </span>
              </Row>
              {COMMIT && (
                <Row term="Commit">
                  <a
                    href={`${SOURCE_URL}/commit/${COMMIT}`}
                    target="_blank"
                    rel="noopener noreferrer"
                    className="glodrik-mono"
                  >
                    {COMMIT.slice(0, 8)}
                  </a>
                </Row>
              )}
              {BUILT && <Row term="Built">{formatDateTime(BUILT)}</Row>}
            </Card>
            <Card title="Links">
              <Row term="Documentation">
                {external(DOCUMENTATION_URL, "Read the documentation")}
              </Row>
              <Row term="Source code">
                {external(
                  COMMIT ? `${SOURCE_URL}/tree/${COMMIT}` : SOURCE_URL,
                  "glodrik-forge/glodrik",
                )}
              </Row>
              <Row term="Problems and ideas">{external(ISSUES_URL, "Open an issue")}</Row>
            </Card>
            <Card title="License">
              <Row term="Glodrik">{external(`${SOURCE_URL}/blob/main/LICENSE`, LICENSE)}</Row>
              <Row term="glodrik.report collection">
                {external(`${COLLECTION_URL}/blob/main/LICENSE`, "GPL-3.0-or-later")}
              </Row>
              <Row term="Copyright">{COPYRIGHT}</Row>
            </Card>
          </div>
          {me.is_admin && topology.data && (
            <Components topology={topology.data} apiVersion={apiVersion} />
          )}
          <ThirdPartyCard />
        </div>
      </PageSection>
    </>
  );
}
