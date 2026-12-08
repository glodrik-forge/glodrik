// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
// A Library namespace's icon (uploaded, or copied by a sync from galaxy.ansible.com), on its namespace's and its
// collections' and roles' rows and pages; the kind's icon where it has none.

import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";

/** The icon's URL; sha (its SHA-256) makes a new icon a new URL, so browsers may cache each for long. */
export const avatarUrl = (namespaceId: string, sha: string) =>
  `/api/namespaces/${namespaceId}/avatar?v=${sha}`;

export function NamespaceAvatar({
  namespaceId,
  sha,
  kind,
  className,
}: {
  namespaceId: string;
  sha: string | null | undefined;
  /** Whose icon shows without one. */
  kind: "namespace" | "collection" | "role";
  className?: string;
}) {
  if (sha) {
    return (
      <img
        src={avatarUrl(namespaceId, sha)}
        alt=""
        className={`glodrik-ns-avatar ${className ?? ""}`}
        loading="lazy"
      />
    );
  }
  const Icon = KIND_ICONS[kind];
  return <Icon className={`${toneClass(KIND_TONES[kind])} ${className ?? ""}`} aria-hidden />;
}
