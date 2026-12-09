# Author's decision 2026-12-09: keep only HearYoutube video 4Unch--PmW0. The two other videos
# (pjFlVc-EDzc, RYn8d5hmKgw) were deleted from the database that day; their media files were
# moved to media/trash-20261209/ so the deletion could be undone for 7 days. This removes them.
# Only that folder, only those two names. DRY_RUN=1 changes nothing.
set -u
. "$APP/ops/due_lib.sh"
TRASH="$APP/media/trash-20261209"
NAMES="pjFlVc-EDzc RYn8d5hmKgw"

server_tests before || { echo "RESULT stopped: server tests failed BEFORE touching anything"; exit 1; }
ar_health || { echo "RESULT stopped: AR site unhealthy before the change"; exit 1; }

ok=0
for n in $NAMES; do
  # Safety: the video must still be absent from the database (nobody restored it meanwhile).
  rows=$(sudo docker exec audiobook_db sh -c "psql -U \"\$POSTGRES_USER\" -d \"\$POSTGRES_DB\" -At -c \"select count(*) from hyt_jobs where video_id='$n'\"")
  if [ "$rows" != 0 ]; then echo "CHECK $n: kept, it is in the database again ($rows job row(s))"; continue; fi
  if [ ! -d "$TRASH/$n" ]; then echo "CHECK $n: already gone"; continue; fi
  if [ "${DRY_RUN:-0}" = 1 ]; then echo "CHECK $n: would remove $(sudo du -sh "$TRASH/$n" | cut -f1) (dry run)"; continue; fi
  sudo rm -rf -- "$TRASH/$n" && [ ! -e "$TRASH/$n" ] && echo "CHECK $n: removed" || { echo "CHECK $n: remove failed"; ok=1; }
done
[ "${DRY_RUN:-0}" = 1 ] || rmdir "$TRASH" 2>/dev/null || true

server_tests after || ok=1
ar_health || { echo "CHECK AR site unhealthy AFTER the change"; ok=1; }
echo "RESULT purge of deleted HearYoutube media finished (exit $ok)"
exit $ok
