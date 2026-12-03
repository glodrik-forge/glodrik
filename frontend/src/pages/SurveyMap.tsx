// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The survey's visibility diagram. The cards are HTML controls, and connectors show conditions or continuation. */

import { Button, Title } from "@patternfly/react-core";
import AngleRightIcon from "@patternfly/react-icons/dist/esm/icons/angle-right-icon";
import ArrowDownIcon from "@patternfly/react-icons/dist/esm/icons/arrow-down-icon";
import ArrowLeftIcon from "@patternfly/react-icons/dist/esm/icons/arrow-left-icon";
import { useLayoutEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { Card } from "../components/DetailCard";
import { SurveyIcon, toneClass } from "../kindIcons";
import {
  type Otherwise,
  QUESTION_TYPES,
  type QuestionEntry,
  type SectionEntry,
  type SurveyRule,
  surveyConnections,
  surveyContinuations,
  surveyDefault,
  surveyOtherwise,
  surveyQuestionGroups,
} from "../surveyOverview";

type SelectQuestion = (id: string) => void;
type QuestionLink = (id: string) => string;

export function SurveyMap({
  rows,
  sections,
  selected,
  onSelect,
  toQuestion,
}: {
  rows: SectionEntry[][];
  sections: SectionEntry[];
  selected?: string;
  onSelect: SelectQuestion;
  toQuestion: QuestionLink;
}) {
  const map = useRef<HTMLDivElement>(null);
  const [paths, setPaths] = useState<{
    conditions: ReturnType<typeof surveyConnections>;
    continuations: ReturnType<typeof surveyContinuations>;
    otherwise: Otherwise[];
  }>({ conditions: [], continuations: [], otherwise: [] });
  useLayoutEffect(() => {
    const plane = map.current;
    if (!plane) return;
    const nodes = [...plane.querySelectorAll<HTMLElement>("[data-survey-node]")];
    const measure = () => {
      const origin = plane.getBoundingClientRect();
      const bounds = new Map(
        nodes.map((node) => {
          const rect = node.getBoundingClientRect();
          return [
            Number(node.dataset.surveyNode),
            {
              left: rect.left - origin.left,
              right: rect.right - origin.left,
              top: rect.top - origin.top,
              bottom: rect.bottom - origin.top,
            },
          ] as const;
        }),
      );
      setPaths({
        conditions: surveyConnections(sections, bounds),
        continuations: surveyContinuations(rows, bounds),
        otherwise: surveyOtherwise(rows, bounds, origin.width),
      });
    };
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(plane);
    for (const node of nodes) observer.observe(node);
    return () => observer.disconnect();
  }, [rows, sections]);

  return (
    <Card
      title="Visibility map"
      after={
        <div className="glodrik-survey-map-shell">
          <div className="glodrik-survey-map" ref={map}>
            <MapPaths
              routes={paths.conditions}
              continuations={paths.continuations}
              otherwise={paths.otherwise}
            />
            {rows.map((group) => (
              <div key={group[0]!.index} className="glodrik-survey-branches">
                {group.map((section) => (
                  <MapSection
                    key={section.index}
                    section={section}
                    selected={selected}
                    onSelect={onSelect}
                    toQuestion={toQuestion}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      }
    />
  );
}

type Point = { x: number; y: number };

/** A route's straight pieces; the muted ones dashed along their direction. */
const segments = (points: Point[], key: string, className?: string) =>
  points.slice(1).map((end, index) => {
    const start = points[index]!;
    const vertical = start.x === end.x;
    return (
      <span
        key={`${key}.${index}`}
        className={className && `${className} ${vertical ? "glodrik-v" : "glodrik-h"}`}
        style={{
          left: Math.min(start.x, end.x),
          top: Math.min(start.y, end.y),
          width: Math.abs(end.x - start.x) || 2,
          height: Math.abs(end.y - start.y) || 2,
        }}
      />
    );
  });

function MapPaths({
  routes,
  continuations,
  otherwise,
}: {
  routes: ReturnType<typeof surveyConnections>;
  continuations: ReturnType<typeof surveyContinuations>;
  otherwise: Otherwise[];
}) {
  return (
    <div className="glodrik-survey-paths" aria-hidden>
      {[...routes, ...continuations.flatMap(({ paths }) => paths)].flatMap((points, route) =>
        segments(points, String(route)),
      )}
      {continuations.map(({ arrow }, index) => (
        <ArrowDownIcon
          key={index}
          className={`glodrik-survey-continuation-arrow ${toneClass("automation")}`}
          style={{ left: arrow.x, top: arrow.y }}
        />
      ))}
      {otherwise.map(({ path, arrow, label }, index) => [
        ...segments(path, `otherwise.${index}`, "glodrik-survey-otherwise"),
        <ArrowLeftIcon
          key={`otherwise.${index}.arrow`}
          className="glodrik-survey-continuation-arrow glodrik-muted"
          style={{ left: arrow.x, top: arrow.y }}
        />,
        <span
          key={`otherwise.${index}.label`}
          className="glodrik-survey-otherwise-label glodrik-muted"
          style={{ left: label.x, top: label.y }}
        >
          otherwise
        </span>,
      ])}
    </div>
  );
}

function MapSection({
  section,
  selected,
  onSelect,
  toQuestion,
}: {
  section: SectionEntry;
  selected?: string;
  onSelect: SelectQuestion;
  toQuestion: QuestionLink;
}) {
  return (
    <section className="glodrik-survey-branch" aria-label={section.title}>
      {section.rule && (
        <div className="glodrik-survey-connector">
          <SurveyRuleLink rule={section.rule} toQuestion={toQuestion} />
          <ArrowDownIcon
            className={`glodrik-survey-branch-arrow ${toneClass("automation")}`}
            aria-hidden
          />
        </div>
      )}
      <div
        className="glodrik-panel glodrik-survey-section"
        data-survey-node={section.index}
        data-selected={section.questions.some(({ id }) => id === selected) || undefined}
      >
        <header className="glodrik-survey-section-head">
          <Title headingLevel="h3" size="lg" className="glodrik-survey-node-title">
            <SurveyIcon className={toneClass("automation")} aria-hidden />
            {section.title}
          </Title>
          {section.page.description && <p className="glodrik-muted">{section.page.description}</p>}
        </header>
        <ul className="glodrik-survey-questions">
          {surveyQuestionGroups(section.questions).map(({ questions, rule }) => {
            const first = questions[0]!;
            if (!rule) {
              return (
                <li key={first.id}>
                  <MapQuestion entry={first} selected={selected} onSelect={onSelect} />
                </li>
              );
            }
            const label = `survey-condition-${first.id}`;
            return (
              <li key={first.id} className="glodrik-survey-inset">
                <div
                  className="glodrik-panel glodrik-survey-condition"
                  role="group"
                  aria-labelledby={label}
                >
                  <div id={label} className="glodrik-survey-condition-head">
                    <span className="glodrik-muted">If</span>
                    <SurveyRuleLink rule={rule} toQuestion={toQuestion} />
                  </div>
                  <ul className="glodrik-survey-questions">
                    {questions.map((entry) => (
                      <li key={entry.id}>
                        <MapQuestion entry={entry} selected={selected} onSelect={onSelect} />
                      </li>
                    ))}
                  </ul>
                </div>
              </li>
            );
          })}
        </ul>
        {!section.questions.length && (
          <p className="glodrik-survey-empty glodrik-muted">No questions</p>
        )}
      </div>
    </section>
  );
}

function MapQuestion({
  entry: { question, id },
  selected,
  onSelect,
}: {
  entry: QuestionEntry;
  selected?: string;
  onSelect: SelectQuestion;
}) {
  const value = surveyDefault(question);
  const choices = question.choices;
  return (
    <Button
      id={`survey-question-${id}`}
      variant="plain"
      isBlock
      className="glodrik-survey-question"
      aria-pressed={id === selected}
      onClick={() => onSelect(id)}
    >
      <span className="glodrik-survey-question-row">
        <span className="glodrik-survey-question-text">
          <strong>{question.label}</strong>
          <span className="glodrik-survey-question-meta glodrik-muted">
            {question.label !== question.variable && (
              <span className="glodrik-mono">{question.variable}</span>
            )}
            <span>
              {QUESTION_TYPES[question.type]}
              {question.required ? " · Required" : ""}
            </span>
            {value !== null && (
              <span>
                Default: <span className="glodrik-mono">{value}</span>
              </span>
            )}
          </span>
          {!!choices?.length && (
            <span className="glodrik-tags">
              {choices.slice(0, 4).map(({ value }) => (
                <span key={JSON.stringify(value)} className="glodrik-tag glodrik-mono">
                  {value}
                </span>
              ))}
              {choices.length > 4 && <span className="glodrik-tag">+{choices.length - 4}</span>}
            </span>
          )}
        </span>
        <AngleRightIcon className="glodrik-row-chevron" aria-hidden />
      </span>
    </Button>
  );
}

export function SurveyRuleLink({
  rule,
  toQuestion,
}: {
  rule: SurveyRule;
  toQuestion: QuestionLink;
}) {
  const source = rule.sources.length === 1 ? rule.sources[0] : undefined;
  if (source) {
    return (
      <Link
        to={toQuestion(source.id)}
        replace
        preventScrollReset
        title={source.question.label}
        className="glodrik-chip glodrik-name-link glodrik-mono glodrik-break"
      >
        {rule.condition}
      </Link>
    );
  }
  return <span className="glodrik-chip glodrik-mono glodrik-break">{rule.condition}</span>;
}
