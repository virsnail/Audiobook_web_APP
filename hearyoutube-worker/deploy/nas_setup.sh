#!/bin/sh
# Runs ON the NAS (BusyBox sh). Idempotent: safe to re-run any time.
#   nas_setup.sh          full install: venv + packages, QuickJS, NLTK data, cron, autorun hook
#   nas_setup.sh --boot   called from autorun.sh at every boot: wait for Entware, re-check cron only
# Pattern copied from the NAS's netwatch installer (survives reboots and firmware upgrades
# that rewrite /etc/config/crontab).
APP=/share/CACHEDEV1_DATA/projects/hearyoutube-worker
PY=/share/CACHEDEV2_DATA/.qpkg/Python3/opt/python3/bin/python3.12   # QTS Python3 App (hidden dependency)
TAG="# hearyoutube-worker"
CRONLINE="*/2 * * * * PATH=/opt/bin:/opt/sbin:/usr/bin:/bin:/usr/sbin:/sbin $APP/venv/bin/hyt-worker run >/dev/null 2>&1 $TAG"
export PATH=/opt/bin:/opt/sbin:/bin:/sbin:/usr/bin:/usr/sbin

log() { echo "$(date '+%F %T') hyt-setup: $*"; }

ensure_python() {
    set -e
    cd "$APP"
    mkdir -p tmp logs work nltk_data state
    export TMPDIR="$APP/tmp" PIP_CACHE_DIR="$APP/tmp/pip-cache"   # /tmp is a 64 MB tmpfs
    [ -x venv/bin/python ] || "$PY" -m venv venv
    venv/bin/python -m pip install -q --upgrade pip
    venv/bin/python -m pip install -q --upgrade .
    # NLTK data + the lemma rank table for key words (built once, cached in nltk_data/lemma_ranks.json)
    venv/bin/python -c "from pathlib import Path; from hyt_worker.vocab import Vocab; Vocab(Path('$APP/nltk_data'))"
    [ -f .env ] && chmod 600 .env
    set +e
}

ensure_quickjs() {
    i=0   # Entware starts as a QPKG; at boot give it up to 5 minutes
    while [ ! -x /opt/bin/opkg ] && [ $i -lt 30 ]; do sleep 10; i=$((i + 1)); done
    if [ ! -x /opt/bin/qjs ] && [ -x /opt/bin/opkg ]; then
        log "installing quickjs from Entware"
        opkg update >/dev/null 2>&1 && opkg install quickjs >/dev/null 2>&1
    fi
    [ -x /opt/bin/qjs ] || log "WARNING: /opt/bin/qjs missing — YouTube downloads will fail"
}

ensure_cron() {
    if grep -qF "$CRONLINE" /etc/config/crontab; then
        log "cron entry present"
        return
    fi
    grep -vF "$TAG" /etc/config/crontab >/etc/config/crontab.hyt.tmp
    echo "$CRONLINE" >>/etc/config/crontab.hyt.tmp
    cat /etc/config/crontab.hyt.tmp >/etc/config/crontab   # keep inode/permissions
    rm -f /etc/config/crontab.hyt.tmp
    crontab /etc/config/crontab && /etc/init.d/crond.sh restart >/dev/null 2>&1
    log "cron entry installed"
}

ensure_autorun() {
    setcfg Misc Autorun TRUE
    /etc/init.d/init_disk.sh mount_flash_config >/dev/null 2>&1
    AR=/tmp/nasconfig_tmp/autorun.sh
    if [ ! -d /tmp/nasconfig_tmp ] || ! mount | grep -q nasconfig_tmp; then
        log "WARNING: could not mount flash config; autorun hook not installed"
        return
    fi
    [ -f "$AR" ] || printf '#!/bin/sh\n' >"$AR"
    if ! grep -q '>>> hearyoutube-worker >>>' "$AR"; then
        cat >>"$AR" <<EOF
# >>> hearyoutube-worker >>> (re-installs the HearYoutube worker cron entry after reboot/firmware upgrade)
( n=0; while [ \$n -lt 60 ]; do if [ -x $APP/deploy/nas_setup.sh ]; then sh $APP/deploy/nas_setup.sh --boot >/tmp/hearyoutube-boot.log 2>&1; break; fi; sleep 10; n=\$((n+1)); done ) &
# <<< hearyoutube-worker <<<
EOF
        log "autorun hook installed"
    else
        log "autorun hook present"
    fi
    chmod +x "$AR"
    /etc/init.d/init_disk.sh umount_flash_config >/dev/null 2>&1
}

chmod +x "$APP/deploy/"*.sh 2>/dev/null
if [ "${1:-}" = "--boot" ]; then
    ensure_quickjs
    ensure_cron
    sleep 300; ensure_cron   # QTS may regenerate the crontab after autorun.sh has run
    sleep 600; ensure_cron
else
    ensure_python
    ensure_quickjs
    ensure_cron
    ensure_autorun
fi
log "done"
