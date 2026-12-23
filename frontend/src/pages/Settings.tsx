// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The settings page: installation-wide settings for system admins, on the form page's
 * blueprint. A setting the environment sets is shown locked with its variable; the others are saved in Glodrik and
 * apply at once. Secrets are write-only (SecretInput). */

import {
  Alert,
  Button,
  Checkbox,
  Form,
  FormGroup,
  PageSection,
  TextArea,
  TextInput,
  Title,
} from "@patternfly/react-core";
import { useEffect, useMemo, useState } from "react";
import { api, type SettingItem } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { FieldHelp, Helper, MenuSelect, Seconds, Section } from "../components/FormCard";
import { SecretInput } from "../components/SecretInput";
import { useLoad } from "../components/useLoad";
import "./project-form.css";

type Kind = "url" | "text" | "secret" | "choice" | "number" | "list" | "bool" | "pem" | "patterns";
interface FieldDef {
  key: string;
  label: string;
  kind: Kind;
  help: React.ReactNode;
  unit?: string;
  min?: number;
  max?: number;
  wide?: boolean;
  options?: { value: string; label: string }[];
}

const DATE_FORMATS = [
  { value: "iso", label: "2026-11-28 15:00" },
  { value: "eu", label: "28.11.2026 15:00" },
  { value: "uk", label: "28/11/2026 15:00" },
  { value: "us", label: "11/28/2026 3:00 PM" },
];

const SECTIONS: { title: string; fields: FieldDef[] }[] = [
  {
    title: "General",
    fields: [
      {
        key: "public_url",
        label: "Public address",
        kind: "url",
        wide: true,
        help: "The address users open Glodrik at: notification links point there, and single sign-on returns there.",
      },
      {
        key: "host_request_url",
        label: "Host request address",
        kind: "url",
        wide: true,
        help: "The address hosts call for host requests, on the host request port, such as https://glodrik.example.com:8444. Templates show it, and jobs hand it to the hosts.",
      },
      {
        key: "date_format",
        label: "Date format",
        kind: "choice",
        options: DATE_FORMATS,
        help: "How dates and times read, in the UI and in notifications, for everyone. Date fields take them in this form.",
      },
    ],
  },
  {
    title: "Single sign-on",
    fields: [
      {
        key: "oidc_issuer",
        label: "Issuer",
        kind: "url",
        wide: true,
        help: "The OpenID Connect provider's issuer address. Empty turns single sign-on off.",
      },
      {
        key: "oidc_client_id",
        label: "Client ID",
        kind: "text",
        help: "The confidential client at the provider.",
      },
      {
        key: "oidc_client_secret",
        label: "Client secret",
        kind: "secret",
        help: "The client's secret.",
      },
      {
        key: "oidc_name",
        label: "Button name",
        kind: "text",
        help: 'The sign-in page\'s button: "Sign in with …".',
      },
      { key: "oidc_scopes", label: "Scopes", kind: "text", help: "Requested from the provider." },
      {
        key: "oidc_username_claim",
        label: "Username claim",
        kind: "text",
        help: "The claim that names a new user.",
      },
      {
        key: "oidc_groups_claim",
        label: "Groups claim",
        kind: "text",
        help: "The claim with the user's groups; a dotted name reads a nested claim (realm_access.roles).",
      },
      {
        key: "oidc_admin_groups",
        label: "Admin groups",
        kind: "list",
        wide: true,
        help: "Provider groups whose members are system admins, comma-separated; set at each sign-in. Empty: admins are set in Glodrik.",
      },
      {
        key: "oidc_link_by_name",
        label: "A first sign-in may take over a local user of the same name",
        kind: "bool",
        wide: true,
        help: "Its password is removed; never a system admin. Off: such a sign-in is refused.",
      },
      {
        key: "oidc_ca",
        label: "Provider certificate authorities",
        kind: "pem",
        wide: true,
        help: "PEM, besides the system's; only for a provider with a private CA.",
      },
    ],
  },
  {
    title: "Jobs and workers",
    fields: [
      {
        key: "cert_validity_hours",
        label: "Gateway certificates valid for",
        kind: "number",
        unit: "hours",
        min: 0.25,
        max: 168,
        help: "A job's certificate for its gateways. Open connections outlive it; only reconnects after that fail.",
      },
      {
        key: "worker_offline_seconds",
        label: "Worker offline after",
        kind: "number",
        unit: "seconds",
        min: 30,
        max: 86400,
        help: "Without a heartbeat for this long, a worker gets no jobs and its pending jobs are assigned again.",
      },
      {
        key: "no_worker_timeout_seconds",
        label: "Job waiting for a worker fails after",
        kind: "number",
        unit: "seconds",
        min: 0,
        max: 2592000,
        help: "A pending job no worker can take for this long ends with an error naming why. 0: it waits.",
      },
      {
        key: "fact_cache_hours",
        label: "Facts given to jobs for",
        kind: "number",
        unit: "hours",
        min: 0,
        max: 8760,
        help: "Jobs of templates with the fact cache get a host's facts this long after they were gathered. 0: always.",
      },
      {
        key: "test_run_max_mb",
        label: "Largest test run upload",
        kind: "number",
        unit: "MB",
        min: 1,
        max: 1024,
        help: "The working copy the CLI uploads, compressed; it may unpack to four times that.",
      },
      {
        key: "library_max_mb",
        label: "Largest Library upload",
        kind: "number",
        unit: "MB",
        min: 1,
        max: 10240,
        help: "A collection tarball published or uploaded to the Library.",
      },
      {
        key: "mask_patterns",
        label: "Masking patterns",
        kind: "patterns",
        wide: true,
        help: (
          <>
            Regular expressions (Python), one per line, masked in job output before it's stored,
            besides the built-in detectors: private keys, AWS keys, GitHub and GitLab tokens, JWTs,
            authorization headers, passwords in addresses, and values named like a password, secret
            or token. With a group, only the group's text is masked.
          </>
        ),
      },
    ],
  },
  {
    title: "Monitoring",
    fields: [
      {
        key: "otlp_endpoint",
        label: "OpenTelemetry endpoint",
        kind: "url",
        wide: true,
        help: (
          <>
            An OTLP/HTTP collector's base address (http://collector:4318): the API and the workers
            send their metrics, traces and logs there, from now on. A worker's own
            OTEL_EXPORTER_OTLP_ENDPOINT wins. Empty: nothing is sent.
          </>
        ),
      },
      {
        key: "otlp_headers",
        label: "OpenTelemetry headers",
        kind: "secret",
        wide: true,
        help: (
          <>
            Sent with every export, as key=value pairs, comma-separated, values URL-encoded
            (Authorization=Bearer%20…).
          </>
        ),
      },
    ],
  },
  {
    title: "Retention",
    fields: [
      {
        key: "event_retention_days",
        label: "Job output kept for",
        kind: "number",
        unit: "days",
        min: 0,
        max: 3650,
        help: "Days after a job finished until its output (the raw events) goes; its summary stays. 0 keeps it.",
      },
      {
        key: "commit_retention_days",
        label: "Commits kept for",
        kind: "number",
        unit: "days",
        min: 0,
        max: 3650,
        help: "Workers keep the commits of jobs that finished within this many days, besides each branch's latest sync. 0 keeps all.",
      },
      {
        key: "metrics_retention_15s_days",
        label: "Performance figures every 15 s kept for",
        kind: "number",
        unit: "days",
        min: 1,
        max: 30,
        help: "The topology's graphs of the last hour and day read these.",
      },
      {
        key: "metrics_retention_1m_days",
        label: "Performance figures per minute kept for",
        kind: "number",
        unit: "days",
        min: 1,
        max: 90,
        help: "The topology's graphs of the last week read these.",
      },
      {
        key: "metrics_retention_1h_days",
        label: "Performance figures per hour kept for",
        kind: "number",
        unit: "days",
        min: 1,
        max: 3650,
        help: "The topology's graphs of longer periods read these.",
      },
    ],
  },
];
const FIELDS = SECTIONS.flatMap((s) => s.fields);

/** A setting's value as the form holds it: text (numbers and lists too) or a checkbox's state. */
type Draft = string | boolean;
const toDraft = (f: FieldDef, v: unknown): Draft =>
  f.kind === "bool"
    ? Boolean(v)
    : f.kind === "list"
      ? ((v as string[] | null) ?? []).join(", ")
      : f.kind === "patterns"
        ? ((v as string[] | null) ?? []).join("\n")
        : v === null || v === undefined
          ? ""
          : String(v);
const fromDraft = (f: FieldDef, d: Draft): unknown =>
  f.kind === "bool"
    ? d
    : f.kind === "number"
      ? String(d).trim() === ""
        ? null
        : Number(d)
      : f.kind === "list"
        ? String(d)
            .split(",")
            .map((x) => x.trim())
            .filter(Boolean)
        : f.kind === "patterns"
          ? String(d)
              .split("\n")
              .filter((x) => x.trim())
          : String(d).trim();
const defaultText = (f: FieldDef, v: unknown) =>
  f.kind === "bool"
    ? v
      ? "on"
      : "off"
    : f.kind === "choice"
      ? f.options?.find((o) => o.value === v)?.label
      : f.kind === "number"
        ? `${v} ${f.unit}`
        : v === null || v === "" || (Array.isArray(v) && !v.length)
          ? undefined
          : String(v);

export function SettingsPage() {
  useBreadcrumb([{ label: "Settings" }]);
  const loaded = useLoad((s) => api.get<{ settings: SettingItem[] }>("/settings", s), []);
  const [items, setItems] = useState<SettingItem[] | null>(null);
  const [drafts, setDrafts] = useState<Record<string, Draft>>({});
  const [unlocked, setUnlocked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [saved, setSaved] = useState(false);
  const [check, setCheck] = useState<{ ok: boolean; text: string } | null>(null);

  function take(list: SettingItem[]) {
    setItems(list);
    setDrafts(
      Object.fromEntries(
        FIELDS.map((f) => [f.key, toDraft(f, list.find((x) => x.key === f.key)?.value)]),
      ),
    );
    setUnlocked(false);
  }
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (loaded.data) take(loaded.data.settings);
  }, [loaded.data]);
  const byKey = useMemo(() => Object.fromEntries((items ?? []).map((x) => [x.key, x])), [items]);

  const changed = useMemo(() => {
    if (!items) return {};
    const out: Record<string, unknown> = {};
    for (const f of FIELDS) {
      const item = byKey[f.key];
      if (!item || item.source === "environment") continue;
      if (f.kind === "secret") {
        if (unlocked) out[f.key] = String(drafts[f.key] ?? "");
        else if (!item.set && drafts[f.key]) out[f.key] = String(drafts[f.key]);
      } else if (
        JSON.stringify(fromDraft(f, drafts[f.key] ?? "")) !==
        JSON.stringify(fromDraft(f, toDraft(f, item.value)))
      ) {
        out[f.key] = fromDraft(f, drafts[f.key] ?? "");
      }
    }
    return out;
  }, [items, byKey, drafts, unlocked]);
  const dirty = Object.keys(changed).length > 0;

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!dirty || busy) return;
    setBusy(true);
    setError(null);
    setSaved(false);
    try {
      take((await api.patch<{ settings: SettingItem[] }>("/settings", changed)).settings);
      setSaved(true);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setBusy(false);
    }
  }

  async function checkProvider() {
    setCheck(null);
    const ca =
      byKey.oidc_ca?.source === "environment" ||
      drafts.oidc_ca === toDraft(FIELDS.find((f) => f.key === "oidc_ca")!, byKey.oidc_ca?.value)
        ? null
        : String(drafts.oidc_ca ?? "");
    try {
      const r = await api.post<{ authorization_endpoint: string }>("/settings/sso-check", {
        issuer: String(drafts.oidc_issuer ?? ""),
        ca,
      });
      setCheck({
        ok: true,
        text: `The provider answers; users sign in at ${r.authorization_endpoint}.`,
      });
    } catch (err) {
      setCheck({ ok: false, text: err instanceof Error ? err.message : String(err) });
    }
  }

  const set = (key: string, v: Draft) => {
    setDrafts((d) => ({ ...d, [key]: v }));
    setSaved(false);
  };

  function field(f: FieldDef) {
    const item = byKey[f.key];
    if (!item) return null;
    const locked = item.source === "environment";
    const id = `s-${f.key}`;
    const value = drafts[f.key] ?? "";
    const def = defaultText(f, item.default);
    const help = (
      <FieldHelp label={f.label}>
        {f.help}
        {def && <> Default: {def}.</>}
      </FieldHelp>
    );
    const note = locked && (
      <Helper>
        Set by <span className="glodrik-mono">{item.env}</span> in the environment
      </Helper>
    );
    if (f.kind === "bool") {
      return (
        <FormGroup key={f.key} fieldId={id} className="glodrik-form-wide">
          <Checkbox
            id={id}
            label={
              <>
                {f.label} {help}
              </>
            }
            isChecked={Boolean(value)}
            isDisabled={locked}
            onChange={(_e, on) => set(f.key, on)}
          />
          {note}
        </FormGroup>
      );
    }
    let input: React.ReactNode;
    if (f.kind === "secret") {
      input = locked ? (
        <TextInput
          id={id}
          value={item.set ? "ENCRYPTED" : ""}
          isDisabled
          className="glodrik-secret-locked"
        />
      ) : (
        <SecretInput
          id={id}
          label={f.label}
          value={String(value)}
          onChange={(v) => set(f.key, v)}
          stored={item.set}
          unlocked={unlocked}
          onUnlock={setUnlocked}
        />
      );
    } else if (f.kind === "choice") {
      input = (
        <MenuSelect
          id={id}
          value={String(value)}
          isDisabled={locked}
          onChange={(v) => set(f.key, v)}
          options={f.options!}
        />
      );
    } else if (f.kind === "number") {
      const n = Number(value);
      const ok = String(value).trim() === "" || (!Number.isNaN(n) && n >= f.min! && n <= f.max!);
      input = (
        <Seconds
          id={id}
          value={String(value)}
          onChange={(v) => set(f.key, v)}
          valid={ok}
          disabled={locked}
          unit={f.unit}
          min={f.min}
          max={f.max}
        />
      );
    } else if (f.kind === "pem" || f.kind === "patterns") {
      input = (
        <TextArea
          id={id}
          value={String(value)}
          rows={3}
          className="glodrik-mono"
          autoComplete="off"
          resizeOrientation="vertical"
          isDisabled={locked}
          onChange={(_e, v) => set(f.key, v)}
        />
      );
    } else {
      input = (
        <TextInput
          id={id}
          value={String(value)}
          isDisabled={locked}
          className={f.kind === "url" ? "glodrik-mono" : undefined}
          onChange={(_e, v) => set(f.key, v)}
        />
      );
    }
    return (
      <FormGroup
        key={f.key}
        label={f.label}
        fieldId={id}
        labelHelp={help}
        className={f.wide ? "glodrik-form-wide" : undefined}
      >
        {input}
        {note}
        {f.kind === "secret" && !locked && unlocked && !value && (
          <Helper>Removed when saved.</Helper>
        )}
      </FormGroup>
    );
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head glodrik-form-admin">
        <div className="glodrik-form-narrow glodrik-form-head">
          <div>
            <Title headingLevel="h1">Settings</Title>
            <p className="glodrik-muted">For the whole installation.</p>
          </div>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="settings-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {(loaded.error || error) && (
            <Alert variant="danger" isInline title={loaded.error ?? error} />
          )}
          {saved && (
            <Alert variant="success" isInline isPlain title="Settings saved; they apply now." />
          )}
          {items &&
            SECTIONS.map((s) => (
              <Section key={s.title} title={s.title}>
                <div className="glodrik-form-grid">
                  {s.fields.map(field)}
                  {s.title === "Single sign-on" && (
                    <div className="glodrik-form-wide">
                      <Button
                        variant="secondary"
                        onClick={() => void checkProvider()}
                        isDisabled={!String(drafts.oidc_issuer ?? "").trim()}
                      >
                        Check the provider
                      </Button>
                      {check && (
                        <Alert
                          variant={check.ok ? "success" : "danger"}
                          isInline
                          isPlain
                          title={check.text}
                          className="pf-v6-u-mt-sm"
                        />
                      )}
                    </div>
                  )}
                </div>
              </Section>
            ))}
          {items && (
            <div className="glodrik-form-actions">
              <Button
                variant="secondary"
                isDisabled={!dirty || busy}
                onClick={() => {
                  take(items);
                  setError(null);
                }}
              >
                Discard changes
              </Button>
              <Button type="submit" isLoading={busy} isDisabled={!dirty || busy}>
                Save changes
              </Button>
            </div>
          )}
        </Form>
      </PageSection>
    </>
  );
}
