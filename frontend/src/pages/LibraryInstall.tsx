// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// How to install from the Library and publish to it (docs: design/library.md#installing): the organization's
// URL, an ansible.cfg and a requirements.yml with collections and roles to copy, and the user's API tokens. The token isn't written into the
// ansible.cfg: ansible-galaxy reads it from the environment.

import { Button, PageSection, Title } from "@patternfly/react-core";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import { useState } from "react";
import { Link } from "react-router";
import { api, type Collection } from "../api";
import { ApiTokensModal } from "../components/ApiTokens";
import { CopyButton } from "../components/CopyButton";
import { Card, Row } from "../components/DetailCard";
import { useLoad } from "../components/useLoad";
import { ansibleCfg, libraryUrl, requirementsYml } from "../library";
import { useOrg } from "../org";
import "./project-detail.css";
import "./library.css";

function Snippet({ text, label }: { text: string; label: string }) {
  return (
    <div className="glodrik-copy-line">
      <pre className="glodrik-docs-code">{text}</pre>
      <CopyButton text={text} label={label} />
    </div>
  );
}

export function LibraryInstallPage() {
  const { current: org } = useOrg();
  const [tokens, setTokens] = useState(false);
  const collections = useLoad(
    (s) =>
      org ? api.get<Collection[]>(`/collections?organization=${org.id}`, s) : Promise.resolve([]),
    [org?.id],
  );
  const roles = useLoad(
    (s) =>
      org
        ? api.get<Collection[]>(`/collections?organization=${org.id}&kind=role`, s)
        : Promise.resolve([]),
    [org?.id],
  );
  if (!org) return null;
  const url = libraryUrl(window.location.origin, org.name);
  const env = "export ANSIBLE_GALAXY_SERVER_GLODRIK_TOKEN=…";
  // The most recently changed collection and role as the example; ansible-galaxy install takes both sections.
  const newest = (list: Collection[] | undefined) =>
    (list ?? [])
      .filter((c) => c.latest_version)
      .sort((a, b) => b.updated_at.localeCompare(a.updated_at))
      .slice(0, 1)
      .map((c) => ({ name: `${c.namespace}.${c.name}`, version: c.latest_version }));
  const sections = [
    ...newest(collections.data).map((c) => requirementsYml([c])),
    ...newest(roles.data).map((r) => requirementsYml([r], "role")),
  ];
  const requirements = sections.length
    ? `---\n${sections.map((y) => y.replace(/^---\n/, "")).join("")}`
    : null;
  const install = "ansible-galaxy install -r requirements.yml";
  const publish =
    "ansible-galaxy collection build --output-path dist\nansible-galaxy collection publish dist/*.tar.gz";
  return (
    <>
      <PageSection>
        <Title headingLevel="h1">Install</Title>
        <p className="glodrik-muted">
          The Library is a Galaxy server: ansible-galaxy installs from it and publishes to it.
          Glodrik's own syncs and test runs use it through the organization's Galaxy servers.
        </p>
      </PageSection>
      <PageSection isFilled>
        <div className="glodrik-project-details glodrik-library-install">
          <div className="glodrik-card-column">
            <Card title="Server">
              <Row term="URL">
                <span className="glodrik-copy-line">
                  <code className="glodrik-mono glodrik-break">{url}</code>
                  <CopyButton text={url} label="the URL" />
                </span>
              </Row>
              <Row term="ansible.cfg">
                <Snippet text={ansibleCfg(url)} label="ansible.cfg" />
              </Row>
              <Row term="API tokens">
                <Button variant="link" isInline icon={<KeyIcon />} onClick={() => setTokens(true)}>
                  Create a token
                </Button>
              </Row>
              <Row term="Token">
                <Snippet text={env} label="the token's variable" />
              </Row>
            </Card>
            <Card title="Install">
              {requirements && (
                <Row term="requirements.yml">
                  <Snippet text={requirements} label="requirements.yml" />
                </Row>
              )}
              <Row term="Command">
                <Snippet text={install} label="the install command" />
              </Row>
              <Row term="Content">
                <span>
                  <Link to="/library/collections">Collections</Link>,{" "}
                  <Link to="/library/roles">roles</Link>
                </span>
              </Row>
            </Card>
            <Card title="Publish">
              <Row term="Commands">
                <Snippet text={publish} label="the publish commands" />
              </Row>
              <Row term="Who may">
                Editors of the <Link to="/library/namespaces">namespace</Link>, with their token
              </Row>
            </Card>
          </div>
        </div>
      </PageSection>
      {tokens && <ApiTokensModal onClose={() => setTokens(false)} />}
    </>
  );
}
