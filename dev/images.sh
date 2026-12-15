#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds Glodrik's images from this checkout under the names the installer uses, to try changes on an installation.
#
#   dev/images.sh [NAME...]    NAME: api, worker, frontend, broker, gateway, management-ee, debug (default: all)
#
# REGISTRY: as glodrik_image_ghcr_registry in the installer's inventory (default ghcr.io/glodrik-forge).
set -euo pipefail
cd "$(dirname "$0")/.."

registry=${REGISTRY:-ghcr.io/glodrik-forge}
names=("$@")
if [[ ${#names[@]} -eq 0 ]]; then
  names=(api worker frontend broker gateway management-ee debug)
fi

for name in "${names[@]}"; do
  image=$registry/glodrik-$name:latest
  case $name in
    api | worker) podman build -t "$image" -f "$name/Containerfile" . ;;
    frontend | broker | gateway | management-ee | debug) podman build -t "$image" "$name" ;;
    *) echo "images.sh: unknown image $name" >&2 && exit 2 ;;
  esac
done

# The worker runs jobs with its own podman, so it gets its images from here too.
for name in "${names[@]}"; do
  if [[ $name != broker && $name != management-ee ]] || ! podman container exists glodrik-worker; then
    continue
  fi
  if ! podman exec glodrik-worker podman --version >/dev/null 2>&1; then
    echo "glodrik-worker has no podman of its own yet: run the playbook, then dev/images.sh broker management-ee"
    break
  fi
  podman save "$registry/glodrik-$name:latest" | podman exec -i glodrik-worker podman load
done
