// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Survey editor of a saved template. */

import {
  Alert,
  Button,
  Form,
  FormGroup,
  PageSection,
  ToggleGroup,
  ToggleGroupItem,
} from "@patternfly/react-core";
import { useState } from "react";
import { useNavigate, useParams } from "react-router";
import { stringify } from "yaml";
import { api, can, type Template } from "../api";
import { useBreadcrumb } from "../breadcrumb";
import { ErrorPage } from "../components/ErrorPage";
import { Section } from "../components/FormCard";
import { KindTitle } from "../components/KindTitle";
import { type PasswordDefaults, SurveyEditorVisual } from "../components/SurveyEditorVisual";
import { EXAMPLE, SurveyFeedback, SurveyField, useSurveyCheck } from "../components/SurveyField";
import { LaunchWizard } from "../components/SurveyWizard";
import { useLoad } from "../components/useLoad";
import { failedLoad } from "../errorPages";
import type { Survey } from "../survey";

type SurveyDraft = {
  payload: { survey: unknown; survey_source: string | null };
  survey: Survey | null;
};

function templateSurveySource(template: Template | undefined) {
  return template?.survey_source ?? (template?.survey ? stringify(template.survey) : "");
}

export function TemplateSurveyEditPage() {
  const { id } = useParams();
  const navigate = useNavigate();
  const template = useLoad((signal) => api.get<Template>(`/templates/${id}`, signal), [id]);
  const current = template.data?.id === id?.toLowerCase() ? template.data : undefined;
  const back = `/templates/${id}?tab=survey`;
  useBreadcrumb([{ label: current?.name ?? "…", to: back }, { label: "Edit survey" }]);
  const failed = failedLoad(template);
  if (failed) return <ErrorPage {...failed} />;
  if (!current) {
    return (
      <PageSection>
        {template.error ? <Alert variant="danger" isInline title={template.error} /> : "Loading…"}
      </PageSection>
    );
  }
  if (!can(current, "edit")) return <ErrorPage code="403" />;
  return <TemplateSurveyEditor key={current.id} t={current} onDone={() => navigate(back)} />;
}

function TemplateSurveyEditor({ t, onDone }: { t: Template; onDone: () => void }) {
  const [changes, setChanges] = useState<Record<string, string | null>>({});
  const passwordDefaults: PasswordDefaults = {
    set: t.survey_password_defaults,
    changes,
    onChange: (variable, value) =>
      setChanges((c) => {
        const { [variable]: _, ...rest } = c;
        return value === undefined ? rest : { ...rest, [variable]: value };
      }),
  };
  return (
    <SurveyEditor
      template={t}
      source={templateSurveySource(t)}
      submitLabel="Save changes"
      passwordDefaults={passwordDefaults}
      onCancel={onDone}
      onSubmit={async ({ payload }) => {
        const saved = await api.patch<Template>(`/templates/${t.id}`, payload);
        // Only for password questions the saved survey still has: a removed one's default is gone with it.
        const asked = new Set(
          (saved.survey?.pages ?? [])
            .flatMap((page) => page.questions)
            .filter((q) => q.type === "password")
            .map((q) => q.variable),
        );
        const defaults = Object.fromEntries(Object.entries(changes).filter(([v]) => asked.has(v)));
        if (Object.keys(defaults).length) {
          await api.patch(`/templates/${t.id}/survey/password-defaults`, { defaults });
        }
        onDone();
      }}
    />
  );
}

function SurveyEditor({
  template,
  source,
  onSubmit,
  onCancel,
  submitLabel,
  passwordDefaults,
}: {
  template: Template;
  source: string;
  passwordDefaults: PasswordDefaults;
  onSubmit: (draft: SurveyDraft) => void | Promise<void>;
  onCancel: () => void;
  submitLabel: string;
}) {
  const [text, setText] = useState(source);
  const [view, setView] = useState<"visual" | "yaml">("visual");
  const [preview, setPreview] = useState(false);
  const check = useSurveyCheck(text);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const valid = check.state === "ok" || check.state === "empty";

  async function save(event: React.FormEvent) {
    event.preventDefault();
    if (busy || !valid) return;
    setBusy(true);
    setError(null);
    try {
      await onSubmit({
        survey: check.survey,
        payload: { survey: check.data, survey_source: check.survey ? text : null },
      });
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
      setBusy(false);
    }
  }

  return (
    <>
      <PageSection className="glodrik-form-page-head">
        <KindTitle kind="template">Edit survey</KindTitle>
      </PageSection>
      <PageSection isFilled hasBodyWrapper={false} className="glodrik-survey-editor-page">
        <Form onSubmit={save} className="glodrik-form-main glodrik-form-full">
          {error && <Alert variant="danger" isInline title={error} />}
          <div className="glodrik-survey-editor-toolbar">
            <ToggleGroup aria-label="Editor mode" isCompact>
              <ToggleGroupItem
                text="Visual"
                isSelected={view === "visual"}
                onChange={() => setView("visual")}
              />
              <ToggleGroupItem
                text="YAML"
                isSelected={view === "yaml"}
                onChange={() => setView("yaml")}
              />
            </ToggleGroup>
            {!text.trim() ? (
              <Button variant="secondary" size="sm" onClick={() => setText(EXAMPLE)}>
                Insert an example
              </Button>
            ) : (
              <Button
                variant="secondary"
                size="sm"
                isDisabled={check.state !== "ok"}
                onClick={() => setPreview(true)}
              >
                Preview launch
              </Button>
            )}
          </div>
          <div className="glodrik-survey-editor-workspace">
            {view === "visual" ? (
              <SurveyEditorVisual
                source={text}
                onChange={setText}
                passwordDefaults={passwordDefaults}
              />
            ) : (
              <Section title="Questions at launch">
                <FormGroup label="Survey YAML" fieldId="t-survey">
                  <SurveyField id="t-survey" value={text} onChange={setText} check={check} />
                </FormGroup>
              </Section>
            )}
          </div>
          {check.state !== "ok" && (
            <div className="glodrik-survey-editor-feedback">
              <SurveyFeedback check={check} />
            </div>
          )}
          <div className="glodrik-form-actions">
            <Button variant="secondary" onClick={onCancel} isDisabled={busy}>
              Cancel
            </Button>
            <Button type="submit" isLoading={busy} isDisabled={busy || !valid}>
              {submitLabel}
            </Button>
          </div>
        </Form>
      </PageSection>
      {preview && check.survey && (
        <LaunchWizard
          template={{ ...template, survey: check.survey, survey_enabled: true }}
          onClose={() => setPreview(false)}
        />
      )}
    </>
  );
}
