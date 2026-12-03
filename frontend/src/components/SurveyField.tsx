// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A template's survey editor (docs: design/surveys.md): YAML, checked by the API as it's typed (POST
 * /surveys/check, the one place that knows the rules), the problems by line in the field's helper text like
 * VarsField's, and a preview in the launch wizard. Empty: no survey. */

import { FormHelperText, HelperText, HelperTextItem, TextArea } from "@patternfly/react-core";
import { useEffect, useState } from "react";
import { api } from "../api";
import { parseSurveyYaml, type Survey, type SurveyProblem } from "../survey";

export interface SurveyCheck {
  /** checking: the API hasn't answered for this text yet. */
  state: "empty" | "checking" | "ok" | "invalid";
  /** What's saved: the YAML as JSON (for the API) and the API's normal form (for the preview). */
  data: unknown;
  survey: Survey | null;
  problems: { line: number; message: string }[];
}

export const EXAMPLE = `# Pages are asked in order; "when" shows a page, question or choice
# only if earlier answers match (conditions as in Ansible's when).
pages:
  - title: Platform
    questions:
      - variable: platform
        label: Where should the server run?
        type: choice
        required: true
        choices:
          - { value: aws, label: AWS }
          - { value: vmware, label: VMware }
  - title: AWS
    when: platform == "aws"
    questions:
      - variable: region
        type: choice
        default: eu-central-1
        choices: [eu-central-1, us-east-1]
      - variable: instance_type
        type: choice
        choices:
          - value: t3.small
          - value: m7g.large
            when: region == "eu-central-1"
  - title: VMware
    when: platform == "vmware"
    questions:
      - variable: datastore
        required: true
      - variable: cpus
        type: integer
        default: 2
        min: 1
        max: 16
  - title: Access
    questions:
      - variable: admin_password
        label: Password of the admin user
        type: password
        min: 12
`;

const emptyCheck: SurveyCheck = { state: "empty", data: null, survey: null, problems: [] };
const checking: SurveyCheck = { ...emptyCheck, state: "checking" };

/** Checks the current text: syntax here, the rest by the API (debounced). */
export function useSurveyCheck(text: string): SurveyCheck {
  const [checked, setChecked] = useState<{ text: string; check: SurveyCheck }>();
  useEffect(() => {
    if (!text.trim()) return;
    const setCheck = (check: SurveyCheck) => setChecked({ text, check });
    const yaml = parseSurveyYaml(text);
    if (yaml.error) {
      setCheck({ state: "invalid", data: null, survey: null, problems: [yaml.error] });
      return;
    }
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      api
        .post<{ survey: Survey | null; problems: SurveyProblem[] }>(
          "/surveys/check",
          { survey: yaml.data },
          ctl.signal,
        )
        .then((r) => {
          if (!ctl.signal.aborted)
            setCheck({
              state: r.survey ? "ok" : "invalid",
              data: yaml.data,
              survey: r.survey,
              problems: r.problems
                .map((p) => ({
                  line: yaml.lineOf(p.path),
                  message: p.path ? `${p.path}: ${p.message}` : p.message,
                }))
                .sort((a, b) => a.line - b.line),
            });
        })
        .catch((e: unknown) => {
          if (!ctl.signal.aborted)
            setCheck({
              state: "invalid",
              data: null,
              survey: null,
              problems: [{ line: 1, message: String(e) }],
            });
        });
    }, 400);
    return () => {
      clearTimeout(timer);
      ctl.abort();
    };
  }, [text]);
  return !text.trim() ? emptyCheck : checked?.text === text ? checked.check : checking;
}

export function SurveyField({
  id,
  value,
  onChange,
  check,
}: {
  id: string;
  value: string;
  onChange: (v: string) => void;
  check: SurveyCheck;
}) {
  return (
    <TextArea
      id={id}
      value={value}
      onChange={(_e, v) => onChange(v)}
      className="glodrik-mono"
      rows={18}
      resizeOrientation="vertical"
      validated={check.state === "invalid" ? "error" : "default"}
      spellCheck={false}
    />
  );
}

export function SurveyFeedback({ check }: { check: SurveyCheck }) {
  if (check.state === "ok") return null;
  return (
    <FormHelperText>
      <HelperText>
        {check.state === "invalid" ? (
          check.problems.slice(0, 8).map((p, i) => (
            <HelperTextItem key={i} variant="error">
              Line {p.line}: {p.message}
            </HelperTextItem>
          ))
        ) : (
          <HelperTextItem>
            {check.state === "empty"
              ? "Questions asked at launch; their answers become extra variables."
              : "Checking…"}
          </HelperTextItem>
        )}
        {check.problems.length > 8 && (
          <HelperTextItem variant="error">and {check.problems.length - 8} more</HelperTextItem>
        )}
      </HelperText>
    </FormHelperText>
  );
}
