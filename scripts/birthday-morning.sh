#!/usr/bin/env bash
# Cron entrypoint: runs TV wake/YouTube launch, then POSTs HA webhook
set -u

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [birthday] $*"
}

# Run hardened TV ON + best-effort YouTube launch
/usr/bin/env bash /home/fs/homeauto/scripts/tv-on.sh >> /home/fs/homeauto/tv.log 2>&1 || log "tv-on.sh failed (continuing to webhook)"

# POST birthday webhook (same endpoint as existing server script)
curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H "Content-Type: text/plain" -d "birthday triggered" >/dev/null 2>&1 || log "webhook failed"
log "birthday morning complete"
