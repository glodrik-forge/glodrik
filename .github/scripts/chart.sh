#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Packages the Helm chart (install/helm/glodrik) of the checked-out release and publishes it, for the release
# workflow. In git the chart is 0.0.0 with the images' latest; its package gets the release's version (as SemVer,
# release.py chart) and the release's images. Beside the package, glodrik-helm-images-VERSION.txt lists every image
# the packaged chart uses, to mirror them for offline installations.
#   chart.sh VERSION DIR        lints and packages it into DIR, which must not exist
#   chart.sh VERSION DIR push   and pushes it to oci://REGISTRY/charts
# HELM_IMAGE: Helm's image. REGISTRY: such as ghcr.io/glodrik-forge; the push uses podman's login to it.
set -euo pipefail

version=$1 dir=$2
chart=$(python3 .github/scripts/release.py chart "$version")
mkdir "$dir"
cp -r install/helm/glodrik "$dir/glodrik"

podman_helm() {
  podman run --rm --userns keep-id:uid=65532,gid=65532 -v "$dir:/work:Z" -w /work "$@"
}

podman_helm "$HELM_IMAGE" lint glodrik --strict --set url=https://glodrik.example.com
podman_helm "$HELM_IMAGE" package glodrik --version "$chart" --app-version "$version"

# The containers' images and the two the workers start pods with (the broker, the management EE).
podman_helm "$HELM_IMAGE" template glodrik "glodrik-$chart.tgz" --set url=https://glodrik.example.com \
  | sed -nE 's/^ *image: *([^ ]+)$/\1/p; s/.*name: GLODRIK_(BROKER_IMAGE|MANAGEMENT_EE), value: "?([^ "}]+).*/\2/p' \
  | sort -u > "$dir/glodrik-helm-images-$version.txt"
grep -q /glodrik-broker: "$dir/glodrik-helm-images-$version.txt"

if [ "${3:-}" = push ]; then
  # podman's login (podman login ghcr.io) is in the format Helm reads.
  auth=${REGISTRY_AUTH_FILE:-${XDG_RUNTIME_DIR:-/run/user/$(id -u)}/containers/auth.json}
  podman_helm -v "$auth:/auth.json:ro,z" -e HELM_REGISTRY_CONFIG=/auth.json "$HELM_IMAGE" \
    push "glodrik-$chart.tgz" "oci://$REGISTRY/charts"
fi
