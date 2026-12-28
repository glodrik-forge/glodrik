#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Builds Glodrik's images from the checked-out release and publishes them, for the release workflow.
#   publish.sh build VERSION           builds and tries every image
#   publish.sh push VERSION BUILD      pushes them as BUILD (0.1.0-3)
#   publish.sh move VERSION BUILD      points the tags that move with it to BUILD (release.py tags)
# REGISTRY: such as ghcr.io/glodrik-forge. REPOSITORY_URL: the source's address. REVISION: the release's commit.
set -euo pipefail

IMAGES=(api worker broker frontend gateway management-ee debug)
command=$1 version=$2

build_one() {
  local name=$1 image=localhost/glodrik-$1
  case $name in
    api | worker | management-ee)
      podman build --pull=always -t "$image:base" --build-arg "GLODRIK_VERSION=$version" -f "$name/Containerfile" .
      ;;
    *) podman build --pull=always -t "$image:base" "$name" ;;
  esac
  # Every image has Glodrik's license and says where it's from.
  podman build --pull=never -t "$image:release" \
    --label "org.opencontainers.image.title=glodrik-$name" \
    --label "org.opencontainers.image.version=$version" \
    --label "org.opencontainers.image.revision=$REVISION" \
    --label "org.opencontainers.image.source=$REPOSITORY_URL" \
    --label "org.opencontainers.image.licenses=AGPL-3.0-or-later" \
    --build-arg "IMAGE=$image:base" --build-arg "NAME=glodrik-$name" -f - . <<'EOF'
ARG IMAGE
FROM ${IMAGE}
ARG NAME
COPY LICENSE /usr/share/licenses/${NAME}/LICENSE
EOF
}

try() {
  echo "trying $1"
  podman run --rm --network none "${@:2}" > /dev/null
}

case $command in
  build)
    for name in "${IMAGES[@]}"; do
      build_one "$name"
    done
    # Each starts and has what it needs.
    i=localhost/glodrik
    test "$(podman run --rm --network none "$i-api:release" python3.15 -c \
      'import glodrik_api.app, importlib.metadata as m; print(m.version("glodrik-api"))')" = "$version"
    test "$(podman run --rm --network none "$i-worker:release" python3.15 -c \
      'import glodrik_worker.serve, importlib.metadata as m; print(m.version("glodrik-worker"))')" = "$version"
    try worker "$i-worker:release" podman --version
    try broker --entrypoint python3 "$i-broker:release" -c 'import glodrik_broker.__main__, glodrik_broker.winrm, gssapi, krb5'
    try broker --entrypoint ssh "$i-broker:release" -V
    try frontend --entrypoint python3.15 "$i-frontend:release" -c \
      'import subprocess; subprocess.run(["nginx", "-v"], check=True); open("/usr/share/nginx/html/index.html")'
    try gateway --entrypoint /usr/sbin/sshd "$i-gateway:release" -V
    try debug "$i-debug:release" sh -c 'ps --version && ss --version && strace -V && tcpdump --version && psql --version'
    try management-ee "$i-management-ee:release" ansible-playbook --version
    try management-ee "$i-management-ee:release" git lfs version
    test "$(podman run --rm --network none "$i-management-ee:release" cat /usr/share/glodrik/installer/VERSION)" = "$version"
    ;;
  push)
    for name in "${IMAGES[@]}"; do
      podman push "localhost/glodrik-$name:release" "docker://$REGISTRY/glodrik-$name:$3"
    done
    ;;
  move)
    tags=$(python3 .github/scripts/release.py tags "$version")
    for name in "${IMAGES[@]}"; do
      for tag in $tags; do
        skopeo copy "docker://$REGISTRY/glodrik-$name:$3" "docker://$REGISTRY/glodrik-$name:$tag"
      done
    done
    ;;
  *)
    echo "unknown command $command" >&2
    exit 2
    ;;
esac
