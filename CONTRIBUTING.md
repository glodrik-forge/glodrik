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

## Releases

Maintainers start the workflow **Release** on GitHub (Actions) with `RELEASE_VERSION`, such as `0.1.0`. Everything else
is automatic: the version files, the changelog, the commit "Released version 0.1.0", the git tag, the images in
`ghcr.io/glodrik-forge` and the GitHub release. It needs a green `ci-ok` on `main`.

Each build of the images has a number of its own, as a tag of the images and a git tag: `0.1.0-1`, `0.1.0-2` and so on.
`0.1.0`, `0.1`, `0` and `latest` always point to the newest build. Every Monday, or when the workflow is started without
`RELEASE_VERSION`, the latest release is built again from the same source, with the base images' security updates.

Pre-releases work the same, with versions such as `0.1.0rc1` (or `a1`, `b1`). GitHub marks them as pre-releases; their
images are `0.1.0rc1-1` and `0.1.0rc1`. They never move `0.1.0`, `0.1` or `0`, but `latest` is the newest of all.
The final release's changelog includes its pre-releases' changes.
