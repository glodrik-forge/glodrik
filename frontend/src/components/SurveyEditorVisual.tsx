// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later

import {
  Alert,
  Button,
  Checkbox,
  FormGroup,
  TextArea,
  TextInput,
  Title,
  TreeView,
  type TreeViewDataItem,
} from "@patternfly/react-core";
import AngleDownIcon from "@patternfly/react-icons/dist/esm/icons/angle-down-icon";
import AngleUpIcon from "@patternfly/react-icons/dist/esm/icons/angle-up-icon";
import PlusIcon from "@patternfly/react-icons/dist/esm/icons/plus-icon";
import TrashIcon from "@patternfly/react-icons/dist/esm/icons/trash-icon";
import { Table, Tbody, Td, Th, Thead, Tr } from "@patternfly/react-table";
import { useMemo, useState } from "react";
import { capital, checkValue, type QuestionType } from "../survey";
import {
  type EditorPage,
  type EditorQuestion,
  editSurvey,
  newSurveyQuestion,
  readSurveyEditor,
  type SurveyEdit,
  type SurveyPath,
  surveyChoiceFields,
  surveyNumber,
} from "../surveyEditor";
import { QUESTION_TYPES } from "../surveyOverview";
import { ConfirmModal } from "./ConfirmModal";
import { FieldHelp, Helper, MenuSelect, Section } from "./FormCard";
import "./survey-editor.css";

type Change = (edit: SurveyEdit) => void;
type Fields = Record<string, unknown>;
type Selection = { page: number; question?: number };
const text = (value: unknown) =>
  typeof value === "string" || typeof value === "number" ? String(value) : "";
const pageName = (page: EditorPage, index: number) => text(page.title) || `Page ${index + 1}`;
const questionName = (question: EditorQuestion, index: number) =>
  text(question.label) || text(question.variable) || `Question ${index + 1}`;
const choosable = (type: unknown) => type === "choice" || type === "multichoice";

/** The defaults of password questions: set apart from the survey's YAML, encrypted and never shown. The editor
 * collects what changes (a value, or null to remove one); its page saves them with the survey. */
export interface PasswordDefaults {
  /** Variables whose question has a default now. */
  set: string[];
  changes: Record<string, string | null>;
  onChange: (variable: string, value: string | null | undefined) => void;
}

export function SurveyEditorVisual({
  source,
  onChange,
  passwordDefaults,
}: {
  source: string;
  onChange: (source: string) => void;
  passwordDefaults?: PasswordDefaults;
}) {
  const model = useMemo(() => readSurveyEditor(source), [source]);
  const [selection, select] = useState<Selection>({ page: 0 });
  const [removing, setRemoving] = useState<{ title: string; run: () => void } | null>(null);
  if (!model) {
    return (
      <Alert isInline variant="warning" title="This draft can’t be edited visually">
        Use YAML to fix its structure or expand aliases, then switch back to Visual.
      </Alert>
    );
  }

  const { pages } = model;
  const pageIndex = Math.min(selection.page, Math.max(pages.length - 1, 0));
  const page = pages[pageIndex];
  const questionIndex = selection.question;
  const question = questionIndex === undefined ? undefined : page?.questions[questionIndex];
  const pagePath = ["pages", pageIndex];
  const questionPath = [...pagePath, "questions", questionIndex ?? 0];
  const change: Change = (edit) => onChange(editSurvey(model, edit));
  const update = (path: SurveyPath) => (fields: Fields) => change({ kind: "fields", path, fields });
  const addPage = () => {
    change({
      kind: "add",
      path: ["pages"],
      value: { title: `Page ${pages.length + 1}`, questions: [] },
    });
    select({ page: pages.length });
  };
  const addQuestion = () => {
    if (!page) return;
    change({ kind: "add", path: [...pagePath, "questions"], value: newSurveyQuestion(pages) });
    select({ page: pageIndex, question: page.questions.length });
  };
  const move = (offset: -1 | 1) => {
    change({ kind: "move", path: question ? questionPath : pagePath, offset });
    select(
      question
        ? { page: pageIndex, question: questionIndex! + offset }
        : { page: pageIndex + offset },
    );
  };
  const remove = () => {
    const title = question ? "Remove question" : "Remove section";
    setRemoving({
      title,
      run: () => {
        change({ kind: "remove", path: question ? questionPath : pagePath });
        select({ page: pageIndex });
      },
    });
  };

  const items = pages.map(
    (entry, pi): TreeViewDataItem => ({
      id: String(pi),
      name: <TreeName name={pageName(entry, pi)} when={entry.when} />,
      defaultExpanded: true,
      children: entry.questions.map((q, qi) => ({
        id: `${pi}.${qi}`,
        name: <TreeName name={questionName(q, qi)} when={q.when} />,
      })),
    }),
  );
  const active =
    question && questionIndex !== undefined
      ? items[pageIndex]?.children?.[questionIndex]
      : items[pageIndex];
  const itemTitle =
    page &&
    (question && questionIndex !== undefined
      ? questionName(question, questionIndex)
      : pageName(page, pageIndex));

  return (
    <div className="glodrik-survey-editor-grid">
      <Section
        title="Sections"
        aside={
          <Button variant="secondary" size="sm" icon={<PlusIcon />} onClick={addPage}>
            Add section
          </Button>
        }
      >
        {items.length ? (
          <div className="glodrik-survey-editor-outline">
            <TreeView
              className="glodrik-tree"
              aria-label="Sections and questions"
              data={items}
              hasSelectableNodes
              activeItems={active ? [active] : []}
              compareItems={(a, b) => a.id === b.id}
              onSelect={(_event, item) => {
                const [page, question] = item.id!.split(".").map(Number);
                select({ page: page!, question });
              }}
            />
          </div>
        ) : (
          <p className="glodrik-muted">No sections yet.</p>
        )}
      </Section>
      {page && (
        <Section
          title={question ? "Question settings" : "Section settings"}
          aside={
            <div className="glodrik-survey-editor-order">
              <OrderActions
                kind={question ? "question" : "section"}
                index={question ? questionIndex! : pageIndex}
                count={question ? page.questions.length : pages.length}
                onMove={move}
                onRemove={remove}
              />
              <Button variant="secondary" size="sm" icon={<PlusIcon />} onClick={addQuestion}>
                Add question
              </Button>
            </div>
          }
        >
          <div
            key={question ? questionPath.join(".") : pageIndex}
            className="glodrik-survey-editor-fields glodrik-survey-editor-settings"
          >
            {question ? (
              <QuestionSettings
                question={question}
                path={questionPath}
                change={change}
                passwordDefaults={passwordDefaults}
              />
            ) : (
              <div className="glodrik-form-grid">
                <SurveyText
                  id="survey-section-title"
                  label="Title"
                  value={page.title}
                  wide
                  onChange={(title) => update(pagePath)({ title })}
                />
                <SurveyText
                  id="survey-section-description"
                  label="Description"
                  value={page.description}
                  wide
                  multiline
                  onChange={(description) => update(pagePath)({ description })}
                />
                <Visibility
                  id="survey-section-when"
                  value={page.when}
                  onChange={(when) => update(pagePath)({ when })}
                />
              </div>
            )}
          </div>
        </Section>
      )}
      {removing && (
        <ConfirmModal
          title={`${removing.title}?`}
          confirm={removing.title}
          icon={<TrashIcon />}
          action={async () => removing.run()}
          onDone={() => setRemoving(null)}
          onClose={() => setRemoving(null)}
        >
          <p className="glodrik-break">{itemTitle}</p>
        </ConfirmModal>
      )}
    </div>
  );
}

/** A tree entry; a conditional one shows its condition after its name. */
function TreeName({ name, when }: { name: string; when: unknown }) {
  const condition = text(when);
  return (
    <span className="glodrik-survey-tree-name">
      <span className="glodrik-break">{name}</span>
      {condition && (
        <span className="glodrik-mono glodrik-muted glodrik-ellipsis" title={condition}>
          if {condition}
        </span>
      )}
    </span>
  );
}

function OrderActions({
  kind,
  index,
  count,
  onMove,
  onRemove,
}: {
  kind: string;
  index: number;
  count: number;
  onMove: (offset: -1 | 1) => void;
  onRemove: () => void;
}) {
  return (
    <div className="glodrik-survey-editor-order">
      <Button
        variant="plain"
        size="sm"
        icon={<AngleUpIcon />}
        aria-label={`Move ${kind} up`}
        title={`Move ${kind} up`}
        isDisabled={index <= 0}
        onClick={() => onMove(-1)}
      />
      <Button
        variant="plain"
        size="sm"
        icon={<AngleDownIcon />}
        aria-label={`Move ${kind} down`}
        title={`Move ${kind} down`}
        isDisabled={index >= count - 1}
        onClick={() => onMove(1)}
      />
      <Button
        variant="plain"
        size="sm"
        isDanger
        icon={<TrashIcon />}
        aria-label={`Remove ${kind}`}
        title={`Remove ${kind}`}
        onClick={onRemove}
      />
    </div>
  );
}

function SurveyText({
  id,
  label,
  value,
  onChange,
  wide,
  multiline,
  mono,
  required,
  numeric,
}: {
  id: string;
  label: string;
  value: unknown;
  onChange: (value: string) => void;
  wide?: boolean;
  multiline?: boolean;
  mono?: boolean;
  required?: boolean;
  numeric?: boolean;
}) {
  return (
    <FormGroup
      label={label}
      fieldId={id}
      isRequired={required}
      className={wide ? "glodrik-form-wide" : undefined}
    >
      {multiline ? (
        <TextArea
          id={id}
          value={text(value)}
          onChange={(_e, value) => onChange(value)}
          rows={2}
          resizeOrientation="vertical"
        />
      ) : (
        <TextInput
          id={id}
          value={text(value)}
          onChange={(_e, value) => onChange(value)}
          inputMode={numeric ? "decimal" : undefined}
          className={mono ? "glodrik-mono" : undefined}
          spellCheck={!mono}
        />
      )}
    </FormGroup>
  );
}

function Visibility({
  id,
  value,
  onChange,
}: {
  id: string;
  value: unknown;
  onChange: (value: string | null) => void;
}) {
  return (
    <FormGroup
      label="Show when"
      fieldId={id}
      className="glodrik-form-wide"
      labelHelp={
        <FieldHelp label="Show when">
          Leave empty to always show this item. A condition such as{" "}
          <code className="glodrik-mono">platform == "aws"</code> can refer to earlier answers.
        </FieldHelp>
      }
    >
      <TextArea
        id={id}
        className="glodrik-mono"
        value={text(value)}
        rows={1}
        autoResize
        resizeOrientation="vertical"
        spellCheck={false}
        onChange={(_e, value) => onChange(value.trim() ? value : null)}
      />
    </FormGroup>
  );
}

const questionTypes = Object.entries(QUESTION_TYPES).map(([value, label]) => ({ value, label }));
const textTypes = ["text", "textarea", "password"];

function QuestionSettings({
  question,
  path,
  change,
  passwordDefaults,
}: {
  question: EditorQuestion;
  path: SurveyPath;
  change: Change;
  passwordDefaults?: PasswordDefaults;
}) {
  const type = (typeof question.type === "string" ? question.type : "text") as QuestionType;
  const update = (fields: Fields) => change({ kind: "fields", path, fields });
  const numeric = type === "integer" || type === "float";
  const unit = numeric ? "" : choosable(type) ? " choices" : " length";
  return (
    <>
      <div className="glodrik-form-grid">
        <SurveyText
          id="survey-question-label"
          label="Label"
          value={question.label}
          onChange={(label) => update({ label })}
        />
        <SurveyText
          id="survey-question-variable"
          label="Variable"
          value={question.variable}
          required
          mono
          onChange={(variable) => update({ variable })}
        />
        <FormGroup label="Type" fieldId="survey-question-type">
          <MenuSelect
            id="survey-question-type"
            value={type}
            options={questionTypes}
            onChange={(nextType) => {
              if (nextType === type) return;
              const fields: Fields = { type: nextType };
              for (const field of ["default", "min", "max", "pattern", "choices", "required"]) {
                if (question[field] == null) continue;
                if (field === "choices" && choosable(nextType) && choosable(type)) continue;
                if (field === "required" && nextType !== "boolean") continue;
                fields[field] = field === "required" ? false : null;
              }
              update(fields);
            }}
          />
        </FormGroup>
        <Visibility
          id="survey-question-when"
          value={question.when}
          onChange={(when) => update({ when })}
        />
        <SurveyText
          id="survey-question-help"
          label="Help text"
          value={question.help}
          wide
          multiline
          onChange={(help) => update({ help })}
        />
        {type !== "boolean" && (
          <FormGroup className="glodrik-form-wide">
            <Checkbox
              id="survey-question-required"
              label="Required"
              isChecked={question.required === true}
              onChange={(_e, required) => update({ required })}
            />
          </FormGroup>
        )}
        {type !== "boolean" && (
          <>
            <SurveyText
              id="survey-question-min"
              label={`Minimum${unit}`}
              value={question.min}
              numeric
              onChange={(value) => update({ min: surveyNumber(value) })}
            />
            <SurveyText
              id="survey-question-max"
              label={`Maximum${unit}`}
              value={question.max}
              numeric
              onChange={(value) => update({ max: surveyNumber(value) })}
            />
          </>
        )}
        {textTypes.includes(type) && (
          <SurveyText
            id="survey-question-pattern"
            label="Pattern"
            value={question.pattern}
            wide
            mono
            onChange={(pattern) => update({ pattern: pattern || null })}
          />
        )}
        {type !== "password" ? (
          <DefaultAnswer
            type={type}
            question={question}
            onChange={(value) => update({ default: value })}
          />
        ) : (
          passwordDefaults &&
          typeof question.variable === "string" &&
          question.variable && (
            <PasswordDefault
              variable={question.variable}
              question={question}
              defaults={passwordDefaults}
            />
          )
        )}
      </div>
      {choosable(type) && <ChoiceSettings question={question} path={path} change={change} />}
    </>
  );
}

/** A password question's default: write-only, as a credential's secrets. Empty keeps what's stored. */
function PasswordDefault({
  variable,
  question,
  defaults,
}: {
  variable: string;
  question: EditorQuestion;
  defaults: PasswordDefaults;
}) {
  const change = defaults.changes[variable];
  const set = defaults.set.includes(variable);
  const value = typeof change === "string" ? change : "";
  const problem = value
    ? checkValue(
        {
          variable,
          label: variable,
          help: null,
          required: false,
          when: null,
          default: null,
          choices: null,
          type: "password",
          min: typeof question.min === "number" ? question.min : null,
          max: typeof question.max === "number" ? question.max : null,
          pattern: typeof question.pattern === "string" ? question.pattern : null,
        },
        value,
        null,
      )[0]
    : null;
  const removed = change === null;
  return (
    <FormGroup
      label="Default answer"
      fieldId="survey-question-default"
      className="glodrik-form-wide"
    >
      <TextInput
        id="survey-question-default"
        type="password"
        value={value}
        autoComplete="new-password"
        placeholder={removed ? "Removed when saved" : set ? "Set: empty keeps it" : "None"}
        validated={problem ? "error" : "default"}
        onChange={(_e, v) => defaults.onChange(variable, v || undefined)}
      />
      {problem && <Helper variant="error">{capital(problem)}</Helper>}
      {set && !removed && (
        <Button variant="link" isInline onClick={() => defaults.onChange(variable, null)}>
          Remove default
        </Button>
      )}
      {removed && (
        <Button variant="link" isInline onClick={() => defaults.onChange(variable, undefined)}>
          Keep default
        </Button>
      )}
    </FormGroup>
  );
}

function DefaultAnswer({
  type,
  question,
  onChange,
}: {
  type: QuestionType;
  question: EditorQuestion;
  onChange: (value: unknown) => void;
}) {
  const { default: value } = question;
  const options = (question.choices ?? []).map(surveyChoiceFields);
  const labels = options.map((choice, index) => ({
    value: String(index),
    label: text(choice.label) || text(choice.value) || `Choice ${index + 1}`,
  }));
  if (type === "multichoice") {
    const chosen: unknown[] = Array.isArray(value) ? value : [];
    return (
      <FormGroup label="Default answers" role="group" className="glodrik-form-wide">
        <div className="glodrik-form-checks">
          {options.length ? (
            options.map((choice, index) => (
              <Checkbox
                key={index}
                id={`survey-default-choice-${index}`}
                label={labels[index]!.label}
                isChecked={chosen.includes(choice.value)}
                onChange={(_e, checked) =>
                  onChange(
                    checked ? [...chosen, choice.value] : chosen.filter((v) => v !== choice.value),
                  )
                }
              />
            ))
          ) : (
            <span className="glodrik-muted">Add choices to set a default.</span>
          )}
          {chosen.length > 0 && (
            <div>
              <Button variant="link" isInline onClick={() => onChange(null)}>
                Clear defaults
              </Button>
            </div>
          )}
        </div>
      </FormGroup>
    );
  }
  if (type === "boolean" || type === "choice") {
    const boolean = type === "boolean";
    const selection = boolean
      ? String(value ?? "")
      : String(options.findIndex((choice) => choice.value === value));
    const values = boolean
      ? [
          { value: "true", label: "Yes" },
          { value: "false", label: "No" },
        ]
      : labels;
    return (
      <FormGroup label="Default answer" fieldId="survey-question-default">
        <MenuSelect
          id="survey-question-default"
          value={selection}
          placeholder="None"
          options={[{ value: "", label: "None" }, ...values]}
          onChange={(value) =>
            onChange(
              value === "" ? null : boolean ? value === "true" : options[Number(value)]?.value,
            )
          }
        />
      </FormGroup>
    );
  }
  const numeric = type === "integer" || type === "float";
  return (
    <SurveyText
      id="survey-question-default"
      label="Default answer"
      value={value}
      multiline={type === "textarea"}
      wide
      numeric={numeric}
      onChange={(value) => onChange(numeric ? surveyNumber(value) : value || null)}
    />
  );
}

/** The choices as a table: each row edits one choice in place, with its order and removal at the end. */
function ChoiceSettings({
  question,
  path,
  change,
}: {
  question: EditorQuestion;
  path: SurveyPath;
  change: Change;
}) {
  // Rows keep a half-typed number of their own; a move or removal gives them their new choice's.
  const [revision, setRevision] = useState(0);
  const choices = (question.choices ?? []).map(surveyChoiceFields);
  const list = [...path, "choices"];
  const add = () => {
    const used = new Set(choices.map(({ value }) => value));
    let number = choices.length + 1;
    while (used.has(`choice_${number}`)) number += 1;
    change({ kind: "add", path: list, value: { value: `choice_${number}` } });
  };
  return (
    <div className="glodrik-survey-editor-fields glodrik-survey-editor-choices">
      <div className="glodrik-survey-editor-toolbar">
        <Title headingLevel="h3" size="md">
          Choices
        </Title>
        <Button variant="secondary" size="sm" icon={<PlusIcon />} onClick={add}>
          Add choice
        </Button>
      </div>
      {choices.length ? (
        <Table
          aria-label="Choices"
          variant="compact"
          className="glodrik-fixed-table glodrik-survey-choice-table"
        >
          <Thead>
            <Tr>
              <Th width={25}>Value</Th>
              <Th width={15}>Number</Th>
              <Th width={25}>Label</Th>
              <Th width={35}>Show when</Th>
              <Th screenReaderText="Actions" className="glodrik-col-actions" />
            </Tr>
          </Thead>
          <Tbody>
            {choices.map((choice, index) => (
              <ChoiceRow
                key={`${index}.${revision}`}
                choice={choice}
                index={index}
                count={choices.length}
                update={(fields) => change({ kind: "fields", path: [...list, index], fields })}
                onMove={(offset) => {
                  change({ kind: "move", path: [...list, index], offset });
                  setRevision((r) => r + 1);
                }}
                onRemove={() => {
                  change({ kind: "remove", path: [...list, index] });
                  setRevision((r) => r + 1);
                }}
              />
            ))}
          </Tbody>
        </Table>
      ) : (
        <p className="glodrik-muted">No choices</p>
      )}
    </div>
  );
}

function ChoiceRow({
  choice,
  index,
  count,
  update,
  onMove,
  onRemove,
}: {
  choice: Fields;
  index: number;
  count: number;
  update: (fields: Fields) => void;
  onMove: (offset: -1 | 1) => void;
  onRemove: () => void;
}) {
  const [numeric, setNumeric] = useState(typeof choice.value === "number");
  const [draft, setDraft] = useState<string | null>(null);
  const numberValue = (value: string) => {
    const parsed = surveyNumber(value);
    return typeof parsed === "number" ? parsed : null;
  };
  const n = index + 1;
  return (
    <Tr>
      <Td dataLabel="Value">
        <TextInput
          aria-label={`Value of choice ${n}`}
          value={draft ?? text(choice.value)}
          className="glodrik-mono"
          spellCheck={false}
          inputMode={numeric ? "decimal" : undefined}
          onChange={(_e, value) => {
            setDraft(numeric ? value : null);
            update({ value: numeric ? numberValue(value) : value });
          }}
        />
      </Td>
      <Td dataLabel="Number">
        <Checkbox
          id={`survey-choice-number-${index}`}
          aria-label={`Choice ${n} is a number`}
          isChecked={numeric}
          onChange={(_e, number) => {
            const value = draft ?? text(choice.value);
            setNumeric(number);
            setDraft(number ? value : null);
            update({ value: number ? numberValue(value) : value });
          }}
        />
      </Td>
      <Td dataLabel="Label">
        <TextInput
          aria-label={`Label of choice ${n}`}
          value={text(choice.label)}
          onChange={(_e, label) => update({ label })}
        />
      </Td>
      <Td dataLabel="Show when">
        <TextInput
          aria-label={`Condition of choice ${n}`}
          value={text(choice.when)}
          className="glodrik-mono"
          spellCheck={false}
          onChange={(_e, when) => update({ when: when.trim() ? when : null })}
        />
      </Td>
      <Td dataLabel="Actions" className="glodrik-survey-choice-actions">
        <OrderActions
          kind={`choice ${n}`}
          index={index}
          count={count}
          onMove={onMove}
          onRemove={onRemove}
        />
      </Td>
    </Tr>
  );
}
