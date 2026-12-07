// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Decorative artwork and the automation symbols connected to its anvil. */
export function ForgeArt() {
  return (
    <div className="forge-art" aria-hidden="true">
      {/* Keep the connector endpoints in the image's coordinates as the artwork scales and crops. */}
      <svg viewBox="0 0 1200 800" preserveAspectRatio="xMidYMid slice" aria-hidden="true">
        <image href="/forge-anvil.webp" width="1200" height="800" />
        <path
          d="M765 290l40-39h150l29-30h54M710 398h230l39-64h59M940 398l39 44h59"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.6"
          strokeLinejoin="round"
        />
        <g
          transform="translate(657.3 168) scale(1.35)"
          fill="none"
          stroke="currentColor"
          strokeWidth="1.2"
        >
          <rect x="282" y="16" width="49" height="46" rx="8" />
          <rect x="282" y="100" width="49" height="46" rx="8" />
          <rect x="282" y="180" width="49" height="46" rx="8" />
          <g strokeWidth="2">
            <path d="m295 32 8 7-8 7m11 0h12" />
            <circle cx="306.5" cy="123" r="5" />
            <path d="m302 109 2 3h5l2-3 5 3-1 4 2 4 4 1v5l-4 1-2 4 1 4-5 3-2-3h-5l-2 3-5-3 1-4-2-4-4-1v-5l4-1 2-4-1-4z" />
            <path d="m291 198 15.5-8 15.5 8-15.5 8zm0 6 15.5 8 15.5-8m-31 6 15.5 8 15.5-8" />
          </g>
        </g>
        <g fill="currentColor">
          <circle cx="880" cy="251" r="4" />
          <circle cx="1009" cy="221" r="4" />
          <circle cx="890" cy="398" r="4" />
          <circle cx="1009" cy="334" r="4" />
          <circle cx="1009" cy="442" r="4" />
        </g>
      </svg>
    </div>
  );
}
