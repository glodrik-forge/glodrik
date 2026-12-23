// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Inspect a template's saved survey and turn it on and off. Editing (password questions' defaults too) and
 * preview use the survey editor and wizard. */

import {
  Alert,
  Button,
  EmptyState,
  EmptyStateBody,
  SearchInput,
  Switch,
  Title,
  ToggleGroup,
  ToggleGroupItem,
  Toolbar,
  ToolbarContent,
  ToolbarItem,
} from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import ListIcon from "@patternfly/react-icons/dist/esm/icons/list-icon";
import PencilAltIcon from "@patternfly/react-icons/dist/esm/icons/pencil-alt-icon";
import ProjectDiagramIcon from "@patternfly/react-icons/dist/esm/icons/project-diagram-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useEffect, useMemo, useRef, useState } from "react";
import { Link, useSearchParams } from "react-router";
import { api, can, type Template } from "../api";
import { Card, SettingStatus } from "../components/DetailCard";
import { DetailsPanel } from "../components/DetailsPanel";
import { SurveyWizard } from "../components/SurveyWizard";
import { TableFooter, usePaging } from "../components/TableFooter";
import { useListKeys } from "../components/useListKeys";
import { launchSurvey, type SurveyQuestion } from "../survey";
import {
  QUESTION_TYPES,
  type QuestionEntry,
  type SurveyRule,
  surveyDefault,
  surveyOverview,
} from "../surveyOverview";
import { SurveyMap, SurveyRuleLink } from "./SurveyMap";
import "./survey-overview.css";
import { useSort } from "../components/useSort";

type SelectQuestion = (id: string | null) => void;
type QuestionLink = (id: string) => string;

export function SurveyOverview({
  t,
  onEdit,
  onChange,
}: {
  t: Template;
  onEdit?: () => void;
  /** After the switch changed. */
  onChange: () => void;
}) {
  const { survey, name } = t;
  // Run commands' survey comes with Glodrik.
  const edit = can(t, "edit") && !t.built_in;
  const [preview, setPreview] = useState(false);
  const [switching, setSwitching] = useState(false);
  const [error, setError] = useState<string | null>(null);
  async function turn(on: boolean) {
    setSwitching(true);
    setError(null);
    try {
      await api.patch<Template>(`/templates/${t.id}`, { survey_enabled: on });
      onChange();
    } catch (e) {
      setError(e instanceof Error ? e.message : String(e));
    } finally {
      setSwitching(false);
    }
  }
  const [params, setParams] = useSearchParams();
  const overview = useMemo(() => (survey ? surveyOverview(survey) : null), [survey]);
  const details = useRef<HTMLDivElement>(null);
  const chosen = overview?.questions.find(({ id }) => id === params.get("question"));
  // biome-ignore lint/correctness/useExhaustiveDependencies: reruns on exactly these, by design
  useEffect(() => {
    if (chosen && window.matchMedia("(max-width: 1150px)").matches) {
      details.current?.focus();
    }
  }, [chosen?.id]);
  if (!survey || !overview?.questions.length) {
    return (
      <Card
        title="Survey"
        after={
          <EmptyState titleText="No survey questions" headingLevel="h3" variant="sm">
            <EmptyStateBody>Jobs start without asking for answers.</EmptyStateBody>
            {onEdit && (
              <Button variant="secondary" icon={<PencilAltIcon />} onClick={onEdit}>
                Edit survey
              </Button>
            )}
          </EmptyState>
        }
      />
    );
  }

  const list = params.get("view") === "list";
  const change = (key: string, value: string | null) => {
    const next = new URLSearchParams(params);
    if (value === null) next.delete(key);
    else next.set(key, value);
    return next;
  };
  const choose: SelectQuestion = (id) =>
    setParams(change("question", id === chosen?.id ? null : id), { replace: true });
  const toQuestion: QuestionLink = (id) => `?${change("question", id)}`;
  const close = () => {
    document.getElementById(`survey-question-${chosen?.id}`)?.focus();
    choose(null);
  };

  return (
    <div className="glodrik-survey-overview">
      <div className="glodrik-panel glodrik-survey-toolbar">
        <div className="glodrik-survey-summary">
          <Title headingLevel="h2" size="lg">
            Survey structure
          </Title>
          <span className="glodrik-muted">
            {overview.questions.length} {overview.questions.length === 1 ? "question" : "questions"}
            {" · "}
            {overview.sections.length} {overview.sections.length === 1 ? "section" : "sections"}
          </span>
        </div>
        <div className="glodrik-survey-actions">
          <Switch
            id="survey-enabled"
            label="Survey enabled"
            isChecked={t.survey_enabled}
            isDisabled={!edit || switching}
            onChange={(_e, on) => void turn(on)}
          />
          <ToggleGroup aria-label="Survey view" isCompact>
            <ToggleGroupItem
              icon={<ProjectDiagramIcon />}
              text="Map"
              isSelected={!list}
              onChange={() => setParams(change("view", null), { replace: true })}
            />
            <ToggleGroupItem
              icon={<ListIcon />}
              text="List"
              isSelected={list}
              onChange={() => setParams(change("view", "list"), { replace: true })}
            />
          </ToggleGroup>
          <Button variant="secondary" onClick={() => setPreview(true)}>
            Preview launch
          </Button>
          {onEdit && (
            <Button variant="secondary" icon={<PencilAltIcon />} onClick={onEdit}>
              Edit survey
            </Button>
          )}
        </div>
      </div>
      {error && <Alert variant="danger" isInline title={error} />}
      {!t.survey_enabled && (
        <Alert
          variant="warning"
          isInline
          title="The survey is off: launches, schedules, webhooks and host requests don't ask it."
        />
      )}
      <div className={chosen ? "glodrik-details-split" : undefined}>
        {list ? (
          <QuestionList questions={overview.questions} selected={chosen?.id} onSelect={choose} />
        ) : (
          <SurveyMap
            rows={overview.rows}
            sections={overview.sections}
            selected={chosen?.id}
            onSelect={choose}
            toQuestion={toQuestion}
          />
        )}
        {chosen && (
          <div ref={details} tabIndex={-1}>
            <QuestionDetails
              t={t}
              entry={chosen}
              controls={overview.controls.get(chosen.id) ?? []}
              toQuestion={toQuestion}
              onClose={close}
            />
          </div>
        )}
      </div>
      {preview && (
        <SurveyWizard
          survey={launchSurvey({ ...t, survey_enabled: true })}
          title={name}
          onClose={() => setPreview(false)}
        />
      )}
    </div>
  );
}

function QuestionList({
  questions,
  selected,
  onSelect,
}: {
  questions: QuestionEntry[];
  selected?: string;
  onSelect: SelectQuestion;
}) {
  const [search, setSearch] = useState("");
  const q = search.trim().toLowerCase();
  const filtered = questions.filter(({ title, question }) =>
    [question.label, question.variable, title].some((text) => text.toLowerCase().includes(q)),
  );
  const { sorted, th } = useSort(filtered, {
    question: (x) => x.question.label || x.question.variable,
    section: (x) => x.title,
    type: (x) => QUESTION_TYPES[x.question.type],
    visibility: (x) => (x.visibility.length ? 1 : 0),
  });
  const paging = usePaging(sorted, q);
  useListKeys({ table: ".glodrik-survey-table", search: "#glodrik-survey-find" });
  return (
    <div>
      <div className="glodrik-panel">
        <Toolbar>
          <ToolbarContent>
            <ToolbarItem>
              <SearchInput
                searchInputId="glodrik-survey-find"
                aria-label="Find a question"
                placeholder="Find a question…"
                value={search}
                onChange={(_event, value) => setSearch(value)}
                onClear={() => setSearch("")}
              />
            </ToolbarItem>
          </ToolbarContent>
        </Toolbar>
        {paging.shown.length ? (
          <Table aria-label="Survey questions" variant="compact" className="glodrik-survey-table">
            <Thead>
              <Tr>
                <Th sort={th("question")}>Question</Th>
                <Th sort={th("section")}>Section</Th>
                <Th sort={th("type")}>Type</Th>
                <Th sort={th("visibility")} className="glodrik-split-hide">
                  Visibility
                </Th>
                <Th screenReaderText="Question details" />
              </Tr>
            </Thead>
            <Tbody>
              {paging.shown.map(({ id, title, question, visibility }) => (
                <Tr
                  key={id}
                  isClickable
                  onRowClick={() => onSelect(id)}
                  className={id === selected ? "glodrik-row-chosen" : undefined}
                >
                  <Td dataLabel="Question">
                    <button
                      id={`survey-question-${id}`}
                      type="button"
                      className="glodrik-row-button glodrik-break"
                      data-row-focus
                      aria-pressed={id === selected}
                      onClick={(event) => {
                        event.stopPropagation();
                        onSelect(id);
                      }}
                    >
                      {question.label}
                    </button>
                    <div className="glodrik-mono glodrik-muted glodrik-break">
                      {question.variable}
                    </div>
                  </Td>
                  <Td dataLabel="Section" className="glodrik-break">
                    {title}
                  </Td>
                  <Td dataLabel="Type">
                    {QUESTION_TYPES[question.type]}
                    {question.required && <span className="glodrik-muted"> · Required</span>}
                  </Td>
                  <Td dataLabel="Visibility" className="glodrik-split-hide">
                    {visibility.length ? "Conditional" : "Always visible"}
                  </Td>
                  <Td isActionCell>
                    <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
                  </Td>
                </Tr>
              ))}
            </Tbody>
          </Table>
        ) : (
          <EmptyState titleText="No question matches" headingLevel="h3" variant="sm">
            <EmptyStateBody>
              <Button variant="link" onClick={() => setSearch("")}>
                Clear the filters
              </Button>
            </EmptyStateBody>
          </EmptyState>
        )}
      </div>
      <TableFooter {...paging.footer} />
    </div>
  );
}

function DefaultValue({ question }: { question: SurveyQuestion }) {
  const value = surveyDefault(question);
  return value === null ? <>None</> : <span className="glodrik-mono glodrik-break">{value}</span>;
}

function QuestionDetails({
  t,
  entry,
  controls,
  toQuestion,
  onClose,
}: {
  t: Template;
  entry: QuestionEntry;
  controls: SurveyRule[];
  toQuestion: QuestionLink;
  onClose: () => void;
}) {
  const { question, visibility } = entry;
  return (
    <DetailsPanel title="Question details" onClose={onClose}>
      <Title headingLevel="h3" size="md" className="glodrik-break">
        {question.label}
      </Title>
      {question.help && <p className="glodrik-muted glodrik-break">{question.help}</p>}
      <dl className="glodrik-event-facts">
        <div>
          <dt>Section</dt>
          <dd>{entry.title}</dd>
        </div>
        <div>
          <dt>Variable</dt>
          <dd className="glodrik-mono">{question.variable}</dd>
        </div>
        <div>
          <dt>Type</dt>
          <dd>{QUESTION_TYPES[question.type]}</dd>
        </div>
        <div>
          <dt>Required</dt>
          <dd>
            <SettingStatus enabled={question.required}>{String(question.required)}</SettingStatus>
          </dd>
        </div>
        <div>
          <dt>Default</dt>
          <dd>
            {question.type === "password" ? (
              t.survey_password_defaults.includes(question.variable) ? (
                "Set"
              ) : (
                "None"
              )
            ) : (
              <DefaultValue question={question} />
            )}
          </dd>
        </div>
        {question.min != null && (
          <div>
            <dt>Minimum</dt>
            <dd className="glodrik-mono">{question.min}</dd>
          </div>
        )}
        {question.max != null && (
          <div>
            <dt>Maximum</dt>
            <dd className="glodrik-mono">{question.max}</dd>
          </div>
        )}
        {question.pattern && (
          <div>
            <dt>Pattern</dt>
            <dd className="glodrik-mono">{question.pattern}</dd>
          </div>
        )}
      </dl>
      {!!question.choices?.length && (
        <section className="glodrik-event-change" aria-label="Choices">
          <Title headingLevel="h3" size="md">
            Choices
          </Title>
          <ul className="glodrik-panel glodrik-survey-detail-list">
            {question.choices.map((choice) => (
              <li key={JSON.stringify(choice.value)}>
                <div className="glodrik-survey-choice">
                  <strong>{choice.label}</strong>
                  <span className="glodrik-mono">{choice.value}</span>
                </div>
                {choice.when && (
                  <span className="glodrik-mono glodrik-muted">If {choice.when}</span>
                )}
              </li>
            ))}
          </ul>
        </section>
      )}
      <section className="glodrik-event-change" aria-label="Visibility">
        <Title headingLevel="h3" size="md">
          Visibility
        </Title>
        {visibility.length ? (
          <dl className="glodrik-event-facts">
            {visibility.map((rule) => (
              <div key={rule.kind}>
                <dt>{rule.kind === "section" ? "Section if" : "Question if"}</dt>
                <dd>
                  <SurveyRuleLink rule={rule} toQuestion={toQuestion} />
                </dd>
              </div>
            ))}
          </dl>
        ) : (
          <p>Always visible</p>
        )}
      </section>
      {controls.length > 0 && (
        <section className="glodrik-event-change" aria-label="Controls visibility of">
          <Title headingLevel="h3" size="md">
            Controls visibility of
          </Title>
          <ul className="glodrik-panel glodrik-survey-detail-list">
            {controls.map((rule, index) => (
              <li key={index}>
                {rule.target ? (
                  <Link
                    to={toQuestion(rule.target)}
                    replace
                    preventScrollReset
                    className="glodrik-name-link"
                  >
                    {rule.label}
                  </Link>
                ) : (
                  <strong>{rule.label}</strong>
                )}
                <div className="glodrik-mono glodrik-muted">{rule.condition}</div>
              </li>
            ))}
          </ul>
        </section>
      )}
    </DetailsPanel>
  );
}
