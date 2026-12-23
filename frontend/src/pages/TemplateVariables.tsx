// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A template's Variables tab: for a host of its
 * inventory, what the playbook gives each play, worked out by Ansible in the template's EE on a worker (no task
 * runs): each variable's value, the layer and file it comes from, and the values it replaced. Glodrik's own
 * connection shows as references. The preview is in the URL (?preview=), the host too (?host=). */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  Flex,
  SearchInput,
  Spinner,
  Title,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
  Tooltip,
} from "@patternfly/react-core";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useEffect, useMemo, useState } from "react";
import { useSearchParams } from "react-router";
import { api, can, type Host, type PreviewPlay, type Template, type VariablePreview } from "../api";
import { CredentialLink } from "../components/CredentialIcon";
import { Card, Row } from "../components/DetailCard";
import { MenuSelect } from "../components/FormCard";
import { formatAgo, formatTime } from "../components/format";
import { GatewayLink } from "../components/GatewayLink";
import { useLoad } from "../components/useLoad";
import { useSort } from "../components/useSort";
import { yamlValue } from "../components/VarsField";
import {
  connectionRef,
  fileOf,
  type PreviewRow,
  previewBusy,
  previewRows,
} from "../variablePreview";
import "./template-variables.css";

const POLL_MS = 1000;
const SOURCE_LABELS = {
  template: "the template's",
  team: "the team's default",
  organization: "the organization's default",
};

function From({ from }: { from: PreviewRow["v"]["from"] }) {
  const file = fileOf(from);
  return (
    <span className="glodrik-var-from">
      <span className="glodrik-tag">{from.layer}</span>
      {file && <span className="glodrik-mono glodrik-muted glodrik-break"> {file}</span>}
    </span>
  );
}

const Value = ({ value }: { value: unknown }) => (
  <pre className="glodrik-mono glodrik-var-value">{yamlValue(value)}</pre>
);

function PlayVariables({
  play,
  index,
  query,
}: {
  play: PreviewPlay;
  index: number;
  query: string;
}) {
  const rows = useMemo(() => previewRows(play, query), [play, query]);
  const { sorted, th } = useSort(rows, {
    name: (r) => r.name,
    value: (r) => JSON.stringify(r.v.value),
    from: (r) => r.v.from.layer,
  });
  const title = `Play ${index + 1}: ${play.name || "(no name)"}`;
  return (
    <section aria-label={title} className="glodrik-var-play">
      <Flex
        alignItems={{ default: "alignItemsBaseline" }}
        gap={{ default: "gapSm" }}
        className="pf-v6-u-mb-sm"
      >
        <Title headingLevel="h2" size="md">
          {title}
        </Title>
        {play.hosts && (
          <span className="glodrik-muted">
            hosts: <span className="glodrik-mono">{play.hosts}</span>
          </span>
        )}
      </Flex>
      {play.error ? (
        <Alert variant="danger" isInline isPlain title={play.error} />
      ) : !play.applies ? (
        <p className="glodrik-muted">The host isn't in this play.</p>
      ) : (
        <div className="glodrik-panel">
          <Table aria-label={`Variables of ${title}`} variant="compact">
            <Thead>
              <Tr>
                <Th sort={th("name")} modifier="fitContent">
                  Variable
                </Th>
                <Th sort={th("value")}>Value</Th>
                <Th sort={th("from")} modifier="fitContent">
                  From
                </Th>
              </Tr>
            </Thead>
            <Tbody>
              {sorted.map(({ name, v }) => (
                <Tr key={name}>
                  <Td dataLabel="Variable" className="glodrik-mono">
                    {name}
                  </Td>
                  <Td dataLabel="Value">
                    <Value value={v.value} />
                    {v.templated && (
                      <span className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral glodrik-var-templated">
                        templated when the job runs
                      </span>
                    )}
                    {v.replaced.map((r, i) => (
                      <div key={i} className="glodrik-var-overridden">
                        <span className="glodrik-muted">replaces</span>{" "}
                        <s>
                          <Value value={r.value} />
                        </s>{" "}
                        <span className="glodrik-muted">from</span> <From from={r.from} />
                      </div>
                    ))}
                  </Td>
                  <Td dataLabel="From">
                    <From from={v.from} />
                  </Td>
                </Tr>
              ))}
              {!sorted.length && (
                <Tr>
                  <Td colSpan={3}>
                    <span className="glodrik-muted">{query ? "No variable matches" : "None"}</span>
                  </Td>
                </Tr>
              )}
            </Tbody>
          </Table>
        </div>
      )}
    </section>
  );
}

/** The connection Glodrik gives the host's jobs, as links to what's referred to: never values. */
function ConnectionCard({ p }: { p: VariablePreview }) {
  const cred = connectionRef(p, "credential"),
    gw = connectionRef(p, "gateway");
  const none = (
    <span className="glodrik-badge glodrik-badge-compact glodrik-badge-neutral">None</span>
  );
  const gone = (r: { name: string }) => (
    <span className="glodrik-muted">{r.name} (no longer exists)</span>
  );
  const from = (r: { from: string }) => <span className="glodrik-muted"> · from {r.from}</span>;
  return (
    <Card title="Connection">
      <Row term="Machine credential">
        {cred ? (
          <>
            {cred.known ? <CredentialLink c={cred} /> : gone(cred)}
            {from(cred)}
          </>
        ) : (
          none
        )}
      </Row>
      <Row term="Gateway">
        {gw ? (
          <>
            {gw.known ? <GatewayLink g={gw} /> : gone(gw)}
            {from(gw)}
          </>
        ) : (
          none
        )}
      </Row>
      <Row term="Vault credentials">
        {p.vaults.length ? (
          <span className="glodrik-var-vaults">
            {p.vaults.map((v) => (
              <span key={v.credential_id}>
                <span className="glodrik-mono">{v.vault_id}</span>:{" "}
                <CredentialLink c={{ id: v.credential_id, name: v.name, kind: v.kind }} />
                <span className="glodrik-muted"> · {SOURCE_LABELS[v.source]}</span>
              </span>
            ))}
          </span>
        ) : (
          none
        )}
      </Row>
    </Card>
  );
}

export function TemplateVariables({ t }: { t: Template }) {
  const [params, setParams] = useSearchParams();
  const previewId = params.get("preview");
  const [host, setHost] = useState(params.get("host") ?? "");
  const [query, setQuery] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const mayRun = can(t, "run");
  const hosts = useLoad(
    (s) =>
      t.inventory_id
        ? api.get<Host[]>(`/inventories/${t.inventory_id}/hosts`, s)
        : Promise.resolve([] as Host[]),
    [t.inventory_id],
  );
  const preview = useLoad(
    (s) =>
      previewId && mayRun
        ? api.get<VariablePreview>(`/templates/${t.id}/variable-previews/${previewId}`, s)
        : Promise.resolve(undefined),
    [t.id, previewId, mayRun],
  );
  const p = preview.data;
  const { reload } = preview;
  useEffect(() => {
    if (!previewBusy(p)) return;
    const timer = window.setTimeout(reload, POLL_MS);
    return () => window.clearTimeout(timer);
  }, [p, reload]);

  const show = async () => {
    if (!host) return;
    setBusy(true);
    setError(null);
    try {
      const made = await api.post<VariablePreview>(`/templates/${t.id}/variable-previews`, {
        host,
      });
      const next = new URLSearchParams(params);
      next.set("preview", made.id);
      next.set("host", host);
      setParams(next, { replace: true });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  };

  if (!mayRun) {
    return (
      <EmptyState titleText="Needs run on the template" headingLevel="h2">
        <EmptyStateBody>
          Working out a playbook's variables runs Ansible with the template's credentials, as a
          launch does.
        </EmptyStateBody>
      </EmptyState>
    );
  }
  if (!t.inventory_id) {
    return (
      <EmptyState titleText="No inventory" headingLevel="h2">
        <EmptyStateBody>
          Each launch chooses the inventory, so there are no hosts to work out variables for.
        </EmptyStateBody>
      </EmptyState>
    );
  }
  const plays = p?.result?.plays ?? [];
  return (
    <div className="glodrik-project-details">
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent alignItems="center">
            <ToolbarItem className="glodrik-toolbar-select">
              <MenuSelect
                id="variables-host"
                ariaLabel="Host"
                value={host}
                onChange={setHost}
                filter={(hosts.data?.length ?? 0) > 10}
                placeholder="Choose a host"
                options={(hosts.data ?? []).map((h) => ({ value: h.name, label: h.name }))}
              />
            </ToolbarItem>
            <ToolbarItem>
              <Button
                onClick={() => void show()}
                isLoading={busy || previewBusy(p)}
                isDisabled={!host || busy || previewBusy(p)}
              >
                Show variables
              </Button>
            </ToolbarItem>
            {plays.length > 0 && (
              <ToolbarItem align={{ default: "alignEnd" }}>
                <SearchInput
                  aria-label="Find a variable"
                  placeholder="Find a variable"
                  value={query}
                  onChange={(_e, v) => setQuery(v)}
                  onClear={() => setQuery("")}
                />
              </ToolbarItem>
            )}
          </ToolbarContent>
        </Toolbar>
      </div>
      {(error || hosts.error || preview.error) && (
        <Alert variant="danger" isInline title={error ?? hosts.error ?? preview.error} />
      )}
      {!p && !previewId && (
        <EmptyState titleText="Choose a host" headingLevel="h2">
          <EmptyStateBody>
            Ansible works out what the playbook gives each of the host's plays in the template's
            execution environment, at the commit a launch would run. No task runs and no host is
            contacted.
          </EmptyStateBody>
        </EmptyState>
      )}
      {previewBusy(p) && (
        <p className="glodrik-muted">
          <Spinner size="md" aria-label="Working it out" /> Ansible works out the variables of{" "}
          {p!.host}
          {p!.worker ? ` on ${p!.worker}` : ""}…
        </p>
      )}
      {p?.status === "failed" && <Alert variant="danger" isInline title={p.error ?? "Failed"} />}
      {p?.status === "done" && p.result && (
        <>
          <p className="glodrik-muted">
            {p.host} · Ansible {p.result.ansible}
            {p.project_revision && (
              <>
                {" "}
                · commit <span className="glodrik-mono">{p.project_revision.slice(0, 12)}</span>
                {p.project_branch && <> ({p.project_branch})</>}
              </>
            )}
            {p.finished_at && (
              <>
                {" "}
                ·{" "}
                <Tooltip content={formatTime(p.finished_at)}>
                  <span tabIndex={0}>{formatAgo(p.finished_at)}</span>
                </Tooltip>
              </>
            )}
          </p>
          {p.result.error && <Alert variant="danger" isInline title={p.result.error} />}
          {p.survey && (
            <Alert
              variant="info"
              isInline
              isPlain
              title="Without survey answers: a launch adds them as extra variables"
            />
          )}
          {(p.result.warnings ?? []).map((w) => (
            <Alert key={w} variant="warning" isInline isPlain title={w} />
          ))}
          <ConnectionCard p={p} />
          {plays.map((play, i) => (
            <PlayVariables key={i} play={play} index={i} query={query} />
          ))}
          <p className="glodrik-muted">
            What tasks set while the job runs (task vars, include_vars, set_fact, registered
            results, facts) isn't known before; templated values are rendered then.
          </p>
        </>
      )}
    </div>
  );
}
