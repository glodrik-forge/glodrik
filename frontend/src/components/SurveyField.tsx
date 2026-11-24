/** A template's survey in its form (docs: design/surveys.md): YAML, checked by the API as it's typed (POST
 * /surveys/check, the one place that knows the rules), the problems by line in the field's helper text like
 * VarsField's, and a preview in the launch wizard. Empty: no survey. */
import { useEffect, useState } from "react";
import { Button, FormHelperText, HelperText, HelperTextItem, TextArea } from "@patternfly/react-core";
import { api } from "../api";
import { parseSurveyYaml, type Survey, type SurveyProblem } from "../survey";
import { SurveyWizard } from "./SurveyWizard";

export interface SurveyCheck {
  /** checking: the API hasn't answered for this text yet. */
  state: "empty" | "checking" | "ok" | "invalid";
  /** What's saved: the YAML as JSON (for the API) and the API's normal form (for the preview). */
  data: unknown; survey: Survey | null;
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

/** Checks the text as the form shows it: syntax here, the rest by the API (debounced). */
export function useSurveyCheck(text: string): SurveyCheck {
  const [check, setCheck] = useState<SurveyCheck>(() => ({ state: text.trim() ? "checking" : "empty", data: null, survey: null, problems: [] }));
  useEffect(() => {
    if (!text.trim()) { setCheck({ state: "empty", data: null, survey: null, problems: [] }); return; }
    const yaml = parseSurveyYaml(text);
    if (yaml.error) { setCheck({ state: "invalid", data: null, survey: null, problems: [yaml.error] }); return; }
    setCheck((c) => ({ ...c, state: "checking" }));
    const ctl = new AbortController();
    const timer = setTimeout(() => {
      api.post<{ survey: Survey | null; problems: SurveyProblem[] }>("/surveys/check", { survey: yaml.data }, ctl.signal)
        .then((r) => setCheck({
          state: r.survey ? "ok" : "invalid", data: yaml.data, survey: r.survey,
          problems: r.problems.map((p) => ({ line: yaml.lineOf(p.path), message: p.path ? `${p.path}: ${p.message}` : p.message }))
            .sort((a, b) => a.line - b.line),
        }))
        .catch((e: unknown) => {
          if (!ctl.signal.aborted) setCheck({ state: "invalid", data: null, survey: null, problems: [{ line: 1, message: String(e) }] });
        });
    }, 400);
    return () => { clearTimeout(timer); ctl.abort(); };
  }, [text]);
  return check;
}

export function SurveyField({ id, value, onChange, check, name }: {
  id: string; value: string; onChange: (v: string) => void; check: SurveyCheck; name: string;
}) {
  const [preview, setPreview] = useState(false);
  const pages = check.survey?.pages.length ?? 0;
  const questions = check.survey?.pages.reduce((n, p) => n + p.questions.length, 0) ?? 0;
  return (
    <>
      <TextArea id={id} value={value} onChange={(_e, v) => onChange(v)} className="glodrik-mono" rows={value.trim() ? 18 : 3}
        resizeOrientation="vertical" validated={check.state === "invalid" ? "error" : "default"} aria-label="Survey"
        placeholder="No survey: jobs start at once. Pages of questions in YAML, or insert the example below." />
      <FormHelperText>
        <HelperText>
          {check.state === "invalid" ? check.problems.slice(0, 8).map((p, i) => (
            <HelperTextItem key={i} variant="error">Line {p.line}: {p.message}</HelperTextItem>
          )) : (
            <HelperTextItem>
              {check.state === "empty" ? "Questions asked at launch; their answers become extra variables."
                : check.state === "checking" ? "Checking…"
                  : `${pages} page${pages === 1 ? "" : "s"}, ${questions} question${questions === 1 ? "" : "s"}. Answers win over the extra variables.`}
            </HelperTextItem>
          )}
          {check.problems.length > 8 && <HelperTextItem variant="error">and {check.problems.length - 8} more</HelperTextItem>}
        </HelperText>
      </FormHelperText>
      <div className="glodrik-field-actions">
        {!value.trim()
          ? <Button variant="link" isInline onClick={() => onChange(EXAMPLE)}>Insert an example</Button>
          : <Button variant="secondary" size="sm" isDisabled={check.state !== "ok"} onClick={() => setPreview(true)}>Preview</Button>}
      </div>
      {preview && check.survey && <SurveyWizard survey={check.survey} title={name || "New template"} onClose={() => setPreview(false)} />}
    </>
  );
}
