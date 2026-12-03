// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A template's dynamic survey as a wizard (docs: design/surveys.md): one step per page whose condition holds,
 * questions and choices appearing as earlier answers allow (src/survey.ts walks it as the API does), then a review
 * of the variables the job gets. For launching, and as the template form's preview, which launches nothing.
 * useLaunch is the one way to launch a template: at once without a survey, through the wizard with one. */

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
import { useId, useMemo, useState } from "react";
import { useNavigate } from "react-router";
import { api, type Job, type Template } from "../api";
import { type ShownQuestion, type Survey, summary, walk } from "../survey";
import { MenuSelect } from "./FormCard";
import { VarsView } from "./VarsField";

type Answers = Record<string, unknown>;
const key = (page: number, index: number) => `${page}.${index}`;
const REVIEW = "review";

export function SurveyWizard({
  survey,
  title,
  onClose,
  onLaunch,
  collect,
  initial,
}: {
  survey: Survey;
  title: string;
  onClose: () => void;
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
  const [tried, setTried] = useState<Set<number>>(new Set());
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const w = useMemo(
    () =>
      walk(
        survey,
        (q, p, i) => (key(p, i) in answers ? answers[key(p, i)] : initial?.[q.variable]),
        true,
      ),
    [survey, answers, initial],
  );
  const shown = new Map(w.pages.map((p) => [p.index, p]));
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
          onClose={onClose}
          className="glodrik-panel"
          navAriaLabel="Survey steps"
          footer={
            <SurveyFooter
              problems={(page) => (shown.get(page)?.questions ?? []).some((q) => q.problem)}
              onTried={(page) => setTried((t) => new Set(t).add(page))}
              onLaunch={() => void launch()}
              busy={busy}
              canLaunch={w.problems.length === 0 || !onLaunch}
              preview={!onLaunch}
              launchText={collect ?? (onLaunch ? "Launch" : "Done")}
              launchIcon={onLaunch && !collect ? <PlayIcon /> : <CheckIcon />}
            />
          }
        >
          {[
            ...survey.pages.map((page, pi) => {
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
            <WizardStep key={REVIEW} id={REVIEW} name="Review">
              {error && (
                <Alert
                  variant="danger"
                  isInline
                  title={`Launch failed: ${error}`}
                  className="pf-v6-u-mb-md"
                />
              )}
              {w.problems.length > 0 ? (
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
  canLaunch,
  preview,
  launchText,
  launchIcon,
}: {
  problems: (page: number) => boolean;
  onTried: (page: number) => void;
  onLaunch: () => void;
  busy: boolean;
  canLaunch: boolean;
  preview: boolean;
  launchText: string;
  launchIcon: React.ReactNode;
}) {
  const { activeStep, goToNextStep, goToPrevStep, close, steps } = useWizardContext();
  const review = activeStep.id === REVIEW;
  const first = steps.find((s) => !s.isHidden)?.id === activeStep.id;
  const next = () => {
    const page = activeStep.id as number;
    if (problems(page)) onTried(page);
    else void goToNextStep();
  };
  return (
    <WizardFooterWrapper>
      <div className="glodrik-form-actions">
        <Button variant="secondary" onClick={() => void goToPrevStep()} isDisabled={first || busy}>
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
          <Button icon={<ArrowRightIcon />} iconPosition="end" onClick={next}>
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

const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1);

/** Launching a template: at once without a survey, through the wizard with one; then to the job. */
export function useLaunch(onError: (t: Template, message: string) => void) {
  const navigate = useNavigate();
  const [asking, setAsking] = useState<Template | null>(null);
  async function post(t: Template, survey?: Answers) {
    const job = await api.post<Job>(`/templates/${t.id}/launch`, survey ? { survey } : {});
    navigate(`/jobs/${job.id}`);
  }
  const launch = (t: Template) => {
    if (t.survey) {
      setAsking(t);
      return;
    }
    post(t).catch((e: unknown) => onError(t, e instanceof Error ? e.message : String(e)));
  };
  const dialog = asking?.survey ? (
    <SurveyWizard
      survey={asking.survey}
      title={asking.name}
      onClose={() => setAsking(null)}
      onLaunch={(answers) => post(asking, answers)}
    />
  ) : null;
  return { launch, dialog };
}
