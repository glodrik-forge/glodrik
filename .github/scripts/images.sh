#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# The images the system and upgrade tests run, all at once: each one the cache restored (DIR/NAME.tar.zst) is loaded, each
# other one built and saved there for the cache to keep.
#
#   images.sh DIR NAME...    NAME: management-ee, broker, api, worker, frontend or debug
set -euo pipefail

dir=$1
shift
mkdir -p "$dir"
logs=$(mktemp -d)

tag() {
  case $1 in
    management-ee) echo localhost/glodrik-management-ee:test ;;
    broker) echo localhost/glodrik-broker:latest ;;
    api | worker) echo "localhost/glodrik-$1:test" ;;
    frontend) echo localhost/glodrik-frontend:latest ;;
    debug) echo localhost/glodrik-debug:test ;;
    *) echo "images.sh: unknown image $1" >&2 && exit 2 ;;
  esac
}

one() {
  local name=$1 file="$dir/$1.tar.zst" image start=$SECONDS
  image=$(tag "$name")
  if [[ -f $file ]]; then
    zstd -dc "$file" | podman load -q
    echo "$name: loaded from the cache in $((SECONDS - start)) s"
    return
  fi
  case $name in
    api | worker | management-ee) podman build -q -t "$image" -f "$name/Containerfile" . ;;
    broker) podman build -q -t "$image" broker ;;
    *) podman build -q -t "$image" "$name" ;;
  esac
  podman save "$image" | zstd -q -T0 -3 -o "$file"
  echo "$name: built in $((SECONDS - start)) s"
}

names=("$@")
pids=()
for name in "${names[@]}"; do
  tag "$name" >/dev/null
  one "$name" >"$logs/$name" 2>&1 &
  pids+=("$!")
done
failed=0
for i in "${!pids[@]}"; do
  name=${names[$i]}
  if wait "${pids[$i]}"; then
    tail -n 1 "$logs/$name"
  else
    echo "::error::$name: the build failed"
    cat "$logs/$name"
    failed=1
  fi
done
exit "$failed"
