// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** The template as the form would save it, for the preview of its launch: what the form doesn't set (the survey) is
 * the saved template's; a new one has none. */

import type { Template, TemplateInput } from "./api";

const NEW: Omit<Template, keyof TemplateInput> & Pick<Template, "survey" | "survey_source"> = {
  id: "",
  built_in: null,
  folder_path: [],
  effective_execution_environment_id: null,
  execution_environment_from: null,
  ee_image: null,
  survey: null,
  survey_source: null,
  survey_enabled: true,
  survey_password_defaults: [],
  webhook_secret_count: 0,
  host_request_auth: "token",
  host_request_ca_id: null,
  host_request_match: [],
  host_request_reported_address: false,
  last_job: null,
  access: [],
};

/** environmentId: what it would run in, its own or the default. */
export function templateDraft(
  input: Omit<TemplateInput, "survey" | "survey_source">,
  environmentId: string | null,
  saved?: Template,
): Template {
  return {
    ...NEW,
    ...saved,
    ...input,
    effective_execution_environment_id: environmentId,
  };
}
