#!/usr/bin/env bash
# Runs ON THE SERVER, in ~/apps/Audiobook_web_APP, after the commit was pushed to deploy-x.
#   bash ops/deploy.sh <label> <service>...     e.g.  bash ops/deploy.sh dualaudio frontend
# Steps (server ~/CLAUDE.md §3): tests before -> fast-forward to deploy-x -> tag rollback images
# pre-<label> -> build -> restart only these services -> trim the Docker build cache to 30 GB
# (same as EC build-image.sh, 2026-12-09) -> tests after. Writes nothing to CHANGES.md itself:
# the deploying session adds the entry with the rollback command printed at the end.
set -euo pipefail
cd "$(dirname "$0")/.."

LABEL="${1:?usage: ops/deploy.sh <label> <service>...}"; shift
[ $# -gt 0 ] || { echo "usage: ops/deploy.sh <label> <service>..."; exit 1; }
SERVICES=("$@")
PROJECT=audiobook_web_app

tests() {
  bash ~/apps/erpnext/src/infra/scripts/smoke.sh >/tmp/ab-smoke.log 2>&1 &&
  bash ~/apps/erpnext/src/infra/scripts/xero-check.sh >/tmp/ab-xero.log 2>&1
}

echo "== Tests before (T01 + T02) =="
tests || { echo "STOP: tests fail before the change; nothing changed (see /tmp/ab-*.log)."; exit 6; }

prev=$(git rev-parse --short HEAD)
git merge --ff-only deploy-x
new=$(git rev-parse --short HEAD)
echo "commit $prev -> $new"

for s in "${SERVICES[@]}"; do
  docker image inspect "$PROJECT-$s:latest" >/dev/null 2>&1 &&
    sudo docker tag "$PROJECT-$s:latest" "$PROJECT-$s:pre-$LABEL" && echo "rollback image $PROJECT-$s:pre-$LABEL"
done

sudo docker compose build "${SERVICES[@]}"
sudo docker compose up -d --no-deps "${SERVICES[@]}"

# Build cache: every image build adds to it; EC trims to 30 GB after each build, AudioBook did
# not, and the cache grew to 56 GB (VPS-ENVIRONMENT F06, R13). Keeps the most recent 30 GB.
sudo docker builder prune -f --max-used-space 30GB >/dev/null && echo "build cache trimmed to <= 30 GB"
df -h / | tail -1

sleep 15
echo "== Tests after (T01 + T02) =="
if ! tests; then
  echo "FAILED after the change. Roll back:"
  for s in "${SERVICES[@]}"; do echo "  sudo docker tag $PROJECT-$s:pre-$LABEL $PROJECT-$s:latest"; done
  echo "  sudo docker compose up -d --no-deps ${SERVICES[*]}; git reset --hard $prev"
  exit 7
fi
echo "OK $new (previous $prev). Rollback: docker tag $PROJECT-<svc>:pre-$LABEL -> :latest, up -d --no-deps, git reset --hard $prev"
echo "Add pre-$LABEL to the image clean-up task in ops/SCHEDULED.md."
