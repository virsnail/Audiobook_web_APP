#!/usr/bin/env bash
# Q24 (2026-12-09): every 10 minutes, e-mail if HearYoutube jobs wait > 2 h with nobody picking
# them up (home NAS off / cron stopped), remind daily, e-mail again on recovery.
# The decision is backend/app/utils/hyt_watch.py; this script only keeps its state between runs.
#   */10 * * * * $HOME/apps/Audiobook_web_APP/ops/watch_hyt_queue.sh >> $HOME/apps/Audiobook_web_APP/logs/hyt-watch.log 2>&1
set -u
APP="$(cd "$(dirname "$0")/.." && pwd)"
STATE="$APP/ops-state/hyt-watch.json"
mkdir -p "$APP/ops-state"
exec 9>"$APP/ops-state/.hyt-watch.lock"
flock -n 9 || exit 0
now() { date -u +"%F %T UTC"; }

err=$(mktemp)
out=$(cat "$STATE" 2>/dev/null | sudo -n docker exec -i audiobook_backend python -m app.utils.hyt_watch 2>"$err")
rc=$?
new=$(printf '%s\n' "$out" | tail -1)
if [ $rc -ne 0 ] || ! printf '%s' "$new" | python3 -c 'import json,sys; json.load(sys.stdin)' 2>/dev/null; then
  echo "$(now) watch FAILED (exit $rc): $(tail -3 "$err" | tr '\n' ' ')"   # backend down: T01 catches that
  rm -f "$err"; exit 1
fi
printf '%s\n' "$new" > "$STATE.tmp" && mv "$STATE.tmp" "$STATE"
if grep -qE '^(SENT|NOT SENT):' "$err"; then
  msg=$(grep -E '^(SENT|NOT SENT):' "$err")
  echo "$(now) $msg"
  printf '\n## %s · Queue watchdog — %s\n- `ops/watch_hyt_queue.sh` (Q24). State: `%s`.\n' "$(date -u +%F)" "$msg" "$new" >> "$APP/CHANGES.md"
fi
rm -f "$err"
