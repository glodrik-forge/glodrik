# Contributing to Glodrik

Thank you for wanting to improve Glodrik.

## Contributor License Agreement

Glodrik is licensed under the AGPL-3.0-or-later ([`LICENSE`](LICENSE)). Before a contribution can be merged, its
authors sign the [Glodrik Contributor License Agreement](https://github.com/glodrik-forge/cla/blob/main/CLA.md)
(CLA) with the copyright holder, René Koch. It lets the project offer Glodrik under other terms as well (a commercial
license, a later license version) while every contribution stays available under the AGPL.

You sign once, for all Glodrik projects, in your first pull request: the check named **CLA** comments on it, and you
post the sentence it gives. Details: [glodrik-forge/cla](https://github.com/glodrik-forge/cla).

## Changes

<!-- REUSE-IgnoreStart -->
- New source files start with the license lines the others have:
  `SPDX-FileCopyrightText: 2026 René Koch` (or your name, for a file you wrote) and
  `SPDX-License-Identifier: AGPL-3.0-or-later`.
<!-- REUSE-IgnoreEnd -->
- A change in behaviour comes with its tests and docs. The rules for changes, and how to check them, are in
  [`AGENTS.md`](AGENTS.md) and in the `AGENTS.md` of the folder you change.
- Each pull request adds a short note for the release notes: a file in `changelogs/fragments/`, such as
  `changelogs/fragments/my-change.yml`. The headings to choose from are in `changelogs/config.yaml`.
- Python packages are pinned in `requirements*.txt`. To change one, edit `pyproject.toml` (or the `.in` file) and run
  the command (`pip-compile` or `uv`) named at the top of the file.
