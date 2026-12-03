# Contributing to Glodrik

Thank you for wanting to improve Glodrik.

## Contributor License Agreement

Glodrik is licensed under the AGPL-3.0-or-later ([`LICENSE`](LICENSE)); the `glodrik.report` collection under the
GPL-3.0-or-later. Before a contribution can be merged, its author signs a Contributor License Agreement (CLA) with
the copyright holder, René Koch. It lets the project offer Glodrik under other terms as well (a commercial license, a
later license version) while every contribution stays available under the AGPL. Pull requests are checked for a
signed CLA; the first one asks for it.

## Changes

<!-- REUSE-IgnoreStart -->
- New source files start with the license lines the others have:
  `SPDX-FileCopyrightText: 2026 René Koch` (or your name, for a file you wrote) and
  `SPDX-License-Identifier: AGPL-3.0-or-later` (`GPL-3.0-or-later` in `collection/`).
<!-- REUSE-IgnoreEnd -->
- A change in behaviour comes with its tests and docs. The UI's rules are in [`frontend/AGENTS.md`](frontend/AGENTS.md);
  each component's README says how to run its tests.
- Each pull request adds a short note for the release notes: a file in `changelogs/fragments/`, such as
  `changelogs/fragments/my-change.yml`. The headings to choose from are in `changelogs/config.yaml`.
- Python packages are pinned in `requirements*.txt`. To change one, edit `pyproject.toml` (or the `.in` file) and run
  the `pip-compile` command named at the top of the file.
