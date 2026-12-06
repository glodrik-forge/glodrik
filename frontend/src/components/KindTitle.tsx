// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A details page's name with its kind's icon in the kind's colour (kindIcons.ts), the same on every details page.
 * A job's page passes its run's icon (runIcon: a sync has the sync icon). */

import { Title } from "@patternfly/react-core";
import type { ReactNode } from "react";
import { type IconKind, KIND_ICONS, KIND_TONES, type KindTone, toneClass } from "../kindIcons";

export function KindTitle({
  kind,
  icon,
  image,
  children,
}: {
  kind: IconKind;
  icon?: { Icon: (typeof KIND_ICONS)[IconKind]; tone: KindTone };
  /** A picture in the icon's place: a Library namespace's icon. */
  image?: string;
  children: ReactNode;
}) {
  const { Icon, tone } = icon ?? { Icon: KIND_ICONS[kind], tone: KIND_TONES[kind] };
  return (
    <Title headingLevel="h1">
      {image ? (
        <img src={image} alt="" className="glodrik-kind-title-icon glodrik-ns-avatar" />
      ) : (
        <Icon className={`glodrik-kind-title-icon ${toneClass(tone)}`} aria-hidden />
      )}
      {children}
    </Title>
  );
}
