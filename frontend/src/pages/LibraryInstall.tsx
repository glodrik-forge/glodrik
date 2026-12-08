// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// Connect to an organization's Library, then install content or publish a collection (docs: design/library.md#installing).

import { Button, ExpandableSection, PageSection, Title } from "@patternfly/react-core";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import DownloadIcon from "@patternfly/react-icons/dist/esm/icons/download-icon";
import KeyIcon from "@patternfly/react-icons/dist/esm/icons/key-icon";
import LinkIcon from "@patternfly/react-icons/dist/esm/icons/link-icon";
import LockIcon from "@patternfly/react-icons/dist/esm/icons/lock-icon";
import UploadIcon from "@patternfly/react-icons/dist/esm/icons/upload-icon";
import { useState } from "react";
import { Link } from "react-router";
import { api, type Collection } from "../api";
import { ApiTokensModal } from "../components/ApiTokens";
import { CopyButton } from "../components/CopyButton";
import { Card } from "../components/DetailCard";
import { useLoad } from "../components/useLoad";
import { KIND_ICONS, toneClass } from "../kindIcons";
import { ansibleCfg, libraryUrl, requirementsYml } from "../library";
import { useOrg } from "../org";
import "./library.css";

const libraryTone = toneClass("library");
const OrganizationIcon = KIND_ICONS.organization;

function Snippet({ text, label, title }: { text: string; label: string; title?: string }) {
  return (
    <div className={`glodrik-library-snippet${title ? " glodrik-library-snippet-titled" : ""}`}>
      {title && (
        <div className={`glodrik-library-snippet-title glodrik-strong ${libraryTone}`}>{title}</div>
      )}
      <pre className="glodrik-docs-code">
        <code>{text}</code>
      </pre>
      <div className="glodrik-library-snippet-copy">
        <CopyButton text={text} label={label} />
      </div>
    </div>
  );
}

function GuideSteps({ steps }: { steps: { title: string; content: React.ReactNode }[] }) {
  return (
    <ol className="glodrik-library-steps">
      {steps.map(({ title, content }, index) => (
        <li key={title}>
          <span className={`glodrik-library-step-number ${libraryTone}`} aria-hidden="true">
            {index + 1}
          </span>
          <div className="glodrik-library-step-body">
            <h3 className="glodrik-strong">{title}</h3>
            {content}
          </div>
        </li>
      ))}
    </ol>
  );
}

function GuideDisclosure({
  title,
  className,
  children,
}: {
  title: string;
  className?: string;
  children: React.ReactNode;
}) {
  const [expanded, setExpanded] = useState(false);
  return (
    <ExpandableSection
      className={className}
      toggleText={title}
      isExpanded={expanded}
      onToggle={(_event, value) => setExpanded(value)}
    >
      {children}
    </ExpandableSection>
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
  const env = "export ANSIBLE_GALAXY_SERVER_GLODRIK_TOKEN='your-token'";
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

  return (
    <>
      <PageSection>
        <div className="glodrik-library-guide-head">
          <Title headingLevel="h1">Use the Library</Title>
          <p className="glodrik-muted">
            Install roles and collections, or publish your own collections.
          </p>
        </div>
      </PageSection>
      <PageSection isFilled>
        <div className="glodrik-library-guide">
          <Card
            title="Connect to Glodrik"
            headerDivider
            icon={<LinkIcon className={libraryTone} aria-hidden="true" />}
            action={
              <span className="glodrik-chip glodrik-library-organization">
                <OrganizationIcon aria-hidden="true" /> {org.name}
              </span>
            }
            after={
              <GuideSteps
                steps={[
                  {
                    title: "Configure the server",
                    content: (
                      <>
                        <p>Galaxy server URL</p>
                        <Snippet text={url} label="Galaxy server URL" />
                        <Snippet text={ansibleCfg(url)} label="ansible.cfg" title="ansible.cfg" />
                      </>
                    ),
                  },
                  {
                    title: "Create an API token",
                    content: (
                      <Button icon={<KeyIcon />} onClick={() => setTokens(true)}>
                        Create token
                      </Button>
                    ),
                  },
                  {
                    title: "Set your token",
                    content: <Snippet text={env} label="token command" />,
                  },
                ]}
              />
            }
          />

          <div className="glodrik-library-tasks">
            <Card
              title="Install content"
              headerDivider
              icon={<DownloadIcon className={libraryTone} aria-hidden="true" />}
              after={
                <div className="glodrik-library-task">
                  <p className="glodrik-muted">Install from your requirements file.</p>
                  <Snippet text={install} label="install command" title="Terminal" />
                  <div className="glodrik-library-browse">
                    <Link to="/library/collections">
                      Browse collections <ArrowRightIcon aria-hidden="true" />
                    </Link>
                    <Link to="/library/roles">
                      Browse roles <ArrowRightIcon aria-hidden="true" />
                    </Link>
                  </div>
                  {requirements && (
                    <GuideDisclosure title="Example requirements.yml">
                      <Snippet text={requirements} label="requirements.yml" />
                    </GuideDisclosure>
                  )}
                </div>
              }
            />

            <Card
              title="Publish a collection"
              headerDivider
              icon={<UploadIcon className={libraryTone} aria-hidden="true" />}
              after={
                <div className="glodrik-library-task">
                  <GuideSteps
                    steps={[
                      {
                        title: "Build",
                        content: (
                          <Snippet
                            text="ansible-galaxy collection build --output-path dist"
                            label="build command"
                          />
                        ),
                      },
                      {
                        title: "Publish",
                        content: (
                          <Snippet
                            text="ansible-galaxy collection publish dist/*.tar.gz"
                            label="publish command"
                          />
                        ),
                      },
                    ]}
                  />
                  <div className="glodrik-library-permission">
                    <LockIcon aria-hidden="true" />
                    <div>
                      <h3 className="glodrik-strong">Required permission</h3>
                      <p>
                        <Link to="/library/namespaces">Namespace</Link> Editor access and an API
                        token
                      </p>
                    </div>
                  </div>
                </div>
              }
            />
          </div>

          <GuideDisclosure
            className="glodrik-panel glodrik-library-context"
            title="Using this library in Glodrik"
          >
            <p>
              Glodrik’s own syncs and test runs use this library through the organization’s Galaxy
              servers.
            </p>
          </GuideDisclosure>
        </div>
      </PageSection>
      {tokens && <ApiTokensModal onClose={() => setTokens(false)} />}
    </>
  );
}
