#!/usr/bin/env bash
# Cron entrypoint: runs birthday routine only on actual birthdays
# Checks birthdays.yaml for MM-DD match before powering on TV
set -u

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [birthday] $*"
}

base="$(cd "$(dirname "$0")/.." && pwd)"
result=$(python3 "$base/scripts/birthday_check.py" "$base/config/birthdays.yaml") || exit 2
log "Birthday match=$result"
if [ "${DRY_RUN:-0}" = 1 ] || [ "$result" = no ]; then
    exit 0
fi

log "Today is a birthday; proceeding with full routine"

# Run hardened TV ON + best-effort YouTube launch
/usr/bin/env bash /home/fs/homeauto/scripts/tv-on.sh >> /home/fs/homeauto/tv.log 2>&1 || log "tv-on.sh failed (continuing to webhook)"

# POST birthday webhook (same endpoint as existing server script)
curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H "Content-Type: text/plain" -d "birthday triggered" >/dev/null 2>&1 || log "webhook failed"
log "birthday morning complete"