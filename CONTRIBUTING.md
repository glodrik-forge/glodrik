# Contributing to Glodrik

Thank you for wanting to improve Glodrik.

## Contributor License Agreement

Glodrik is licensed under the AGPL-3.0-or-later ([`LICENSE`](LICENSE)); the `glodrik.report` collection under the
GPL-3.0-or-later. Before a contribution can be merged, its author signs a Contributor License Agreement (CLA) with
the copyright holder, René Koch. It lets the project offer Glodrik under other terms as well (a commercial license, a
later license version) while every contribution stays available under the AGPL. Pull requests are checked for a
signed CLA; the first one asks for it.

## Changes

- New source files start with the license lines the others have:
  `SPDX-FileCopyrightText: 2026 René Koch` (or your name, for a file you wrote) and
  `SPDX-License-Identifier: AGPL-3.0-or-later` (`GPL-3.0-or-later` in `collection/`).
- A change in behaviour comes with its tests and docs. The UI's rules are in [`frontend/AGENTS.md`](frontend/AGENTS.md);
  each component's README says how to run its tests.
