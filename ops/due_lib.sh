# Helpers shared by the tasks in ops/due/ (they source it; the runner never runs this file).
# Lines starting with RESULT or CHECK are copied into CHANGES.md by run_due.sh.

# T01 + T02: the server-wide smoke tests that must pass before and after any maintenance.
server_tests() {  # $1 = label (before/after); returns 0 when both pass
  local smoke xero rc
  smoke=$(bash "$HOME/apps/erpnext/src/infra/scripts/smoke.sh" 2>&1)
  xero=$(bash "$HOME/apps/erpnext/src/infra/scripts/xero-check.sh" 2>&1); rc=$?
  local s_pass s_other x_pass x_other
  s_pass=$(grep -c '^PASS' <<<"$smoke"); s_other=$(grep -vc '^PASS' <<<"$smoke")
  x_pass=$(grep -c '^PASS' <<<"$xero"); x_other=$(grep -vc '^PASS' <<<"$xero")
  echo "CHECK T01 $1: $s_pass PASS, $s_other other | T02 $1: exit $rc, $x_pass PASS, $x_other other"
  [ "$s_other" -eq 0 ] && [ "$s_pass" -gt 0 ] && [ "$rc" -eq 0 ] && [ "$x_other" -eq 0 ]
}

# The AR site itself, checked from inside its own containers (no public address needed).
ar_health() {
  sudo docker exec audiobook_backend python -c \
    "import urllib.request as u; exit(0 if u.urlopen('http://localhost:8000/health', timeout=10).status == 200 else 1)" \
  && sudo docker exec audiobook_frontend node -e \
    "fetch('http://localhost:3000/ar/').then(r => process.exit(r.ok ? 0 : 1)).catch(() => process.exit(1))"
}
