// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A credential shown anywhere: its type's icon (kindIcons.ts credentialIcon) in the infrastructure tone, as a link
// to its page, or as a menu's option. One icon per type, the same everywhere.
import { credentialIcon, KIND_TONES, toneClass } from "../kindIcons";
import { KindLink } from "./DetailCard";
import type { MenuOption } from "./FormCard";

type Shown = { id: string; name: string; kind: string };

export function CredentialIcon({ kind }: { kind: string | null | undefined }) {
  const Icon = credentialIcon(kind);
  return <Icon className={toneClass(KIND_TONES.credential)} aria-hidden />;
}

/** A link to a credential's page with its type's icon (KindLink). */
export function CredentialLink({ c, children }: { c: Shown; children?: React.ReactNode }) {
  return (
    <KindLink kind="credential" icon={credentialIcon(c.kind)} to={`/credentials/${c.id}`}>
      {children ?? c.name}
    </KindLink>
  );
}

/** A credential as a menu's option (MenuSelect, PickList's): its label, with its type's icon. */
/** unavailable: why it can't be chosen here (greyed out, MenuOption). */
export function credentialOption(
  c: Shown,
  label: string = c.name,
  unavailable?: string,
  badge?: string,
): MenuOption {
  return { value: c.id, label, icon: <CredentialIcon kind={c.kind} />, unavailable, badge };
}
