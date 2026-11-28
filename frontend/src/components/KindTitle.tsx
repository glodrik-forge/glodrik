/** A details page's name with its kind's icon in the kind's colour (kindIcons.ts), the same on every details page. */
import type { ReactNode } from "react";
import { Title } from "@patternfly/react-core";
import { KIND_ICONS, KIND_TONES, toneClass, type IconKind } from "../kindIcons";

export function KindTitle({ kind, children }: { kind: IconKind; children: ReactNode }) {
  const Icon = KIND_ICONS[kind];
  return (
    <Title headingLevel="h1">
      <Icon className={`glodrik-kind-title-icon ${toneClass(KIND_TONES[kind])}`} aria-hidden />{children}
    </Title>
  );
}
