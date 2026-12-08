#!/usr/bin/env bash
# Due-task runner for the AR server (component C4). Run daily by cron as the deploy user:
#   17 3 * * * $HOME/apps/Audiobook_web_APP/ops/run_due.sh >> $HOME/apps/Audiobook_web_APP/logs/scheduled.log 2>&1
#
# Each file ops/due/YYYY-MM-DD_<slug>.sh runs once on or after its date (UTC), so a day the
# server was down is caught up the next day. Exit 0 = done; anything else = retried the next day,
# at most 3 attempts, then left as failed for a person to look at. Every run is recorded in
# logs/scheduled.log and appended to CHANGES.md; state lives in ops-state/ (not in git).
# A failed run is e-mailed with its reason through the AR backend's SMTP settings
# (backend/app/utils/alerts.py; author's rule Q20, 2026-12-09).
#   ops/run_due.sh --status    show every task, its state and the last runner heartbeat
set -u
APP="$(cd "$(dirname "$0")/.." && pwd)"
DUE="$APP/ops/due"
STATE="$APP/ops-state"
CHANGES="$APP/CHANGES.md"
MAX_ATTEMPTS=3
mkdir -p "$STATE" "$APP/logs"
today=$(date -u +%F)
now() { date -u +"%F %T UTC"; }

status() {
  echo "runner heartbeat: $(cat "$STATE/heartbeat" 2>/dev/null || echo never)"
  for f in "$DUE"/*.sh; do
    [ -e "$f" ] || continue
    slug=$(basename "$f" .sh)
    if [ -f "$STATE/$slug.done" ]; then s="DONE $(cat "$STATE/$slug.done")"
    elif [ -f "$STATE/$slug.failed" ]; then s="FAILED $(cat "$STATE/$slug.failed")"
    else s="pending (attempts $(cat "$STATE/$slug.attempts" 2>/dev/null || echo 0)/$MAX_ATTEMPTS)"; fi
    echo "${slug}  ->  $s"
  done
}
[ "${1:-}" = "--status" ] && { status; exit 0; }

exec 9>"$STATE/.lock"
flock -n 9 || { echo "$(now) another run is active, skipping"; exit 0; }
echo "$(now)" > "$STATE/heartbeat"

for f in "$DUE"/*.sh; do
  [ -e "$f" ] || continue
  slug=$(basename "$f" .sh)
  due=${slug%%_*}
  [[ "$due" =~ ^[0-9]{4}-[0-9]{2}-[0-9]{2}$ ]] || { echo "$(now) skip $slug: name must start with YYYY-MM-DD_"; continue; }
  [[ "$due" > "$today" ]] && continue
  [ -f "$STATE/$slug.done" ] || [ -f "$STATE/$slug.failed" ] && continue

  attempt=$(( $(cat "$STATE/$slug.attempts" 2>/dev/null || echo 0) + 1 ))
  echo "$attempt" > "$STATE/$slug.attempts"
  out="$APP/logs/scheduled-$slug-$attempt.log"
  echo "$(now) START $slug (attempt $attempt/$MAX_ATTEMPTS)"
  APP="$APP" bash "$f" > "$out" 2>&1
  rc=$?
  cat "$out"
  summary=$(grep -E '^(RESULT|CHECK)' "$out" | sed 's/^/  - /')
  if [ $rc -eq 0 ]; then
    echo "$(now) (attempt $attempt)" > "$STATE/$slug.done"
    verdict="DONE"
  elif [ "$attempt" -ge "$MAX_ATTEMPTS" ]; then
    echo "$(now) exit $rc after $attempt attempts" > "$STATE/$slug.failed"
    verdict="FAILED - gave up after $attempt attempts, needs a person"
  else
    verdict="FAILED (exit $rc) - will retry tomorrow"
  fi
  mailed=""
  if [ $rc -ne 0 ]; then
    if { printf 'Scheduled task %s on the AR server: %s\n\nResult lines:\n%s\n\nLast 60 lines of %s:\n' \
           "$slug" "$verdict" "$summary" "logs/$(basename "$out")"; tail -60 "$out"; } \
       | sudo -n docker exec -i audiobook_backend python -m app.utils.alerts "Scheduled task failed: $slug" >/dev/null 2>&1
    then mailed=" Failure e-mailed."; else mailed=" Failure e-mail could NOT be sent."; fi
  fi
  echo "$(now) END $slug: $verdict.$mailed"
  printf '\n## %s · Scheduled task `%s` — %s\n- Ran automatically by `ops/run_due.sh` (attempt %s); full output: `logs/%s`.%s\n%s\n' \
    "$today" "$slug" "$verdict" "$attempt" "$(basename "$out")" "$mailed" "$summary" >> "$CHANGES"
done
