// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A role or collection of a synced commit in full, beside the automation content's list (AGENTS.md, "Details
 * beside the list"), on the playbook's look (PlaybookDetails.tsx): where it comes from, and what its
 * meta/main.yml or collection manifest says. */
import { Button, Title } from "@patternfly/react-core";
import type FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import type { ContentItem } from "../api";
import { toneClass } from "../kindIcons";
import { directoryLabel, directoryOf } from "../projects";
import { Value } from "./PlaybookDetails";
import "../components/event-details.css";
import "./playbook-details.css";

export function ContentItemDetails({
  item,
  roles = [],
  noun,
  icon: Icon,
  href,
  onClose,
}: {
  /** roles: a collection's roles. */
  item: ContentItem;
  roles?: ContentItem[];
  noun: string;
  icon: typeof FileIcon;
  href: string | null;
  onClose: () => void;
}) {
  const repository = item.source === "repository";
  const meta = Object.entries(item.meta ?? {});
  return (
    <section
      className="glodrik-panel glodrik-event glodrik-playbook"
      aria-label={`${noun[0].toUpperCase()}${noun.slice(1)} details`}
    >
      <header className="glodrik-event-head">
        <Title headingLevel="h2" size="lg" className="glodrik-playbook-title">
          <Icon className={toneClass("automation")} aria-hidden />
          <span>{item.name}</span>
        </Title>
        <Button
          variant="plain"
          aria-label="Close the details"
          icon={<TimesIcon />}
          onClick={onClose}
        />
      </header>
      <div className="glodrik-event-body">
        <dl className="glodrik-event-facts">
          <div>
            <dt>Version</dt>
            <dd className="glodrik-mono">{item.version ?? "–"}</dd>
          </div>
          <div>
            <dt>Source</dt>
            <dd>{repository ? "Repository" : "Requirements file"}</dd>
          </div>
          {item.collection && (
            <div>
              <dt>Collection</dt>
              <dd className="glodrik-mono">{item.collection}</dd>
            </div>
          )}
          {repository && (
            <div>
              <dt>Directory</dt>
              <dd className="glodrik-mono">{directoryLabel(directoryOf(item.path))}</dd>
            </div>
          )}
          {item.description && (
            <div>
              <dt>Description</dt>
              <dd>{item.description}</dd>
            </div>
          )}
          {roles.length > 0 && (
            <div>
              <dt>Roles</dt>
              <dd className="glodrik-mono">
                {roles.map((r) => r.name.slice(item.name.length + 1)).join(", ")}
              </dd>
            </div>
          )}
        </dl>
        {item.meta === undefined && (
          <p className="glodrik-muted">Sync the project again to see its metadata.</p>
        )}
        {meta.length > 0 && (
          <section className="glodrik-event-change" aria-label="Metadata">
            <Title headingLevel="h3" size="md">
              Metadata
            </Title>
            <dl className="glodrik-event-facts">
              {meta.map(([k, v]) => (
                <div key={k}>
                  <dt>{k}</dt>
                  <dd>
                    <Value value={v} />
                  </dd>
                </div>
              ))}
            </dl>
          </section>
        )}
      </div>
      {href && (
        <footer className="glodrik-event-foot">
          <a
            href={href}
            target="_blank"
            rel="noopener noreferrer"
            className="pf-v6-c-button pf-m-secondary glodrik-event-view"
          >
            View source <ExternalLinkAltIcon />
          </a>
        </footer>
      )}
    </section>
  );
}
