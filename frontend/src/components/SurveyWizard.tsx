// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A template's dynamic survey as a wizard: one step per page whose condition holds,
 * questions and choices appearing as earlier answers allow (src/survey.ts walks it as the API does), then a review
 * of the variables the job gets. For launching, and as a preview (the template form's, with its unsaved values, and
 * the survey's), which launches nothing.
 * A launch's prompts (LaunchPrompts.tsx) come first, as a step of their own.
 * useLaunch is the one way to launch a template: at once without a survey or prompts, through the wizard with them. */

import {
  Alert,
  Button,
  Checkbox,
  Content,
  Form,
  FormGroup,
  FormHelperText,
  HelperText,
  HelperTextItem,
  Modal,
  ModalBody,
  ModalHeader,
  Switch,
  TextArea,
  TextInput,
  useWizardContext,
  Wizard,
  WizardFooterWrapper,
  WizardStep,
} from "@patternfly/react-core";
import ArrowRightIcon from "@patternfly/react-icons/dist/esm/icons/arrow-right-icon";
import CheckIcon from "@patternfly/react-icons/dist/esm/icons/check-icon";
import PlayIcon from "@patternfly/react-icons/dist/esm/icons/play-icon";
import { useEffect, useId, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import {
  type AskedCredential,
  api,
  type Job,
  type LaunchChoices,
  type Named,
  type Template,
} from "../api";
import { capital, launchSurvey, type ShownQuestion, type Survey, summary, walk } from "../survey";
import {
  CredentialSecretFields,
  type SecretValues,
  secretsBody,
  secretsProblem,
} from "./CredentialSecrets";
import { Row } from "./DetailCard";
import { MenuSelect } from "./FormCard";
import {
  PromptFields,
  PromptReview,
  type PromptValues,
  promptBody,
  promptProblem,
  promptValues,
} from "./LaunchPrompts";
import { useLoad } from "./useLoad";
import { VarsView } from "./VarsField";

type Answers = Record<string, unknown>;
const key = (page: number, index: number) => `${page}.${index}`;
const REVIEW = "review";
const SETTINGS = "settings";
const SECRETS = "secrets";
const NO_SURVEY: Survey = { pages: [] };

/** A step before the survey's pages: a launch's prompted settings. */
export interface SettingsStep {
  content: React.ReactNode;
  /** What's wrong, if anything (its field shows it): Next stays on the step. */
  problem: string | null;
  /** What the review shows of them. */
  review: React.ReactNode;
}

export function SurveyWizard({
  survey,
  title,
  onClose,
  onLaunch,
  collect,
  initial,
  settings,
  secrets,
}: {
  survey: Survey | null;
  title: string;
  onClose: () => void;
  settings?: SettingsStep;
  /** Before the review: machine credentials' secrets asked at launch; hidden while none are asked. It's the first
   * step only when they made the wizard open, so it's never hidden then (but while they load). loading: it isn't
   * known yet which are asked with the current settings; Next waits for it, so it can't go past them. */
  secrets?: SettingsStep & { hidden: boolean; loading: boolean };
  /** Launches with the answers (by variable); without it, the wizard is a preview. */
  onLaunch?: (answers: Answers) => Promise<void>;
  /** Collects the answers for later (a schedule's): its final button instead of Launch. */
  collect?: string;
  /** Answers to start from, by variable (a schedule's stored ones). */
  initial?: Answers;
}) {
  const titleId = useId();
  const [answers, setAnswers] = useState<Answers>({});
  const [touched, setTouched] = useState<Set<string>>(new Set());
  const [tried, setTried] = useState<Set<number | string>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const pages = survey ?? NO_SURVEY;
  const w = useMemo(
    () =>
      walk(
        pages,
        (q, p, i) => (key(p, i) in answers ? answers[key(p, i)] : initial?.[q.variable]),
        true,
      ),
    [pages, answers, initial],
  );
  const shown = new Map(w.pages.map((p) => [p.index, p]));
  // A preview of a template that asks nothing: past the hidden secrets, which PatternFly would open.
  const onlyReview = !onLaunch && !settings && !pages.pages.length && secrets?.hidden;
  const secretsIssue = secrets && !secrets.hidden ? secrets.problem : null;
  const set = (page: number, index: number, v: unknown) => {
    setAnswers((a) => ({ ...a, [key(page, index)]: v }));
    setTouched((t) => new Set(t).add(key(page, index)));
  };

  async function launch() {
    if (!onLaunch) {
      onClose();
      return;
    }
    setBusy(true);
    setError(null);
    try {
      await onLaunch({ ...w.values, ...w.secrets });
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
      setBusy(false);
    }
  }

  return (
    <Modal isOpen onClose={busy ? undefined : onClose} variant="large" aria-labelledby={titleId}>
      <ModalHeader
        labelId={titleId}
        title={`${collect ? "Answers for" : onLaunch ? "Launch" : "Preview of"} ${title}`}
      />
      <ModalBody className="glodrik-dialog-body">
        <Wizard
          height="min(35rem, 65dvh)"
          isPlain
          isVisitRequired
          startIndex={onlyReview ? 2 : 1}
          onClose={onClose}
          className="glodrik-panel"
          navAriaLabel="Survey steps"
          footer={
            <SurveyFooter
              problems={(page) =>
                page === SETTINGS
                  ? Boolean(settings?.problem)
                  : page === SECRETS
                    ? Boolean(secretsIssue)
                    : (shown.get(page as number)?.questions ?? []).some((q) => q.problem)
              }
              onTried={(page) => setTried((t) => new Set(t).add(page))}
              onLaunch={() => void launch()}
              busy={busy}
              loading={Boolean(secrets?.loading)}
              canLaunch={
                (w.problems.length === 0 && !settings?.problem && !secretsIssue) || !onLaunch
              }
              preview={!onLaunch}
              launchText={collect ?? (onLaunch ? "Launch" : "Done")}
              launchIcon={onLaunch && !collect ? <PlayIcon /> : <CheckIcon />}
            />
          }
        >
          {[
            ...(settings
              ? [
                  <WizardStep
                    key={SETTINGS}
                    id={SETTINGS}
                    name="Settings"
                    status={tried.has(SETTINGS) && settings.problem ? "error" : "default"}
                  >
                    {settings.content}
                  </WizardStep>,
                ]
              : []),
            ...pages.pages.map((page, pi) => {
              const p = shown.get(pi);
              return (
                <WizardStep
                  key={pi}
                  id={pi}
                  name={page.title}
                  isHidden={!p}
                  status={
                    tried.has(pi) && p?.questions.some((q) => q.problem) ? "error" : "default"
                  }
                >
                  {page.description && (
                    <Content component="p" className="glodrik-muted">
                      {page.description}
                    </Content>
                  )}
                  <Form className="glodrik-form-full" onSubmit={(e) => e.preventDefault()}>
                    {(p?.questions ?? []).map((q) => (
                      <Question
                        key={q.index}
                        q={q}
                        id={`survey-${pi}-${q.index}`}
                        showProblem={tried.has(pi) || touched.has(key(pi, q.index))}
                        onChange={(v) => set(pi, q.index, v)}
                      />
                    ))}
                  </Form>
                </WizardStep>
              );
            }),
            ...(secrets
              ? [
                  <WizardStep
                    key={SECRETS}
                    id={SECRETS}
                    name="Secrets"
                    isHidden={secrets.hidden}
                    status={tried.has(SECRETS) && secretsIssue ? "error" : "default"}
                  >
                    {secrets.content}
                  </WizardStep>,
                ]
              : []),
            <WizardStep key={REVIEW} id={REVIEW} name="Review">
              {error && (
                <Alert
                  variant="danger"
                  isInline
                  title={`Launch failed: ${error}`}
                  className="pf-v6-u-mb-md"
                />
              )}
              {!onLaunch && !collect && !settings && !survey && (!secrets || secrets.hidden) && (
                <Content component="p">
                  A launch starts at once: the template has no prompts and no survey.
                </Content>
              )}
              {settings?.review}
              {secrets && !secrets.hidden && secrets.review}
              {!survey ? null : w.problems.length > 0 ? (
                <Alert variant="warning" isInline title="Some answers are missing or wrong">
                  {w.problems.map(([v, m]) => (
                    <div key={v}>
                      <span className="glodrik-mono">{v}</span>: {m}
                    </div>
                  ))}
                </Alert>
              ) : (
                <>
                  <Content component="p">
                    {collect
                      ? "Each run gets these variables, over the template's extra variables; they're checked again at every run."
                      : onLaunch
                        ? "The job gets these variables, over the template's extra variables."
                        : "A launch would set these variables."}
                    {Object.keys(w.secrets).length > 0 &&
                      " Secret answers are masked in the job's output and not shown anywhere."}
                  </Content>
                  {Object.keys(summary(w)).length ? (
                    <VarsView vars={summary(w)} />
                  ) : (
                    <span className="glodrik-muted">
                      No variables: every answer was left empty.
                    </span>
                  )}
                </>
              )}
            </WizardStep>,
          ]}
        </Wizard>
      </ModalBody>
    </Modal>
  );
}

function SurveyFooter({
  problems,
  onTried,
  onLaunch,
  busy,
  loading,
  canLaunch,
  preview,
  launchText,
  launchIcon,
}: {
  problems: (page: number | string) => boolean;
  onTried: (page: number | string) => void;
  onLaunch: () => void;
  busy: boolean;
  loading: boolean;
  canLaunch: boolean;
  preview: boolean;
  launchText: string;
  launchIcon: React.ReactNode;
}) {
  const { activeStep, goToNextStep, goToPrevStep, close, steps } = useWizardContext();
  const review = activeStep.id === REVIEW;
  const first = steps.find((s) => !s.isHidden)?.id === activeStep.id;
  const [waiting, setWaiting] = useState(false);
  const next = () => {
    const page = activeStep.id;
    if (problems(page)) onTried(page);
    else if (loading) setWaiting(true);
    else void goToNextStep();
  };
  // biome-ignore lint/correctness/useExhaustiveDependencies: goes on once, when the loading ends
  useEffect(() => {
    if (!waiting || loading) return;
    setWaiting(false);
    next();
  }, [waiting, loading]);
  return (
    <WizardFooterWrapper>
      <div className="glodrik-form-actions">
        <Button
          variant="secondary"
          onClick={() => void goToPrevStep()}
          isDisabled={first || busy || waiting}
        >
          Back
        </Button>
        {(!preview || !review) && (
          <Button variant="secondary" onClick={close} isDisabled={busy}>
            Cancel
          </Button>
        )}
        {review ? (
          <Button
            icon={launchIcon}
            onClick={onLaunch}
            isLoading={busy}
            isDisabled={busy || !canLaunch}
          >
            {launchText}
          </Button>
        ) : (
          <Button
            icon={<ArrowRightIcon />}
            iconPosition="end"
            onClick={next}
            isLoading={waiting}
            isDisabled={waiting}
          >
            Next
          </Button>
        )}
      </div>
    </WizardFooterWrapper>
  );
}

function Question({
  q,
  id,
  showProblem,
  onChange,
}: {
  q: ShownQuestion;
  id: string;
  showProblem: boolean;
  onChange: (v: unknown) => void;
}) {
  const { question: d, choices, value } = q;
  const problem = showProblem ? q.problem : null;
  const validated = problem ? "error" : "default";
  const text = value === null || value === undefined ? "" : String(value);
  let field: React.ReactNode;
  switch (d.type) {
    case "textarea":
      field = (
        <TextArea
          id={id}
          value={text}
          onChange={(_e, v) => onChange(v)}
          validated={validated}
          resizeOrientation="vertical"
        />
      );
      break;
    case "password":
      field = (
        <TextInput
          id={id}
          type="password"
          value={text}
          onChange={(_e, v) => onChange(v)}
          validated={validated}
          autoComplete="new-password"
          placeholder={d.defaultSet ? "Empty for the default" : undefined}
        />
      );
      break;
    case "integer":
    case "float":
      field = (
        <TextInput
          id={id}
          value={text}
          inputMode={d.type === "integer" ? "numeric" : "decimal"}
          validated={validated}
          onChange={(_e, v) => onChange(v)}
        />
      );
      break;
    case "boolean":
      field = (
        <Switch
          id={id}
          label="Yes"
          isChecked={value === true}
          onChange={(_e, on) => onChange(on)}
        />
      );
      break;
    case "choice": {
      const index = (choices ?? []).findIndex((c) => c.value === value);
      field = (
        <MenuSelect
          id={id}
          value={index < 0 ? "" : String(index)}
          placeholder="Choose one"
          filter={(choices ?? []).length > 10}
          onChange={(v) => onChange(v === "" ? null : choices![Number(v)]!.value)}
          options={(choices ?? []).map((c, i) => ({ value: String(i), label: c.label }))}
        />
      );
      break;
    }
    case "multichoice": {
      const chosen = Array.isArray(value) ? value : [];
      field = (
        <div className="glodrik-form-checks">
          {(choices ?? []).map((c, i) => (
            <Checkbox
              key={i}
              id={`${id}-${i}`}
              label={c.label}
              isChecked={chosen.includes(c.value)}
              onChange={(_e, on) =>
                onChange(on ? [...chosen, c.value] : chosen.filter((x) => x !== c.value))
              }
            />
          ))}
        </div>
      );
      break;
    }
    default:
      field = (
        <TextInput id={id} value={text} onChange={(_e, v) => onChange(v)} validated={validated} />
      );
  }
  return (
    <FormGroup
      label={d.label}
      fieldId={id}
      isRequired={d.required}
      role={d.type === "multichoice" ? "group" : undefined}
    >
      {field}
      {(problem || d.help) && (
        <FormHelperText>
          <HelperText>
            <HelperTextItem variant={problem ? "error" : "default"}>
              {problem ? capital(problem) : d.help}
            </HelperTextItem>
          </HelperText>
        </FormHelperText>
      )}
    </FormGroup>
  );
}

/** Launching a template: at once without a survey or prompts, through the wizard with them; then to the job. */
export function useLaunch(onError: (t: Template, message: string) => void) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState<Template | null>(null);
  async function post(t: Template, body: object) {
    const job = await api.post<Job>(`/templates/${t.id}/launch`, body);
    navigate(`/jobs/${job.id}`);
  }
  const launch = (t: Template) => {
    if (launchSurvey(t) || t.prompts.length) {
      setAsking(t);
      return;
    }
    // Without a survey or prompts, at once, unless its machine credentials ask secrets at launch.
    api
      .post<AskedCredential[]>(`/templates/${t.id}/asked-credentials`, {})
      .then((asked) => (asked.length ? setAsking(t) : post(t, {})))
      .catch((e: unknown) => onError(t, e instanceof Error ? e.message : String(e)));
  };
  const dialog = asking ? (
    <LaunchWizard
      template={asking}
      onClose={() => setAsking(null)}
      onLaunch={([body]) => post(asking, body ?? {})}
    />
  ) : null;
  return { launch, dialog };
}

/** The launch's wizard; without onLaunch a preview, whose template may be unsaved: ask then says which machine
 * credentials ask secrets with these choices (the saved template's otherwise). initial: prompted values to start from (Run commands' limit). inventories: launch once on each
 * of these (Run commands on several inventories), the inventory field hidden; onLaunch gets a body per inventory,
 * each with the secrets its own machine credentials ask. before: fields above the prompts (Run commands' team). */
export function LaunchWizard({
  template: t,
  onClose,
  onLaunch,
  ask = (choices, s) =>
    api.post<AskedCredential[]>(`/templates/${t.id}/asked-credentials`, choices, s),
  initial,
  inventories,
  before,
  title,
}: {
  template: Template;
  onClose: () => void;
  onLaunch?: (bodies: object[]) => Promise<void>;
  ask?: (choices: LaunchChoices, signal: AbortSignal) => Promise<AskedCredential[]>;
  initial?: Partial<PromptValues>;
  inventories?: Named[];
  before?: React.ReactNode;
  title?: string;
}) {
  const several = inventories ?? [];
  const [values, setValues] = useState(() => ({
    ...promptValues(t),
    ...initial,
    ...(several[0] ? { inventory_id: several[0].id } : {}),
  }));
  const body = promptBody(t, values);
  const survey = useMemo(() => launchSurvey(t), [t]);
  // The secrets asked depend on the inventory and credential chosen: asked again when they change.
  const [secretValues, setSecretValues] = useState<SecretValues>({});
  const choices = JSON.stringify(body.choices);
  const targets = several.length ? several.map((i) => i.id) : [null];
  const settingsOk = !promptProblem(t, values);
  const wanted = JSON.stringify([choices, settingsOk, targets]);
  // An answer keeps what it's for: useLoad shows the last one while the next loads. A failed one asks nothing (the
  // launch says what's missing).
  const asked = useLoad(
    async (s) => {
      const each = await Promise.all(
        targets.map((inventory) =>
          settingsOk
            ? ask({ ...JSON.parse(choices), ...(inventory ? { inventory_id: inventory } : {}) }, s)
            : Promise.resolve([] as AskedCredential[]),
        ),
      ).catch((e) => {
        if (s.aborted) throw e;
        return [];
      });
      return { wanted, each };
    },
    [t.id, wanted],
  );
  const askedEach = asked.data?.each ?? [];
  // Each credential once, though several inventories may ask for it.
  const askedNow = [...new Map(askedEach.flat().map((c) => [c.id, c] as const)).values()];
  // A preview with neither prompts nor a survey starts with the secrets, if any are asked.
  if (!onLaunch && !survey && !t.prompts.length && !asked.data) return null;
  return (
    <SurveyWizard
      survey={survey}
      title={title ?? t.name}
      onClose={onClose}
      settings={
        t.prompts.length || before
          ? {
              content: (
                <Form className="glodrik-form-full" onSubmit={(e) => e.preventDefault()}>
                  {before}
                  {several.length > 0 && (
                    <FormGroup label="Inventories" fieldId="launch-inventories">
                      <div id="launch-inventories" className="glodrik-tags">
                        {several.map((i) => (
                          <span key={i.id} className="glodrik-tag">
                            {i.name}
                          </span>
                        ))}
                      </div>
                      <FormHelperText>
                        <HelperText>
                          <HelperTextItem>A job on each.</HelperTextItem>
                        </HelperText>
                      </FormHelperText>
                    </FormGroup>
                  )}
                  <PromptFields
                    template={t}
                    value={values}
                    onChange={setValues}
                    hide={several.length ? ["inventory"] : undefined}
                  />
                </Form>
              ),
              problem: promptProblem(t, values),
              review: (
                <>
                  {several.length > 0 && (
                    <dl className="glodrik-card-rows">
                      <Row term="Inventories">{several.map((i) => i.name).join(", ")}</Row>
                    </dl>
                  )}
                  <PromptReview
                    template={t}
                    body={body}
                    hide={several.length ? ["inventory"] : undefined}
                  />
                </>
              ),
            }
          : undefined
      }
      secrets={{
        hidden: askedNow.length === 0,
        loading: asked.data?.wanted !== wanted,
        content: (
          <Form className="glodrik-form-full" onSubmit={(e) => e.preventDefault()}>
            <CredentialSecretFields
              asked={askedNow}
              value={secretValues}
              onChange={setSecretValues}
              idPrefix="launch-secret"
            />
          </Form>
        ),
        problem: onLaunch ? secretsProblem(askedNow, secretValues) : null,
        review: null,
      }}
      onLaunch={
        onLaunch &&
        ((answers) =>
          onLaunch(
            targets.map((inventory, i) => {
              const own = askedEach[i] ?? [];
              return {
                ...body.choices,
                ...(inventory ? { inventory_id: inventory } : {}),
                ...(body.limit !== undefined ? { limit: body.limit } : {}),
                extra_vars: body.extra_vars,
                ...(own.length ? { credential_secrets: secretsBody(own, secretValues) } : {}),
                ...(survey ? { survey: answers } : {}),
              };
            }),
          ))
      }
    />
  );
}
