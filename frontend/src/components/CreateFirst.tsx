// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
import { EmptyStateBody } from "@patternfly/react-core";

/** What an empty list says to who may create something; the button for it is at the list's top right. */
export function CreateFirst({ what }: { what: string }) {
  return <EmptyStateBody>Create your first {what} and start automating…</EmptyStateBody>;
}
