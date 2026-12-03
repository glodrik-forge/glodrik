// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** A Details tab's counts as tiles (app.css .glodrik-tiles, as the Content tab's), each with its kind's icon:
 * what an organization or a team holds (organization.ts countTiles). onOpen: where a tile leads; without it the
 * tiles only count. */
import { KIND_ICONS, KIND_TONES, toneClass } from "../kindIcons";
import type { CountTile } from "../organization";

export function CountTiles({
  label,
  tiles,
  onOpen,
}: {
  label: string;
  tiles: (CountTile & { count: number })[];
  onOpen?: (t: CountTile) => void;
}) {
  return (
    <section className="glodrik-panel glodrik-tiles" aria-label={label}>
      {tiles.map((t) => {
        const Icon = KIND_ICONS[t.kind];
        const body = (
          <>
            <Icon className={toneClass(KIND_TONES[t.kind])} aria-hidden />
            <span className="glodrik-tile-count">{t.count}</span>
            <span>{t.label}</span>
          </>
        );
        return onOpen ? (
          <button
            key={t.key}
            type="button"
            className="glodrik-tile"
            aria-label={`${t.label}: ${t.count}`}
            onClick={() => onOpen(t)}
          >
            {body}
          </button>
        ) : (
          <div
            key={t.key}
            className="glodrik-tile"
            role="img"
            aria-label={`${t.label}: ${t.count}`}
          >
            {body}
          </div>
        );
      })}
    </section>
  );
}
