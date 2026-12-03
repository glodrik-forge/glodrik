// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** One playbook of a synced commit in full, beside the automation content's list (AGENTS.md, "Details beside the
 * list"): its name and path, every play's options as the file has them, and the file at the synced commit,
 * without tasks, handlers and variables (the worker leaves them out: they can be long). */
import { Button, Title } from "@patternfly/react-core";
import ExternalLinkAltIcon from "@patternfly/react-icons/dist/esm/icons/external-link-alt-icon";
import FileIcon from "@patternfly/react-icons/dist/esm/icons/file-alt-icon";
import TimesIcon from "@patternfly/react-icons/dist/esm/icons/times-icon";
import { type ContentPlaybook, shortCommit } from "../api";
import { yamlValue } from "../components/VarsField";
import { toneClass } from "../kindIcons";
import { playTitle } from "../projects";
import "../components/event-details.css";
import "./playbook-details.css";

/** A scalar as text (a web address as a link), a list of scalars comma-separated, anything else as YAML. */
export function Value({ value }: { value: unknown }) {
  const scalar = (v: unknown) => v === null || ["string", "number", "boolean"].includes(typeof v);
  const text = (v: unknown) =>
    typeof v === "string" && /^https?:\/\/\S+$/i.test(v) ? (
      <a href={v} target="_blank" rel="noopener noreferrer">
        {v}
      </a>
    ) : (
      String(v)
    );
  if (scalar(value)) return <>{text(value)}</>;
  if (Array.isArray(value) && value.every(scalar))
    return (
      <>
        {value.map((v, i) => (
          <span key={i}>
            {i > 0 && ", "}
            {text(v)}
          </span>
        ))}
      </>
    );
  return <pre className="glodrik-mono glodrik-playbook-yaml">{yamlValue(value)}</pre>;
}

/** The tags per play, as ansible-playbook --list-tags reports them (the play's own and its tasks', not those in
 * files included dynamically), or why Ansible couldn't list them. */
function Tags({ playbook }: { playbook: ContentPlaybook }) {
  const tags = playbook.tags;
  const plays = playbook.plays ?? [];
  // Named as the plays above while they're the same plays (imports bring in plays of their own).
  const same =
    tags?.length === plays.length &&
    !plays.some((p) => p.import_playbook ?? p["ansible.builtin.import_playbook"]);
  const label = (name: string, i: number) => (same ? playTitle(plays[i]!, i) : name);
  return (
    <section className="glodrik-event-change" aria-label="Tags">
      <Title headingLevel="h3" size="md">
        Tags
      </Title>
      {playbook.tags_error ? (
        <p className="glodrik-muted glodrik-break">
          Ansible couldn't list them: {playbook.tags_error}
        </p>
      ) : !tags ? (
        <p className="glodrik-muted">Sync the project again to see its tags.</p>
      ) : !tags.some((p) => p.tags.length) ? (
        <p className="glodrik-muted">None</p>
      ) : (
        <dl className="glodrik-event-facts">
          {tags.map((p, i) => (
            <div key={i}>
              <dt>{label(p.play, i)}</dt>
              <dd>
                {p.tags.length ? (
                  <span className="glodrik-playbook-tags">
                    {p.tags.map((t) => (
                      <span key={t} className="glodrik-chip glodrik-mono">
                        {t}
                      </span>
                    ))}
                  </span>
                ) : (
                  <span className="glodrik-muted">None</span>
                )}
              </dd>
            </div>
          ))}
        </dl>
      )}
    </section>
  );
}

export function PlaybookDetails({
  playbook,
  revision,
  href,
  onClose,
}: {
  playbook: ContentPlaybook;
  revision: string;
  href: string | null;
  onClose: () => void;
}) {
  const plays = playbook.plays;
  const more = playbook.plays_more ?? 0;
  return (
    <section className="glodrik-panel glodrik-event glodrik-playbook" aria-label="Playbook details">
      <header className="glodrik-event-head">
        <Title headingLevel="h2" size="lg" className="glodrik-playbook-title">
          <FileIcon className={toneClass("automation")} aria-hidden />
          <span>{playbook.path.split("/").pop()}</span>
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
            <dt>Path</dt>
            <dd className="glodrik-mono">{playbook.path}</dd>
          </div>
          {plays && (
            <div>
              <dt>Plays</dt>
              <dd>{plays.length + more}</dd>
            </div>
          )}
          <div>
            <dt>Revision</dt>
            <dd className="glodrik-mono" title={revision}>
              {shortCommit(revision).slice(0, 8)}
            </dd>
          </div>
        </dl>
        {!plays && <p className="glodrik-muted">Sync the project again to see its plays.</p>}
        {plays?.map((play, i) => (
          <section key={i} className="glodrik-event-change" aria-label={`Play ${i + 1}`}>
            <Title headingLevel="h3" size="md">
              {playTitle(play, i)}
            </Title>
            <dl className="glodrik-event-facts">
              {Object.entries(play)
                .filter(([k]) => k !== "name")
                .map(([k, v]) => (
                  <div key={k}>
                    <dt>{k}</dt>
                    <dd>
                      <Value value={v} />
                    </dd>
                  </div>
                ))}
            </dl>
          </section>
        ))}
        {more > 0 && (
          <p className="glodrik-muted">
            {more} more play{more === 1 ? " isn't" : "s aren't"} shown.
          </p>
        )}
        {plays && <Tags playbook={playbook} />}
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
