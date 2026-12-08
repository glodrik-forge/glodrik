#!/bin/bash
# SPDX-FileCopyrightText: 2026 René Koch
# SPDX-License-Identifier: AGPL-3.0-or-later
# Installs Glodrik for the user who runs it, with rootless podman, or updates it (README.md).
#   setup.sh [--no-pull] [NAME]
# NAME: the name or IP address users open Glodrik with, only used the first time; default: this machine's name.
# --no-pull: use the images that are already here.
# GLODRIK_ADMIN_PASSWORD: the first admin's password; without it, the script asks.
set -euo pipefail
umask 077

REGISTRY=ghcr.io/glodrik-forge
here=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
config=$HOME/.config/glodrik
quadlets=$HOME/.config/containers/systemd
services=(glodrik-postgres glodrik-valkey glodrik-api glodrik-frontend glodrik-proxy glodrik-worker)

say() { echo "==> $*"; }
die() { echo "setup.sh: $*" >&2; exit 1; }
random() { openssl rand -hex 24; }

pull=yes
if [[ ${1:-} == --no-pull ]]; then pull=no; shift; fi
[[ $# -le 1 && ${1:-} != -* ]] || die "usage: setup.sh [--no-pull] [NAME]"
name=${1:-$(uname -n)}
[[ $name =~ ^[A-Za-z0-9.-]+$ ]] || die "'$name' is not a name or IPv4 address"

[[ $(id -u) -ne 0 ]] || die "run it as the user who will run Glodrik, not as root"
for tool in podman openssl ssh-keygen curl systemctl; do
  command -v "$tool" > /dev/null || die "$tool is missing"
done
# After "sudo -iu glodrik", these aren't set.
XDG_RUNTIME_DIR=${XDG_RUNTIME_DIR:-/run/user/$(id -u)}
DBUS_SESSION_BUS_ADDRESS=${DBUS_SESSION_BUS_ADDRESS:-unix:path=$XDG_RUNTIME_DIR/bus}
export XDG_RUNTIME_DIR DBUS_SESSION_BUS_ADDRESS
systemctl --user show-environment > /dev/null 2>&1 \
  || die "systemd doesn't run for $USER; as root: loginctl enable-linger $USER"
[[ $(loginctl show-user "$USER" --property=Linger --value 2> /dev/null) == yes ]] \
  || die "Glodrik wouldn't start at boot; as root: loginctl enable-linger $USER"

if [[ $pull == yes ]]; then
  say "Pulling the images"
  for image in api worker broker frontend management-ee; do
    podman pull -q "$REGISTRY/glodrik-$image:latest" > /dev/null \
      || die "can't pull glodrik-$image; while the images are private: podman login ghcr.io"
  done
  podman pull -q quay.io/hummingbird/postgresql:18 > /dev/null
  podman pull -q quay.io/hummingbird/valkey:9 > /dev/null
  podman pull -q quay.io/hummingbird/nginx:latest > /dev/null
fi

# Podman copies an image once for each user mapping it runs with, when its first container is created. Done here, so
# that neither a service's start nor the first job has to wait for it.
say "Preparing the images (the first time, this takes a few minutes)"
prepare() { podman rm "$(podman create --userns "keep-id:uid=$2,gid=$2" "$1")" > /dev/null; }
for image in api worker broker; do
  prepare "$REGISTRY/glodrik-$image:latest" 65532
done
prepare "$REGISTRY/glodrik-management-ee:latest" 1000

mkdir -p "$config/ca" "$config/tls" "$quadlets"
chmod 700 "$config"

# The secrets belong together, so they are made in one go: secrets.env is written last.
if [[ ! -e $config/secrets.env ]]; then
  # The database's volume keeps its first password: new secrets can't open an old one.
  if podman volume exists glodrik-postgres; then
    die "there is a database (volume glodrik-postgres), but no $config/secrets.env; restore it from your backup"
  fi
  say "Creating passwords and keys in $config"
  cat > "$config/secrets.env.new" << EOF
POSTGRES_PASSWORD=$(random)
VALKEY_PASSWORD=$(random)
GLODRIK_WORKER_TOKEN=$(random)
GLODRIK_SECRET_KEY=$(openssl rand -base64 32)
GLODRIK_URL=https://$name:8443
EOF
  mv "$config/secrets.env.new" "$config/secrets.env"
fi
# shellcheck source=/dev/null
. "$config/secrets.env"
host=${GLODRIK_URL#https://}
host=${host%:*}

[[ -e $config/ca/user_ca ]] || ssh-keygen -q -t ed25519 -N '' -C glodrik-user-ca -f "$config/ca/user_ca"
if [[ ! -e $config/tls/tls.crt ]]; then
  say "Creating a self-signed certificate for $host"
  if [[ $host =~ ^[0-9.]+$ ]]; then san=IP:$host; else san=DNS:$host; fi
  openssl req -x509 -newkey ec -pkeyopt ec_paramgen_curve:P-256 -noenc -days 825 -subj "/CN=$host" \
    -addext "subjectAltName=$san" -addext "extendedKeyUsage=serverAuth" \
    -keyout "$config/tls/tls.key" -out "$config/tls/tls.crt" 2> /dev/null
fi

cat > "$config/postgres.env" << EOF
POSTGRES_USER=glodrik
POSTGRES_DB=glodrik
POSTGRES_PASSWORD=$POSTGRES_PASSWORD
EOF
cat > "$config/valkey.conf" << EOF
requirepass $VALKEY_PASSWORD
dir /data
appendonly yes
EOF
cat > "$config/api.env" << EOF
GLODRIK_DATABASE_URL=postgresql+psycopg://glodrik:$POSTGRES_PASSWORD@glodrik-postgres:5432/glodrik
GLODRIK_VALKEY_URL=redis://:$VALKEY_PASSWORD@glodrik-valkey:6379/0
GLODRIK_WORKER_TOKEN=$GLODRIK_WORKER_TOKEN
GLODRIK_SECRET_KEY=$GLODRIK_SECRET_KEY
GLODRIK_CA_KEY=/etc/glodrik/ca/user_ca
GLODRIK_MANAGEMENT_EE=$REGISTRY/glodrik-management-ee:latest
GLODRIK_URL=$GLODRIK_URL
GLODRIK_LIBRARY_DIR=/var/lib/glodrik/library
EOF
cat > "$config/worker.env" << EOF
GLODRIK_API_URL=http://glodrik-api:8000
GLODRIK_VALKEY_URL=redis://:$VALKEY_PASSWORD@glodrik-valkey:6379/0
GLODRIK_WORKER_TOKEN=$GLODRIK_WORKER_TOKEN
GLODRIK_BROKER_IMAGE=$REGISTRY/glodrik-broker:latest
GLODRIK_MANAGEMENT_EE=$REGISTRY/glodrik-management-ee:latest
EOF
cp "$here/nginx.conf" "$here/api-upstream.conf" "$config/"
cp "$here"/quadlets/* "$quadlets/"
mkdir -p "$HOME/.config/systemd/user"
cp "$here/glodrik-proxy.socket" "$HOME/.config/systemd/user/"

say "Starting the database"
systemctl --user daemon-reload
systemctl --user enable -q --now podman.socket
systemctl --user enable -q glodrik-proxy.socket
# Nothing may use the database while it is migrated. The worker first: it lets its job finish.
systemctl --user stop glodrik-worker glodrik-proxy.socket glodrik-proxy glodrik-frontend glodrik-api
# systemd doesn't notice when someone removes these with podman; a restart creates what is missing.
systemctl --user restart glodrik-network glodrik-postgres-volume glodrik-valkey-volume glodrik-library-volume
gateway=$(podman network inspect glodrik --format '{{(index .Subnets 0).Gateway}}')
echo "resolver $gateway valid=5s ipv6=off;" > "$config/resolver.conf"
# The users of the proxy, frontend and Valkey containers read these. On the host, nobody else gets into $config (0700).
chmod 755 "$config/tls"
chmod 644 "$config"/tls/tls.* "$config"/{nginx,api-upstream,resolver,valkey}.conf
systemctl --user restart glodrik-postgres glodrik-valkey

api=(podman run --rm --network glodrik --env-file "$config/api.env" "$REGISTRY/glodrik-api:latest")
say "Setting up the database"
"${api[@]}" alembic upgrade head 2>&1 | grep -v '^INFO' || [[ ${PIPESTATUS[0]} -eq 0 ]]
if [[ ! -e $config/admin-created ]]; then
  say "Creating the user admin"
  while [[ -z ${GLODRIK_ADMIN_PASSWORD:-} ]]; do
    read -rsp "Password for admin: " first && echo
    read -rsp "Again: " second && echo
    if [[ $first == "$second" ]]; then GLODRIK_ADMIN_PASSWORD=$first; else echo "They differ."; fi
  done
  export GLODRIK_ADMIN_PASSWORD
  podman run --rm --network glodrik --env-file "$config/api.env" -e GLODRIK_ADMIN_PASSWORD \
    "$REGISTRY/glodrik-api:latest" python3.15 -m glodrik_api ensure-admin admin
  touch "$config/admin-created"
fi

say "Starting Glodrik"
systemctl --user start "${services[@]}"
for _ in $(seq 60); do
  if curl -fsk --max-time 5 -o /dev/null https://127.0.0.1:8443/api/health; then
    say "Glodrik is ready: $GLODRIK_URL (user admin)"
    exit 0
  fi
  sleep 1
done
die "Glodrik doesn't answer; see: systemctl --user status 'glodrik-*' and journalctl --user -u glodrik-api"
