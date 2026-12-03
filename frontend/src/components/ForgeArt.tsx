// SPDX-FileCopyrightText: 2026 René Koch
// SPDX-License-Identifier: AGPL-3.0-or-later
/** Decorative artwork and the automation symbols connected to its anvil. */
export function ForgeArt() {
  return (
    <div className="forge-art" aria-hidden="true">
      <img src="/forge-anvil.webp" alt="" width="1200" height="800" />
      <svg viewBox="0 0 340 250" aria-hidden="true">
        <g fill="none" stroke="currentColor" strokeWidth="1.2" strokeLinejoin="round">
          <path d="M0 98h41l34-31h112l25-28h70M42 166h111l33-43h96M153 166l33 37h96" />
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
          <circle cx="120" cy="67" r="3" />
          <circle cx="240" cy="39" r="3" />
          <circle cx="124" cy="166" r="3" />
          <circle cx="235" cy="123" r="3" />
          <circle cx="235" cy="203" r="3" />
        </g>
      </svg>
    </div>
  );
}
