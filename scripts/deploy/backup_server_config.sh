#!/usr/bin/env bash
#
# Back up server-managed deployment state that is NOT tracked in git.
#
# Purpose: prevent loss of host-only configuration (nginx site, compose
# overlays, runtime env, pgpass) when the git checkout is reset/rebased or the
# working tree is cleaned. Secrets are copied into a 0600 archive; they are
# never printed and must never be committed.
#
# Usage (on the server, as ubuntu):
#   bash scripts/deploy/backup_server_config.sh
#   REPO=/opt/afcon360 BASE=/home/ubuntu/afcon360-backups bash scripts/deploy/backup_server_config.sh
#
# Then pull the resulting .tgz + MANIFEST.sha256 to an operator machine and
# verify with: sha256sum -c MANIFEST.sha256 (inside the extracted dir).

set -euo pipefail

REPO="${REPO:-/opt/afcon360}"
BASE="${BASE:-/home/ubuntu/afcon360-backups}"
TS="$(date +%Y%m%d_%H%M%S)"
DIR="$BASE/$TS"

mkdir -p "$DIR"
chmod 700 "$BASE" "$DIR"
cd "$REPO"

# Git-derived evidence (so a rebase/reset is reconstructable).
git diff > "$DIR/tracked-mods.patch" 2>/dev/null || true
git stash list > "$DIR/stash-list.txt" 2>&1 || true
git status -sb > "$DIR/git-status.txt" 2>&1 || true
git rev-parse HEAD > "$DIR/git-head.txt" 2>&1 || true
git log --oneline -10 > "$DIR/git-log.txt" 2>&1 || true

# Host nginx config (root-owned).
sudo cat /etc/nginx/sites-enabled/default > "$DIR/nginx-default.conf" 2>/dev/null || true

# Server-managed files (some root/other-owned; copy via sudo).
FILES=(
  docker-compose.yml
  docker-compose.prod.yml
  docker-compose.valhalla.yml
  valhalla.json
  recover_mfa.py
  .env
  .env.docker
  .env.docker.runtime
  .env.runtime
  .pgpass-container
)
for f in "${FILES[@]}"; do
  if sudo test -e "$f"; then
    sudo cp -a "$f" "$DIR/$f"
  else
    echo "$f" >> "$DIR/missing.txt"
  fi
done

sudo chown -R "$(id -u):$(id -g)" "$DIR"
chmod 700 "$DIR"
for s in .env .env.docker .env.docker.runtime .env.runtime .pgpass-container; do
  [ -f "$DIR/$s" ] && chmod 600 "$DIR/$s"
done

cd "$DIR"
sha256sum ./* 2>/dev/null | grep -v 'MANIFEST.sha256' > MANIFEST.sha256

cd "$BASE"
ARCHIVE="$BASE/afcon360-server-backup-$TS.tgz"
tar -czf "$ARCHIVE" "$TS"
chmod 600 "$ARCHIVE"

echo "Backup written: $ARCHIVE"
sha256sum "$ARCHIVE"
