// A schedule's form (/schedules/new, /schedules/:id/edit; docs: design/schedules.md): what it runs, when (a rule
// the API's recurrence.py understands, in a time zone), and for a template its limit, extra variables and survey
// answers. The side shows the next runs as the API works them out, while the rule is typed.
import { useEffect, useMemo, useState } from "react";
import { Link, useNavigate, useParams, useSearchParams } from "react-router";
import {
  Alert, Button, Checkbox, Flex, Form, FormGroup, FormSelect, FormSelectOption, PageSection, Radio, TextInput, Title,
} from "@patternfly/react-core";
import {
  api, can, type Frequency, type InventorySource, type Named, type Project, type Rule, type Schedule, type ScheduleTarget,
  type Template, type Weekday,
} from "../api";
import { Helper, Section } from "../components/FormCard";
import { TARGET_LABELS, targetLink } from "../components/SchedulesList";
import { SurveyWizard } from "../components/SurveyWizard";
import { parseVars, VarsField, VarsView, varsText } from "../components/VarsField";
import { TIME_ZONE, ZONES } from "../components/format";
import { useLoad } from "../components/useLoad";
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
const WEEKDAYS: [Weekday, string][] = [["mon", "Mon"], ["tue", "Tue"], ["wed", "Wed"], ["thu", "Thu"], ["fri", "Fri"], ["sat", "Sat"], ["sun", "Sun"]];
const NTHS: [number, string][] = [[1, "first"], [2, "second"], [3, "third"], [4, "fourth"], [5, "fifth"], [-1, "last"]];

/** "1, 15, last" ⇄ [1, 15, -1]; null if it can't be read. */
export function parseMonthdays(text: string): number[] | null {
  const parts = text.split(/[,\s]+/).filter(Boolean);
  const out = parts.map((p) => (/^last$/i.test(p) ? -1 : /^\d{1,2}$/.test(p) && +p >= 1 && +p <= 31 ? +p : NaN));
  return out.length && out.every((n) => !Number.isNaN(n)) ? out : null;
}
const monthdaysText = (days: number[]) => days.map((d) => (d === -1 ? "last" : String(d))).join(", ");

/** "03:00, 15:30" ⇄ ["03:00", "15:30"]; null if it can't be read. */
export function parseTimes(text: string): string[] | null {
  const parts = text.split(/[,\s]+/).filter(Boolean);
  const out = parts.map((p) => { const m = p.match(/^(\d{1,2}):(\d{2})$/); return m && +m[1]! < 24 && +m[2]! < 60 ? `${m[1]!.padStart(2, "0")}:${m[2]}` : null; });
  return out.length && out.every(Boolean) ? (out as string[]) : null;
}

function tomorrowAt(hhmm: string): string {
  const d = new Date(Date.now() + 86400e3);
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}T${hhmm}`;
}

interface Preview { rule: Rule | null; text: string | null; runs: string[]; error: string | null }

export function ScheduleFormPage() {
  const { id } = useParams();
  const [params] = useSearchParams();
  const { current: org } = useOrg();
  const schedule = useLoad((s) => (id ? api.get<Schedule>(`/schedules/${id}`, s) : Promise.resolve(undefined)), [id]);
  if (id && !schedule.data) {
    return <PageSection>{schedule.error ? <Alert variant="danger" isInline title={schedule.error} /> : <span className="glodrik-muted">Loading…</span>}</PageSection>;
  }
  const s = schedule.data;
  const initial: { kind: ScheduleTarget; id: string; inventory: string } = s
    ? { kind: s.target_type, id: s.target_id, inventory: s.inventory_id ?? "" }
    : params.get("project") ? { kind: "project", id: params.get("project")!, inventory: "" }
      : params.get("inventory") ? { kind: "inventory_source", id: params.get("source") ?? "", inventory: params.get("inventory")! }
        : { kind: "template", id: params.get("template") ?? "", inventory: "" };
  // Opened from an object's Schedules tab (a new one with its target, an edit with ?from=tab): the way back is that tab.
  const origin: Origin | null = s
    ? (params.get("from") === "tab"
      ? (s.target_type === "inventory_source" ? { kind: "inventory", id: s.inventory_id ?? "" } : { kind: s.target_type, id: s.target_id })
      : null)
    : params.get("project") ? { kind: "project", id: params.get("project")! }
      : params.get("inventory") ? { kind: "inventory", id: params.get("inventory")! }
        : params.get("template") ? { kind: "template", id: params.get("template")! } : null;
  return <ScheduleForm key={id ?? "new"} schedule={s} initial={initial} origin={origin} organizationId={s?.organization_id ?? org?.id} />;
}

/** The object whose Schedules tab the form was opened from. */
type Origin = { kind: "template" | "project" | "inventory"; id: string };
const ORIGINS = {
  template: { path: "/templates", label: "Templates" },
  project: { path: "/projects", label: "Projects" },
  inventory: { path: "/inventories", label: "Inventories" },
} as const;

function ScheduleForm({ schedule, initial, origin, organizationId }: {
  schedule?: Schedule; initial: { kind: ScheduleTarget; id: string; inventory: string }; origin: Origin | null;
  organizationId?: string;
}) {
  const navigate = useNavigate();
  const [kind, setKind] = useState<ScheduleTarget>(initial.kind);
  const [targetId, setTargetId] = useState(initial.id);
  const [inventoryId, setInventoryId] = useState(initial.inventory);
  const org = organizationId ? `organization=${organizationId}` : "";
  const templates = useLoad((sig) => (kind === "template" && !schedule ? api.get<Template[]>(`/templates?${org}`, sig) : Promise.resolve([])), [kind, org]);
  const projects = useLoad((sig) => (kind === "project" && !schedule ? api.get<Project[]>(`/projects?${org}`, sig) : Promise.resolve([])), [kind, org]);
  const inventories = useLoad((sig) => (kind === "inventory_source" && !schedule ? api.get<Named[]>(`/inventories?${org}`, sig) : Promise.resolve([])), [kind, org]);
  const sources = useLoad((sig) => (kind === "inventory_source" && inventoryId ? api.get<InventorySource[]>(`/inventories/${inventoryId}/sources`, sig)
    : Promise.resolve([])), [kind, inventoryId]);
  const template = useLoad((sig) => (kind === "template" && targetId ? api.get<Template>(`/templates/${targetId}`, sig)
    : Promise.resolve(undefined)), [kind, targetId]);
  const t = template.data;

  const r = schedule?.rule;
  const [form, setForm] = useState({
    name: schedule?.name ?? "", description: schedule?.description ?? "",
    frequency: (r?.frequency ?? "days") as Frequency, interval: String(r?.interval ?? 1),
    start: r?.start ?? tomorrowAt("03:00"), times: (r?.times ?? []).join(", "), weekdays: r?.weekdays ?? [] as Weekday[],
    monthMode: r && !r.monthdays.length && r.weekdays_of_month.length ? "weekday" : "days",
    monthdays: monthdaysText(r?.monthdays ?? []),
    nth: String(r?.weekdays_of_month[0]?.nth ?? 1), nthWeekday: (r?.weekdays_of_month[0]?.weekday ?? "mon") as Weekday,
    end: r?.end ?? "", timezone: schedule?.timezone ?? TIME_ZONE,
    skip: (schedule?.overlap ?? "skip") === "skip", enabled: schedule?.enabled ?? true,
    limit: schedule?.limit ?? "", extra_vars: varsText(schedule?.extra_vars),
  });
  const set = <K extends keyof typeof form>(k: K) => (v: (typeof form)[K]) => setForm((f) => ({ ...f, [k]: v }));
  const [answers, setAnswers] = useState<Record<string, unknown> | null>(null); // null: unchanged
  const [asking, setAsking] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [busy, setBusy] = useState(false);

  const f = form.frequency;
  const daily = f === "days" || f === "weeks" || f === "months";
  const times = form.times.trim() ? parseTimes(form.times) : [];
  const monthdays = form.monthdays.trim() ? parseMonthdays(form.monthdays) : [];
  const rule = useMemo(() => ({
    frequency: f, interval: Number(form.interval) || 0, start: form.start,
    ...(daily && times?.length ? { times } : {}),
    ...(f === "weeks" && form.weekdays.length ? { weekdays: form.weekdays } : {}),
    ...(f === "months" && form.monthMode === "days" && monthdays?.length ? { monthdays } : {}),
    ...(f === "months" && form.monthMode === "weekday" ? { weekdays_of_month: [{ nth: Number(form.nth), weekday: form.nthWeekday }] } : {}),
    ...(f !== "once" && form.end ? { end: form.end } : {}),
  }), [f, form.interval, form.start, daily, JSON.stringify(times), form.weekdays, form.monthMode, JSON.stringify(monthdays), form.nth, form.nthWeekday, form.end]); // eslint-disable-line react-hooks/exhaustive-deps

  // The next runs, as the API works them out.
  const [preview, setPreview] = useState<Preview | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => {
      api.post<Preview>("/schedules/preview", { timezone: form.timezone, rule, count: 5 })
        .then(setPreview, (e: unknown) => setPreview({ rule: null, text: null, runs: [], error: String(e) }));
    }, 300);
    return () => clearTimeout(timer);
  }, [rule, form.timezone]);

  const extraVars = parseVars(form.extra_vars);
  const surveyed = !!t?.survey;
  const varsAllowed = !surveyed || (t && can(t, "edit"));
  const storedAnswers = answers ?? schedule?.survey ?? {};
  // Secret answers never show: the stored ones by name, new ones masked.
  const secretVars = new Set((t?.survey?.pages ?? []).flatMap((pg) => pg.questions).filter((q) => q.type === "password").map((q) => q.variable));
  const shownAnswers = {
    ...Object.fromEntries(Object.entries(storedAnswers).map(([k, v]) => [k, secretVars.has(k) ? SECRET : v])),
    ...Object.fromEntries((schedule?.secret_var_names ?? []).filter((n) => answers === null || !(n in answers)).map((n) => [n, SECRET])),
  };
  const needsAnswers = surveyed && !schedule && answers === null;
  const valid = !!form.name.trim() && !!targetId && !!preview?.rule && times !== null && monthdays !== null
    && extraVars !== null && !needsAnswers;
  // Back to where it was opened: an object's Schedules tab, through the object in the breadcrumb, or the Schedules page.
  const originName = useLoad((sig) => (origin ? api.get<{ name: string }>(`${ORIGINS[origin.kind].path}/${origin.id}`, sig)
    .then((o) => o.name) : Promise.resolve(undefined)), [origin?.kind, origin?.id]);
  const back = origin ? `${ORIGINS[origin.kind].path}/${origin.id}?tab=schedules` : "/schedules";
  const last = { label: schedule ? `Edit ${schedule.name}` : "New schedule" };
  useBreadcrumb(origin ? [{ label: originName.data ?? "…", to: back }, last] : [last],
    origin ? { label: ORIGINS[origin.kind].label, to: ORIGINS[origin.kind].path } : undefined);

  async function save(e: React.FormEvent) {
    e.preventDefault();
    if (!valid || busy) return;
    const body: Record<string, unknown> = {
      name: form.name.trim(), description: form.description.trim(), enabled: form.enabled, timezone: form.timezone, rule,
      overlap: form.skip ? "skip" : "run",
      ...(kind === "template" ? { limit: form.limit.trim() || null, extra_vars: varsAllowed ? extraVars : schedule?.extra_vars ?? {} } : {}),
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
  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <Title headingLevel="h1">{schedule ? `Edit schedule ${schedule.name}` : "New schedule"}</Title>
        <p className="glodrik-muted">Launches a template or syncs a project or inventory source at set times, with the rights of whoever saves it.</p>
      </PageSection>
      <PageSection isFilled className="glodrik-form-page-body">
        <Form id="schedule-form" onSubmit={save} className="glodrik-form-layout">
          <div className="glodrik-form-main">
            {error && <Alert variant="danger" isInline title={error} />}
            <Section title="General" aside={<>Required fields are marked <span className="glodrik-required">*</span></>}>
              <div className="glodrik-form-grid">
                <FormGroup label="Name" isRequired fieldId="s-name">
                  <TextInput id="s-name" value={form.name} onChange={(_e, v) => set("name")(v)} isRequired maxLength={127} autoFocus={!schedule}
                    placeholder="Nightly patching" />
                </FormGroup>
                <FormGroup label="Runs" isRequired fieldId="s-kind">
                  {schedule ? (
                    <div className="pf-v6-u-pt-sm">{TARGET_LABELS[kind]} <Link to={targetLink(schedule)}>{schedule.target_name}</Link></div>
                  ) : (
                    <FormSelect id="s-kind" value={kind} onChange={(_e, v) => { setKind(v as ScheduleTarget); setTargetId(""); setAnswers(null); }}>
                      <FormSelectOption value="template" label="Launch a template" />
                      <FormSelectOption value="project" label="Sync a project" />
                      <FormSelectOption value="inventory_source" label="Sync an inventory source" />
                    </FormSelect>
                  )}
                </FormGroup>
                {!schedule && kind === "template" && (
                  <FormGroup label="Template" isRequired fieldId="s-template" className="glodrik-form-wide">
                    <FormSelect id="s-template" value={targetId} onChange={(_e, v) => { setTargetId(v); setAnswers(null); }}>
                      <FormSelectOption value="" label="Choose a template" isPlaceholder />
                      {(templates.data ?? []).filter((x) => can(x, "run")).map((x) => <FormSelectOption key={x.id} value={x.id} label={x.name} />)}
                    </FormSelect>
                    <Helper>Templates you may launch.</Helper>
                  </FormGroup>
                )}
                {!schedule && kind === "project" && (
                  <FormGroup label="Project" isRequired fieldId="s-project" className="glodrik-form-wide">
                    <FormSelect id="s-project" value={targetId} onChange={(_e, v) => setTargetId(v)}>
                      <FormSelectOption value="" label="Choose a project" isPlaceholder />
                      {(projects.data ?? []).filter((x) => x.kind === "git" && can(x, "use"))
                        .map((x) => <FormSelectOption key={x.id} value={x.id} label={x.name} />)}
                    </FormSelect>
                    <Helper>Git projects you may use; local ones aren't synced.</Helper>
                  </FormGroup>
                )}
                {!schedule && kind === "inventory_source" && (
                  <>
                    <FormGroup label="Inventory" isRequired fieldId="s-inventory">
                      <FormSelect id="s-inventory" value={inventoryId} onChange={(_e, v) => { setInventoryId(v); setTargetId(""); }}>
                        <FormSelectOption value="" label="Choose an inventory" isPlaceholder />
                        {(inventories.data ?? []).filter((x) => can(x, "use")).map((x) => <FormSelectOption key={x.id} value={x.id} label={x.name} />)}
                      </FormSelect>
                    </FormGroup>
                    <FormGroup label="Source" isRequired fieldId="s-source">
                      <FormSelect id="s-source" value={targetId} onChange={(_e, v) => setTargetId(v)} isDisabled={!inventoryId}>
                        <FormSelectOption value="" label={inventoryId && sources.data && !sources.data.length ? "No sources" : "Choose a source"} isPlaceholder />
                        {(sources.data ?? []).map((x) => <FormSelectOption key={x.id} value={x.id} label={x.name} />)}
                      </FormSelect>
                    </FormGroup>
                  </>
                )}
                <FormGroup label="Description" fieldId="s-description" className="glodrik-form-wide">
                  <TextInput id="s-description" value={form.description} onChange={(_e, v) => set("description")(v)} maxLength={500} />
                </FormGroup>
              </div>
            </Section>

            <Section title="When">
              <div className="glodrik-form-grid">
                <FormGroup label="Repeats" isRequired fieldId="s-frequency">
                  <FormSelect id="s-frequency" value={f} onChange={(_e, v) => set("frequency")(v as Frequency)}>
                    {FREQUENCIES.map((x) => <FormSelectOption key={x.value} value={x.value} label={x.label} />)}
                  </FormSelect>
                </FormGroup>
                {unit && (
                  <FormGroup label="Every" isRequired fieldId="s-interval">
                    <Flex gap={{ default: "gapSm" }} alignItems={{ default: "alignItemsCenter" }} flexWrap={{ default: "nowrap" }}>
                      <TextInput id="s-interval" value={form.interval} onChange={(_e, v) => set("interval")(v)} inputMode="numeric"
                        className="glodrik-date" aria-label="Interval" />
                      <span>{form.interval === "1" ? unit[0] : unit[1]}</span>
                    </Flex>
                    {f === "minutes" && <Helper>At least 5 minutes.</Helper>}
                  </FormGroup>
                )}
                <FormGroup label={f === "once" ? "At" : "Starting"} isRequired fieldId="s-start-date" className="glodrik-form-wide">
                  <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                    <TextInput id="s-start-date" type="date" className="glodrik-date" aria-label="Start date" value={form.start.slice(0, 10)}
                      onChange={(_e, v) => set("start")(`${v}T${form.start.slice(11, 16) || "03:00"}`)} />
                    <TextInput id="s-start-time" type="time" className="glodrik-date" aria-label="Start time" value={form.start.slice(11, 16)}
                      onChange={(_e, v) => set("start")(`${form.start.slice(0, 10)}T${v}`)} />
                  </Flex>
                  {daily && <Helper>Runs from this date; the time is the default for the times below.</Helper>}
                  {(f === "minutes" || f === "hours") && <Helper>Counted from this time, in real time across daylight saving.</Helper>}
                </FormGroup>
                {daily && (
                  <FormGroup label="At" fieldId="s-times">
                    <TextInput id="s-times" value={form.times} onChange={(_e, v) => set("times")(v)} className="glodrik-mono"
                      placeholder={form.start.slice(11, 16)} validated={times === null ? "error" : "default"} />
                    <Helper>Times of the day, such as 03:00, 15:30; empty: the start's.</Helper>
                  </FormGroup>
                )}
                {f === "weeks" && (
                  <FormGroup label="On" fieldId="s-weekdays" className="glodrik-form-wide" role="group">
                    <Flex gap={{ default: "gapMd" }}>
                      {WEEKDAYS.map(([d, label]) => (
                        <Checkbox key={d} id={`s-weekday-${d}`} label={label} isChecked={form.weekdays.includes(d)}
                          onChange={(_e, on) => set("weekdays")(on ? [...form.weekdays, d] : form.weekdays.filter((x) => x !== d))} />
                      ))}
                    </Flex>
                    <Helper>None: the start's weekday.</Helper>
                  </FormGroup>
                )}
                {f === "months" && (
                  <FormGroup label="On" fieldId="s-monthdays" className="glodrik-form-wide" role="radiogroup">
                    <Radio id="s-month-days" name="s-month" label="Days of the month" isChecked={form.monthMode === "days"}
                      onChange={() => set("monthMode")("days")}
                      body={form.monthMode === "days" && (
                        <>
                          <TextInput id="s-monthdays" aria-label="Days of the month" value={form.monthdays} className="glodrik-mono"
                            onChange={(_e, v) => set("monthdays")(v)} placeholder={form.start.slice(8, 10).replace(/^0/, "")}
                            validated={monthdays === null ? "error" : "default"} />
                          <Helper>Such as 1, 15, last. Day 31 is skipped in shorter months; "last" is every month's last day.</Helper>
                        </>
                      )} />
                    <Radio id="s-month-weekday" name="s-month" label="A weekday of the month" isChecked={form.monthMode === "weekday"}
                      onChange={() => set("monthMode")("weekday")}
                      body={form.monthMode === "weekday" && (
                        <Flex gap={{ default: "gapSm" }} flexWrap={{ default: "nowrap" }}>
                          <FormSelect id="s-nth" aria-label="Which" value={form.nth} onChange={(_e, v) => set("nth")(v)}>
                            {NTHS.map(([n, label]) => <FormSelectOption key={n} value={String(n)} label={`the ${label}`} />)}
                          </FormSelect>
                          <FormSelect id="s-nth-weekday" aria-label="Weekday" value={form.nthWeekday} onChange={(_e, v) => set("nthWeekday")(v as Weekday)}>
                            {WEEKDAYS.map(([d]) => <FormSelectOption key={d} value={d} label={WEEKDAY_NAMES[d]} />)}
                          </FormSelect>
                        </Flex>
                      )} />
                  </FormGroup>
                )}
                {f !== "once" && (
                  <FormGroup label="Until" fieldId="s-end">
                    <TextInput id="s-end" type="date" className="glodrik-date" value={form.end} onChange={(_e, v) => set("end")(v)} />
                    <Helper>The last day it runs; empty: no end.</Helper>
                  </FormGroup>
                )}
                <FormGroup label="Time zone" isRequired fieldId="s-timezone">
                  <FormSelect id="s-timezone" value={form.timezone} onChange={(_e, v) => set("timezone")(v)}>
                    {(ZONES.includes(form.timezone) ? ZONES : [form.timezone, ...ZONES]).map((z) => <FormSelectOption key={z} value={z} label={z} />)}
                  </FormSelect>
                  <Helper>Times are wall-clock times there, also across daylight saving.</Helper>
                </FormGroup>
              </div>
            </Section>

            {kind === "template" && targetId && (
              <Section title="Launch">
                <div className="glodrik-form-grid">
                  <FormGroup label="Limit" fieldId="s-limit">
                    <TextInput id="s-limit" value={form.limit} onChange={(_e, v) => set("limit")(v)} className="glodrik-mono"
                      placeholder={t?.limit ?? "the template's: none"} />
                    <Helper>Empty: the template's.</Helper>
                  </FormGroup>
                  {surveyed && t?.survey && (
                    <FormGroup label="Survey answers" isRequired fieldId="s-survey-answers" className="glodrik-form-wide">
                      {Object.keys(shownAnswers).length ? <VarsView vars={shownAnswers} />
                        : <span className="glodrik-muted">{needsAnswers ? "Not answered yet." : "None."}</span>}
                      <div className="glodrik-field-actions">
                        <Button variant="secondary" size="sm" onClick={() => setAsking(true)}>
                          {needsAnswers ? "Answer the survey" : "Change the answers"}
                        </Button>
                      </div>
                      <Helper>
                        Checked again at every run: if the survey changes so they no longer fit, runs stop with the reason.
                        {schedule?.secret_var_names.length ? " Secret answers stay stored unless answered again." : ""}
                      </Helper>
                    </FormGroup>
                  )}
                  {varsAllowed ? (
                    <FormGroup label="Extra variables" fieldId="s-vars" className="glodrik-form-wide">
                      <VarsField id="s-vars" label="Extra variables" value={form.extra_vars} onChange={(v) => set("extra_vars")(v)}
                        help={surveyed ? "Over the template's; the survey's answers win over them. You may set them as you may edit the template."
                          : "Over the template's extra variables."} />
                    </FormGroup>
                  ) : null}
                </div>
                {asking && t?.survey && (
                  <SurveyWizard survey={t.survey} title={t.name} collect="Use these answers" initial={storedAnswers}
                    onClose={() => setAsking(false)}
                    onLaunch={async (a) => { setAnswers(a); setAsking(false); }} />
                )}
              </Section>
            )}

            <Section title="Options">
              <div className="glodrik-form-checks">
                <Checkbox id="s-skip" label="Skip a run while the last one hasn't finished" isChecked={form.skip}
                  description={form.skip ? "Runs never pile up behind a slow or stuck job; skipped runs show on the schedule."
                    : "Every run starts, even while the last one still runs."}
                  onChange={(_e, on) => set("skip")(on)} />
                <Checkbox id="s-enabled" label="Active" isChecked={form.enabled}
                  description={form.enabled ? "Runs at the times shown." : "Paused: no runs until it's resumed."}
                  onChange={(_e, on) => set("enabled")(on)} />
              </div>
            </Section>
          </div>
          <aside className="glodrik-form-side">
            <section className="glodrik-panel glodrik-form-card" aria-label="Next runs">
              <Title headingLevel="h2" size="xl">Next runs</Title>
              {preview?.error ? <Alert variant="warning" isInline isPlain title={preview.error} />
                : preview?.text && (
                  <>
                    <p className="glodrik-strong">{preview.text.charAt(0).toUpperCase() + preview.text.slice(1)}</p>
                    {preview.runs.length ? (
                      <ul className="glodrik-schedule-runs">
                        {preview.runs.map((run) => (
                          <li key={run}>
                            {inZone(run, form.timezone)}
                            {form.timezone !== TIME_ZONE && <span className="glodrik-muted glodrik-small"> · {inZone(run, TIME_ZONE)} your time</span>}
                          </li>
                        ))}
                      </ul>
                    ) : <p className="glodrik-muted">No more runs.</p>}
                  </>
                )}
              {!form.enabled && <p className="glodrik-form-note">Paused: these runs happen once it's active.</p>}
            </section>
            <section className="glodrik-panel glodrik-form-card" aria-label="Rights">
              <Title headingLevel="h2" size="xl">Whose rights</Title>
              <p className="glodrik-form-note">
                It runs with the rights of whoever saved it last{schedule?.owner ? ` (now ${schedule.owner})` : ""}, checked at
                every run: launching needs run on the template, syncing use on the project or inventory. Saving makes it yours.
              </p>
            </section>
          </aside>
        </Form>
      </PageSection>
      <div className="glodrik-form-footer">
        <Button variant="secondary" onClick={() => navigate(back)} isDisabled={busy}>Cancel</Button>
        <Button type="submit" form="schedule-form" isLoading={busy} isDisabled={busy || !valid}>
          {schedule ? "Save changes" : "Create schedule"}
        </Button>
      </div>
    </>
  );
}

const WEEKDAY_NAMES: Record<Weekday, string> = {
  mon: "Monday", tue: "Tuesday", wed: "Wednesday", thu: "Thursday", fri: "Friday", sat: "Saturday", sun: "Sunday",
};

function inZone(iso: string, zone: string): string {
  return new Date(iso).toLocaleString(undefined, { timeZone: zone, weekday: "short", day: "numeric", month: "short",
    hour: "2-digit", minute: "2-digit" });
}
