// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Variables as a card of their own, as YAML (encrypted values as !vault, as Ansible writes them, one format as
 * everywhere variables show), with a copy button. An inventory's group_vars/all and the layers it's made of
 * (InventoryTabs.tsx, VariablesTab), as NetBox shows a device's config contexts. */
import { CodeBlock, CodeBlockCode } from "@patternfly/react-core";
import { CopyButton } from "./CopyButton";
import { Card } from "./DetailCard";
import { plainVars, varsText } from "./VarsField";

export function VarsBlock({
  title,
  subtitle,
  vars,
  empty = "None",
}: {
  title: string;
  subtitle?: React.ReactNode;
  vars: Record<string, unknown>;
  empty?: string;
}) {
  const text = varsText(plainVars(vars)).trimEnd();
  return (
    <Card
      title={title}
      subtitle={subtitle}
      action={text && <CopyButton text={text} label={title} />}
      after={
        text ? (
          <CodeBlock>
            <CodeBlockCode>{text}</CodeBlockCode>
          </CodeBlock>
        ) : (
          <span className="glodrik-muted">{empty}</span>
        )
      }
    />
  );
}
