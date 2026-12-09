# Q16 (approved 2026-12-09): after 7 stable days, delete the rollback images kept from the
# 2026-12-08/09 changes (R04 dependency upgrade, SvelteKit 3, Q15 cut-off). Only these exact tags; an image that
# any container (running or stopped) still uses is left alone. DRY_RUN=1 changes nothing.
set -u
. "$APP/ops/due_lib.sh"
TAGS="audiobook_web_app-backend:pre-r04 audiobook_web_app-frontend:pre-r04 audiobook_web_app-frontend:pre-kit3 audiobook_web_app-backend:pre-q15 audiobook_web_app-backend:pre-q19 audiobook_web_app-frontend:pre-dualaudio audiobook_web_app-frontend:pre-layout6 audiobook_web_app-backend:pre-vocab audiobook_web_app-frontend:pre-vocab"

server_tests before || { echo "RESULT stopped: server tests failed BEFORE touching anything"; exit 1; }
ar_health || { echo "RESULT stopped: AR site unhealthy before the change"; exit 1; }
free_before=$(df -BG --output=avail / | tail -1 | tr -d ' ')

removed=0
for tag in $TAGS; do
  id=$(sudo docker image inspect -f '{{.Id}}' "$tag" 2>/dev/null) || { echo "CHECK $tag: already gone"; continue; }
  users=$(sudo docker ps -a -q --filter "ancestor=$id")
  if [ -n "$users" ]; then echo "CHECK $tag: kept, used by container(s) $users"; continue; fi
  if [ "${DRY_RUN:-0}" = 1 ]; then echo "CHECK $tag (${id:7:12}): would remove (dry run)"; continue; fi
  if sudo docker image rm "$tag" >/dev/null; then echo "CHECK $tag (${id:7:12}): removed"; removed=$((removed+1))
  else echo "CHECK $tag: docker image rm failed"; fi
done
free_after=$(df -BG --output=avail / | tail -1 | tr -d ' ')

ok=0
server_tests after || ok=1
ar_health || { echo "CHECK AR site unhealthy AFTER the change"; ok=1; }
echo "RESULT removed $removed image tag(s); disk free $free_before -> $free_after"
[ $ok -eq 0 ] || echo "RESULT ATTENTION: a check failed after the change (rollback images are gone; restore from git + rebuild if needed)"
exit $ok
