// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A schedule's form (/schedules/new, /schedules/:id/edit; docs: design/schedules.md): what it runs, when (a rule
// the API's recurrence.py understands, in a time zone), and for a template its limit, extra variables and survey
// answers. Beside the "When" fields, the next runs as the API works them out, while the rule is typed. Laid out like
// the project form (the blueprint): one centred column, help beside the labels, the actions below the last card.

import {
  Alert,
  Button,
  Checkbox,
  Flex,
  Form,
  FormGroup,
  InputGroup,
  InputGroupItem,
  InputGroupText,
  PageSection,
  Radio,
  TextArea,
  TextInput,
} from "@patternfly/react-core";
import { useEffect, useMemo, useState } from "react";
import { useNavigate, useParams, useSearchParams } from "react-router";
import {
  api,
  can,
  type Frequency,
  type InventorySource,
  type Named,
  type Project,
  type RemoteSource,
  type Rule,
  type Schedule,
  type ScheduleTarget,
  type Template,
  type Weekday,
} from "../api";
import { DateField, TimeField } from "../components/DateField";
import { KindLink } from "../components/DetailCard";
import { FieldHelp, HelpCheckbox, MenuSelect, Section } from "../components/FormCard";
import { formatClock, formatDateTime, TIME_ZONE, ZONES } from "../components/format";
import { KindTitle } from "../components/KindTitle";
import { TARGET_LABELS, targetKind, targetLink } from "../components/SchedulesList";
import { SurveyWizard } from "../components/SurveyWizard";
import { useLoad } from "../components/useLoad";
import { parseVars, VarsField, VarsView, varsText } from "../components/VarsField";
import { useOrg } from "../org";
import { SECRET } from "../survey";
import "./project-form.css";
import { useBreadcrumb } from "../breadcrumb";

const FREQUENCIES: { value: Frequency; label: string; unit?: [string, string] }[] = [
  { value: "once", label: "Once" },
  { value: "minutes", label: "Every few minutes", unit: ["minute", "minutes"] },
  { value: "hours", label: "Hourly", unit: ["hour", "hours"] },
  { value: "days", label: "Daily", unit: ["day", "days"] },
  { value: "weeks", label: "Weekly", unit: ["week", "weeks"] },
  { value: "months", label: "Monthly", unit: ["month", "months"] },
];
const WEEKDAYS: [Weekday, string][] = [
  ["mon", "Mon"],
  ["tue", "Tue"],
  ["wed", "Wed"],
  ["thu", "Thu"],
  ["fri", "Fri"],
  ["sat", "Sat"],
  ["sun", "Sun"],
];
const NTHS: [number, string][] = [
  [1, "first"],
  [2, "second"],
  [3, "third"],
  [4, "fourth"],
  [5, "fifth"],
  [-1, "last"],
];

/** "1, 15, last" ⇄ [1, 15, -1]; null if it can't be read. */
export function parseMonthdays(text: string): number[] | null {
  const parts = text.split(/[,\s]+/).filter(Boolean);
  const out = parts.map((p) =>
    /^last$/i.test(p) ? -1 : /^\d{1,2}$/.test(p) && +p >= 1 && +p <= 31 ? +p : NaN,
  );
  return out.length && out.every((n) => !Number.isNaN(n)) ? out : null;
}
const monthdaysText = (days: number[]) =>
  days.map((d) => (d === -1 ? "last" : String(d))).join(", ");

/** "03:00, 15:30" or "3:00 AM, 3:30 PM" ⇄ ["03:00", "15:30"]; null if it can't be read. */
export function parseTimes(text: string): string[] | null {
  const parts = text
    .split(/,/)
    .map((p) => p.trim())
    .filter(Boolean);
  const out = parts.map((p) => {
    const m = p.match(/^(\d{1,2}):(\d{2})\s*([ap]\.?m\.?)?$/i);
    if (!m || +m[2]! >= 60) return null;
    let h = +m[1]!;
    if (m[3]) {
      if (h < 1 || h > 12) return null;
      h = (h % 12) + (/^p/i.test(m[3]) ? 12 : 0);
    }
    return h < 24 ? `${String(h).padStart(2, "0")}:${m[2]}` : null;
  });
  return out.length && out.every(Boolean) ? (out as string[]) : null;
}
/** HH:MM as the format shows it: "15:30", "3:30 PM". */
const timeText = (hhmm: string) => formatClock(`2000-01-01T${hhmm}:00`);

function tomorrowAt(hhmm: string): string {
  const d = new Date(Date.now() + 86400e3);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${hhmm}`;
}

interface Preview {
  rule: Rule | null;
  text: string | null;
  runs: string[];
  error: string | null;
}

export function ScheduleFormPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const { current: org } = useOrg();
  const schedule = useLoad(
    (s) => (id ? api.get<Schedule>(`/schedules/${id}`, s) : Promise.resolve(undefined)),
    [id],
  );
  if (id && !schedule.data) {
    return (
      <PageSection>
        {schedule.error ? (
          <Alert variant="danger" isInline title={schedule.error} />
        ) : (
          <span className="glodrik-muted">Loading…</span>
        )}
      </PageSection>
    );
  }
  const s = schedule.data;
  const initial: { kind: ScheduleTarget; id: string; inventory: string } = s
    ? { kind: s.target_type, id: s.target_id, inventory: s.inventory_id ?? "" }
    : params.get("project")
      ? { kind: "project", id: params.get("project")!, inventory: "" }
      : params.get("remote_source")
        ? { kind: "remote_source", id: params.get("remote_source")!, inventory: "" }
        : params.get("inventory")
          ? {
              kind: "inventory_source",
              id: params.get("source") ?? "",
              inventory: params.get("inventory")!,
            }
          : { kind: "template", id: params.get("template") ?? "", inventory: "" };
  // Opened from an object's Schedules tab (a new one with its target, an edit with ?from=tab): the way back is that tab.
  const origin: Origin | null = s
    ? params.get("from") === "tab"
      ? s.target_type === "inventory_source"
        ? { kind: "inventory", id: s.inventory_id ?? "" }
        : { kind: s.target_type, id: s.target_id }
      : null
    : params.get("project")
      ? { kind: "project", id: params.get("project")! }
      : params.get("remote_source")
        ? { kind: "remote_source", id: params.get("remote_source")! }
        : params.get("inventory")
          ? { kind: "inventory", id: params.get("inventory")! }
          : params.get("template")
            ? { kind: "template", id: params.get("template")! }
            : null;
  return (
    <ScheduleForm
      key={id ?? "new"}
      schedule={s}
      initial={initial}
      origin={origin}
      organizationId={s?.organization_id ?? org?.id}
    />
  );
}

/** The object whose Schedules tab the form was opened from. */
type Origin = { kind: "template" | "project" | "inventory" | "remote_source"; id: string };
/** path: the pages; api: where the object loads, if not there. */
const ORIGINS: Record<Origin["kind"], { path: string; label: string; api?: string }> = {
  template: { path: "/templates", label: "Templates" },
  project: { path: "/projects", label: "Projects" },
  inventory: { path: "/inventories", label: "Inventories" },
  remote_source: {
    path: "/library/remote-sources",
    label: "Remote sources",
    api: "/remote-sources",
  },
};

function ScheduleForm({
  schedule,
  initial,
  origin,
  organizationId,
}: {
  schedule?: Schedule;
  initial: { kind: ScheduleTarget; id: string; inventory: string };
  origin: Origin | null;
  organizationId?: string;
}) {
  const navigate = useNavigate();
  const [kind, setKind] = useState<ScheduleTarget>(initial.kind);
  const [targetId, setTargetId] = useState(initial.id);
  const [inventoryId, setInventoryId] = useState(initial.inventory);
  const org = organizationId ? `organization=${organizationId}` : "";
  const templates = useLoad(
    (sig) =>
      kind === "template" && !schedule
        ? api.get<Template[]>(`/templates?${org}`, sig)
        : Promise.resolve([]),
    [kind, org],
  );
  const projects = useLoad(
    (sig) =>
      kind === "project" && !schedule
        ? api.get<Project[]>(`/projects?${org}`, sig)
        : Promise.resolve([]),
    [kind, org],
  );
  const inventories = useLoad(
    (sig) =>
      kind === "inventory_source" && !schedule
        ? api.get<Named[]>(`/inventories?${org}`, sig)
        : Promise.resolve([]),
    [kind, org],
  );
  const remotes = useLoad(
    (sig) =>
      kind === "remote_source" && !schedule
        ? api.get<RemoteSource[]>(`/remote-sources?${org}`, sig)
        : Promise.resolve([]),
    [kind, org],
  );
  const sources = useLoad(
    (sig) =>
      kind === "inventory_source" && inventoryId
        ? api.get<InventorySource[]>(`/inventories/${inventoryId}/sources`, sig)
        : Promise.resolve([]),
    [kind, inventoryId],
  );
  const template = useLoad(
    (sig) =>
      kind === "template" && targetId
        ? api.get<Template>(`/templates/${targetId}`, sig)
        : Promise.resolve(undefined),
    [kind, targetId],
  );
  const t = template.data;

  const r = schedule?.rule;
  const [form, setForm] = useState({
    name: schedule?.name ?? "",
    description: schedule?.description ?? "",
    frequency: (r?.frequency ?? "days") as Frequency,
    interval: String(r?.interval ?? 1),
    start: r?.start ?? tomorrowAt("03:00"),
    times: (r?.times ?? []).map(timeText).join(", "),
    weekdays: r?.weekdays ?? ([] as Weekday[]),
    monthMode: r && !r.monthdays.length && r.weekdays_of_month.length ? "weekday" : "days",
    monthdays: monthdaysText(r?.monthdays ?? []),
    nth: String(r?.weekdays_of_month[0]?.nth ?? 1),
    nthWeekday: (r?.weekdays_of_month[0]?.weekday ?? "mon") as Weekday,
    end: r?.end ?? "",
    timezone: schedule?.timezone ?? TIME_ZONE,
    skip: (schedule?.overlap ?? "skip") === "skip",
    enabled: schedule?.enabled ?? true,
    limit: schedule?.limit ?? "",
    extra_vars: varsText(schedule?.extra_vars),
  });
  const set =
    <K extends keyof typeof form>(k: K) =>
    (v: (typeof form)[K]) =>
      setForm((f) => ({ ...f, [k]: v }));
  const [answers, setAnswers] = useState<Record<string, unknown> | null>(null); // null: unchanged
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const f = form.frequency;
  const daily = f === "days" || f === "weeks" || f === "months";
  const times = form.times.trim() ? parseTimes(form.times) : [];
  const monthdays = form.monthdays.trim() ? parseMonthdays(form.monthdays) : [];
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  const rule = useMemo(
    () => ({
      frequency: f,
      interval: Number(form.interval) || 0,
      start: form.start,
      ...(daily && times?.length ? { times } : {}),
      ...(f === "weeks" && form.weekdays.length ? { weekdays: form.weekdays } : {}),
      ...(f === "months" && form.monthMode === "days" && monthdays?.length ? { monthdays } : {}),
      ...(f === "months" && form.monthMode === "weekday"
        ? { weekdays_of_month: [{ nth: Number(form.nth), weekday: form.nthWeekday }] }
        : {}),
      ...(f !== "once" && form.end ? { end: form.end } : {}),
    }),
    [
      f,
      form.interval,
      form.start,
      daily,
      JSON.stringify(times),
      form.weekdays,
      form.monthMode,
      JSON.stringify(monthdays),
      form.nth,
      form.nthWeekday,
      form.end,
    ],
  );

  // The next runs, as the API works them out.
  const [preview, setPreview] = useState<Preview | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => {
      api
        .post<Preview>("/schedules/preview", { timezone: form.timezone, rule, count: 5 })
        .then(setPreview, (e: unknown) =>
          setPreview({ rule: null, text: null, runs: [], error: String(e) }),
        );
    }, 300);
    return () => clearTimeout(timer);
  }, [rule, form.timezone]);

  const extraVars = parseVars(form.extra_vars);
  const surveyed = !!t?.survey;
  const varsAllowed = !surveyed || (t && can(t, "edit"));
  const storedAnswers = answers ?? schedule?.survey ?? {};
  // Secret answers never show: the stored ones by name, new ones masked.
  const secretVars = new Set(
    (t?.survey?.pages ?? [])
      .flatMap((pg) => pg.questions)
      .filter((q) => q.type === "password")
      .map((q) => q.variable),
  );
  const shownAnswers = {
    ...Object.fromEntries(
      Object.entries(storedAnswers).map(([k, v]) => [k, secretVars.has(k) ? SECRET : v]),
    ),
    ...Object.fromEntries(
      (schedule?.secret_var_names ?? [])
        .filter((n) => answers === null || !(n in answers))
        .map((n) => [n, SECRET]),
    ),
  };
  const needsAnswers = surveyed && !schedule && answers === null;
  const valid =
    !!form.name.trim() &&
    !!targetId &&
    !!preview?.rule &&
    times !== null &&
    monthdays !== null &&
    extraVars !== null &&
    !needsAnswers;
  // Back to where it was opened: an object's Schedules tab, through the object in the breadcrumb, or the Schedules page.
  const originName = useLoad(
    (sig) =>
      origin
        ? api
            .get<{ name: string }>(
              `${ORIGINS[origin.kind].api ?? ORIGINS[origin.kind].path}/${origin.id}`,
              sig,
            )
            .then((o) => o.name)
        : Promise.resolve(undefined),
    [origin?.kind, origin?.id],
  );
  const back = origin ? `${ORIGINS[origin.kind].path}/${origin.id}?tab=schedules` : "/schedules";
  const last = { label: schedule ? `Edit ${schedule.name}` : "New schedule" };
  useBreadcrumb(
    origin ? [{ label: originName.data ?? "…", to: back }, last] : [last],
    origin ? { label: ORIGINS[origin.kind].label, to: ORIGINS[origin.kind].path } : undefined,
  );

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(),
      description: form.description.trim(),
      enabled: form.enabled,
      timezone: form.timezone,
      rule,
      overlap: form.skip ? "skip" : "run",
      ...(kind === "template"
        ? {
            limit: form.limit.trim() || null,
            extra_vars: varsAllowed ? extraVars : (schedule?.extra_vars ?? {}),
          }
        : {}),
      ...(kind === "template" && answers !== null ? { survey: answers } : {}),
    };
    setBusy(true);
    setError(null);
    try {
      if (schedule) await api.patch(`/schedules/${schedule.id}`, body);
      else await api.post("/schedules", { ...body, [`${kind}_id`]: targetId });
      navigate(back);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  const unit = FREQUENCIES.find((x) => x.value === f)?.unit;
  const zones = ZONES.includes(form.timezone) ? ZONES : [form.timezone, ...ZONES];
  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <div className="glodrik-form-narrow glodrik-form-head">
          <KindTitle kind="schedule">{schedule ? "Edit schedule" : "New schedule"}</KindTitle>
          <span className="glodrik-muted">
            <span className="glodrik-required">*</span> Required
          </span>
        </div>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="schedule-form" onSubmit={save} className="glodrik-form-main glodrik-form-narrow">
          {error && <Alert variant="danger" isInline title={error} />}
          <Section title="General">
            <div className="glodrik-form-grid">
              <FormGroup label="Name" isRequired fieldId="s-name">
                <TextInput
                  id="s-name"
                  value={form.name}
                  onChange={(_e, v) => set("name")(v)}
                  isRequired
                  maxLength={127}
                  autoFocus={!schedule}
                />
              </FormGroup>
              <FormGroup label="Runs" isRequired fieldId="s-kind">
                {schedule ? (
                  <div className="pf-v6-u-pt-sm">
                    {TARGET_LABELS[kind]}:{" "}
                    <KindLink kind={targetKind(schedule)} to={targetLink(schedule)}>
                      {schedule.target_name}
                    </KindLink>
                  </div>
                ) : (
                  <MenuSelect
                    id="s-kind"
                    value={kind}
                    onChange={(v) => {
                      setKind(v as ScheduleTarget);
                      setTargetId("");
                      setAnswers(null);
                    }}
                    options={[
                      { value: "template", label: "Launch a template" },
                      { value: "project", label: "Sync a project" },
                      { value: "inventory_source", label: "Sync an inventory source" },
                      { value: "remote_source", label: "Sync a remote source" },
                    ]}
                  />
                )}
              </FormGroup>
              {!schedule && kind === "template" && (
                <FormGroup
                  label="Template"
                  isRequired
                  fieldId="s-template"
                  className="glodrik-form-wide"
                  labelHelp={<FieldHelp label="Template">Templates you may launch.</FieldHelp>}
                >
                  <MenuSelect
                    id="s-template"
                    value={targetId}
                    onChange={(v) => {
                      setTargetId(v);
                      setAnswers(null);
                    }}
                    placeholder="Choose a template"
                    options={(templates.data ?? [])
                      .filter((x) => can(x, "run"))
                      .map((x) => ({ value: x.id, label: x.name }))}
                  />
                </FormGroup>
              )}
              {!schedule && kind === "project" && (
                <FormGroup
                  label="Project"
                  isRequired
                  fieldId="s-project"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Project">
                      Git projects you may use; local ones aren't synced.
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="s-project"
                    value={targetId}
                    onChange={setTargetId}
                    placeholder="Choose a project"
                    options={(projects.data ?? [])
                      .filter((x) => x.kind === "git" && can(x, "use"))
                      .map((x) => ({ value: x.id, label: x.name }))}
                  />
                </FormGroup>
              )}
              {!schedule && kind === "remote_source" && (
                <FormGroup
                  label="Remote source"
                  isRequired
                  fieldId="s-remote-source"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Remote source">Remote sources you may use.</FieldHelp>
                  }
                >
                  <MenuSelect
                    id="s-remote-source"
                    value={targetId}
                    onChange={setTargetId}
                    placeholder="Choose a remote source"
                    options={(remotes.data ?? [])
                      .filter((x) => can(x, "use"))
                      .map((x) => ({ value: x.id, label: x.name }))}
                  />
                </FormGroup>
              )}
              {!schedule && kind === "inventory_source" && (
                <>
                  <FormGroup label="Inventory" isRequired fieldId="s-inventory">
                    <MenuSelect
                      id="s-inventory"
                      value={inventoryId}
                      onChange={(v) => {
                        setInventoryId(v);
                        setTargetId("");
                      }}
                      placeholder="Choose an inventory"
                      options={(inventories.data ?? [])
                        .filter((x) => can(x, "use"))
                        .map((x) => ({ value: x.id, label: x.name }))}
                    />
                  </FormGroup>
                  <FormGroup label="Source" isRequired fieldId="s-source">
                    <MenuSelect
                      id="s-source"
                      value={targetId}
                      onChange={setTargetId}
                      isDisabled={!inventoryId}
                      placeholder={
                        inventoryId && sources.data && !sources.data.length
                          ? "No sources"
                          : "Choose a source"
                      }
                      options={(sources.data ?? []).map((x) => ({ value: x.id, label: x.name }))}
                    />
                  </FormGroup>
                </>
              )}
              <FormGroup label="Description" fieldId="s-description" className="glodrik-form-wide">
                <TextArea
                  id="s-description"
                  value={form.description}
                  onChange={(_e, v) => set("description")(v)}
                  maxLength={500}
                  rows={2}
                  resizeOrientation="vertical"
                />
              </FormGroup>
            </div>
          </Section>

          <Section title="When">
            <div className="glodrik-form-sync">
              <div className="glodrik-form-grid">
                <FormGroup label="Repeats" isRequired fieldId="s-frequency">
                  <MenuSelect
                    id="s-frequency"
                    value={f}
                    onChange={(v) => set("frequency")(v as Frequency)}
                    options={FREQUENCIES.map((x) => ({ value: x.value, label: x.label }))}
                  />
                </FormGroup>
                {unit && (
                  <FormGroup label="Every" isRequired fieldId="s-interval">
                    <InputGroup className="glodrik-input-unit">
                      <InputGroupItem isFill>
                        <TextInput
                          id="s-interval"
                          value={form.interval}
                          onChange={(_e, v) => set("interval")(v)}
                          inputMode="numeric"
                        />
                      </InputGroupItem>
                      <InputGroupText>{form.interval === "1" ? unit[0] : unit[1]}</InputGroupText>
                    </InputGroup>
                  </FormGroup>
                )}
                <FormGroup
                  label={f === "once" ? "At" : "Starting"}
                  isRequired
                  fieldId="s-start-date"
                  className="glodrik-form-wide"
                  labelHelp={
                    f !== "once" ? (
                      <FieldHelp label="Starting">
                        {daily
                          ? "Runs from this date; the time is the default for the times of the day."
                          : "Counted from this time, in real time across daylight saving."}
                      </FieldHelp>
                    ) : undefined
                  }
                >
                  <div className="glodrik-form-pair">
                    <DateField
                      id="s-start-date"
                      label="Start date"
                      value={form.start.slice(0, 10)}
                      onChange={(v) =>
                        v && set("start")(`${v}T${form.start.slice(11, 16) || "03:00"}`)
                      }
                    />
                    <TimeField
                      id="s-start-time"
                      label="Start time"
                      value={form.start.slice(11, 16)}
                      onChange={(v) => set("start")(`${form.start.slice(0, 10)}T${v}`)}
                    />
                  </div>
                </FormGroup>
                {daily && (
                  <FormGroup
                    label="At"
                    fieldId="s-times"
                    labelHelp={
                      <FieldHelp label="At">
                        Times of the day, such as {timeText("03:00")}, {timeText("15:30")}. Empty:
                        the start's.
                      </FieldHelp>
                    }
                  >
                    <TextInput
                      id="s-times"
                      value={form.times}
                      onChange={(_e, v) => set("times")(v)}
                      className="glodrik-mono"
                      validated={times === null ? "error" : "default"}
                    />
                  </FormGroup>
                )}
                {f !== "once" && (
                  <FormGroup
                    label="Until"
                    fieldId="s-end"
                    labelHelp={
                      <FieldHelp label="Until">The last day it runs. Empty: no end.</FieldHelp>
                    }
                  >
                    <DateField id="s-end" value={form.end} onChange={(v) => set("end")(v)} />
                  </FormGroup>
                )}
                {f === "weeks" && (
                  <FormGroup
                    label="On"
                    fieldId="s-weekdays"
                    className="glodrik-form-wide"
                    role="group"
                    labelHelp={<FieldHelp label="On">None: the start's weekday.</FieldHelp>}
                  >
                    <Flex gap={{ default: "gapMd" }}>
                      {WEEKDAYS.map(([d, label]) => (
                        <Checkbox
                          key={d}
                          id={`s-weekday-${d}`}
                          label={label}
                          isChecked={form.weekdays.includes(d)}
                          onChange={(_e, on) =>
                            set("weekdays")(
                              on ? [...form.weekdays, d] : form.weekdays.filter((x) => x !== d),
                            )
                          }
                        />
                      ))}
                    </Flex>
                  </FormGroup>
                )}
                {f === "months" && (
                  <FormGroup
                    label="On"
                    fieldId="s-monthdays"
                    className="glodrik-form-wide"
                    role="radiogroup"
                    labelHelp={
                      <FieldHelp label="On">
                        Days such as 1, 15, last. Day 31 is skipped in shorter months; "last" is
                        every month's last day.
                      </FieldHelp>
                    }
                  >
                    <Radio
                      id="s-month-days"
                      name="s-month"
                      label="Days of the month"
                      isChecked={form.monthMode === "days"}
                      onChange={() => set("monthMode")("days")}
                      body={
                        form.monthMode === "days" && (
                          <TextInput
                            id="s-monthdays"
                            aria-label="Days of the month"
                            value={form.monthdays}
                            className="glodrik-mono"
                            onChange={(_e, v) => set("monthdays")(v)}
                            validated={monthdays === null ? "error" : "default"}
                          />
                        )
                      }
                    />
                    <Radio
                      id="s-month-weekday"
                      name="s-month"
                      label="A weekday of the month"
                      isChecked={form.monthMode === "weekday"}
                      onChange={() => set("monthMode")("weekday")}
                      body={
                        form.monthMode === "weekday" && (
                          <div className="glodrik-form-pair">
                            <MenuSelect
                              id="s-nth"
                              value={form.nth}
                              onChange={(v) => set("nth")(v)}
                              options={NTHS.map(([n, label]) => ({
                                value: String(n),
                                label: `the ${label}`,
                              }))}
                            />
                            <MenuSelect
                              id="s-nth-weekday"
                              value={form.nthWeekday}
                              onChange={(v) => set("nthWeekday")(v as Weekday)}
                              options={WEEKDAYS.map(([d]) => ({
                                value: d,
                                label: WEEKDAY_NAMES[d],
                              }))}
                            />
                          </div>
                        )
                      }
                    />
                  </FormGroup>
                )}
                <FormGroup
                  label="Time zone"
                  isRequired
                  fieldId="s-timezone"
                  className="glodrik-form-wide"
                  labelHelp={
                    <FieldHelp label="Time zone">
                      Times are wall-clock times there, also across daylight saving.
                    </FieldHelp>
                  }
                >
                  <MenuSelect
                    id="s-timezone"
                    filter
                    value={form.timezone}
                    onChange={(v) => set("timezone")(v)}
                    options={zones.map((z) => ({ value: z, label: z }))}
                  />
                </FormGroup>
              </div>
              <section className="glodrik-form-sync-side" aria-label="Next runs">
                <span className="glodrik-strong">Next runs</span>
                {preview?.error ? (
                  <Alert variant="warning" isInline isPlain title={preview.error} />
                ) : (
                  preview?.text && (
                    <>
                      <span>{preview.text.charAt(0).toUpperCase() + preview.text.slice(1)}</span>
                      {preview.runs.length ? (
                        <ul className="glodrik-schedule-runs">
                          {preview.runs.map((run) => (
                            <li key={run}>
                              {inZone(run, form.timezone)}
                              {form.timezone !== TIME_ZONE && (
                                <span className="glodrik-muted">
                                  {" "}
                                  · {inZone(run, TIME_ZONE)} your time
                                </span>
                              )}
                            </li>
                          ))}
                        </ul>
                      ) : (
                        <span className="glodrik-muted">No more runs.</span>
                      )}
                    </>
                  )
                )}
                {!form.enabled && (
                  <span className="glodrik-muted">Paused: these runs happen once it's active.</span>
                )}
              </section>
            </div>
          </Section>

          {kind === "template" && targetId && (
            <Section title="Launch">
              <div className="glodrik-form-grid">
                <FormGroup
                  label="Limit"
                  fieldId="s-limit"
                  labelHelp={
                    <FieldHelp label="Limit">
                      Empty: the template's{t?.limit ? ` (${t.limit})` : ", none"}.
                    </FieldHelp>
                  }
                >
                  <TextInput
                    id="s-limit"
                    value={form.limit}
                    onChange={(_e, v) => set("limit")(v)}
                    className="glodrik-mono"
                  />
                </FormGroup>
                {surveyed && t?.survey && (
                  <FormGroup
                    label="Survey answers"
                    isRequired
                    fieldId="s-survey-answers"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Survey answers">
                        Checked again at every run: if the survey changes so they no longer fit,
                        runs stop with the reason.
                        {schedule?.secret_var_names.length
                          ? " Secret answers stay stored unless answered again."
                          : ""}
                      </FieldHelp>
                    }
                  >
                    {Object.keys(shownAnswers).length ? (
                      <VarsView vars={shownAnswers} />
                    ) : (
                      <span className="glodrik-muted">
                        {needsAnswers ? "Not answered yet." : "None."}
                      </span>
                    )}
                    <div className="glodrik-field-actions">
                      <Button variant="secondary" size="sm" onClick={() => setAsking(true)}>
                        {needsAnswers ? "Answer the survey" : "Change the answers"}
                      </Button>
                    </div>
                  </FormGroup>
                )}
                {varsAllowed ? (
                  <FormGroup
                    label="Extra variables"
                    fieldId="s-vars"
                    className="glodrik-form-wide"
                    labelHelp={
                      <FieldHelp label="Extra variables">
                        {surveyed
                          ? "Over the template's; the survey's answers win over them. You may set them as you may edit the template."
                          : "Over the template's extra variables."}
                      </FieldHelp>
                    }
                  >
                    <VarsField
                      id="s-vars"
                      label="Extra variables"
                      value={form.extra_vars}
                      onChange={(v) => set("extra_vars")(v)}
                    />
                  </FormGroup>
                ) : null}
              </div>
              {asking && t?.survey && (
                <SurveyWizard
                  survey={t.survey}
                  title={t.name}
                  collect="Use these answers"
                  initial={storedAnswers}
                  onClose={() => setAsking(false)}
                  onLaunch={async (a) => {
                    setAnswers(a);
                    setAsking(false);
                  }}
                />
              )}
            </Section>
          )}

          <Section title="Options">
            <div
              className="glodrik-form-checks glodrik-form-checks-row"
              role="group"
              aria-label="Options"
            >
              <HelpCheckbox
                id="s-enabled"
                label="Active"
                isChecked={form.enabled}
                onChange={(_e, on) => set("enabled")(on)}
                help="Runs at the times shown. Off: paused, no runs until it's resumed."
              />
              <HelpCheckbox
                id="s-skip"
                label="Skip overlapping runs"
                isChecked={form.skip}
                onChange={(_e, on) => set("skip")(on)}
                help={
                  <>
                    A run is skipped while the last one hasn't finished, so runs never pile up
                    behind a slow or stuck job; skipped runs show on the schedule. Off: every run
                    starts, even while the last one still runs.
                  </>
                }
              />
            </div>
          </Section>
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {schedule ? "Save changes" : "Create schedule"}
            </Button>
          </div>
        </Form>
      </PageSection>
    </>
  );
}

const WEEKDAY_NAMES: Record<Weekday, string> = {
  mon: "Monday",
  tue: "Tuesday",
  wed: "Wednesday",
  thu: "Thursday",
  fri: "Friday",
  sat: "Saturday",
  sun: "Sunday",
};

function inZone(iso: string, zone: string): string {
  return formatDateTime(iso, { zone, weekday: true });
}
