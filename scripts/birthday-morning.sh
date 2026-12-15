#!/usr/bin/env bash
# Cron entrypoint: runs birthday routine only on actual birthdays
# Checks birthdays.yaml for MM-DD match before powering on TV
set -u

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [birthday] $*"
}

# Get today's date in MM-DD format
today_mmdd=$(date +%m-%d)
log "Today's date (MM-DD): $today_mmdd"

# Check if today is a birthday by parsing birthdays.yaml
is_birthday="no"
if [ -f /home/fs/homeauto/config/birthdays.yaml ]; then
    # Check if today's date appears in any date: entry in the YAML file
    # Format is typically date: "MM-DD" with quotes
    if grep -q "date: \"${today_mmdd}\"" /home/fs/homeauto/config/birthdays.yaml 2>/dev/null; then
        is_birthday="yes"
    elif grep -q "date: '${today_mmdd}'" /home/fs/homeauto/config/birthdays.yaml 2>/dev/null; then
        is_birthday="yes"
    fi
fi

log "Is today a birthday? $is_birthday"

# If today is NOT a birthday, exit gracefully (just log, no TV power-on)
if [ "$is_birthday" != "yes" ]; then
    log "Today is not a birthday; skipping TV power-on"
    # Still POST webhook so HA logs the morning run, but skip TV
    curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H "Content-Type: text/plain" -d "birthday checked (not today)" >/dev/null 2>&1 || log "webhook send failed (non-critical)"
    log "birthday morning complete (no birthday today)"
    exit 0
fi

log "Today is a birthday; proceeding with full routine"

# Mark that today's birthday run intentionally powered the office TV. The
# 18:00 "ensure off" cron uses this shared marker (also written by the daily
# wall-art wake) and does nothing when neither run requested power-on.
printf '%s\n' "$(date '+%F %T')" > "/home/fs/.tv_on_$(date +%F)"

# Run hardened TV ON + best-effort YouTube launch
/usr/bin/env bash /home/fs/homeauto/scripts/tv-on.sh >> /home/fs/homeauto/tv.log 2>&1 || log "tv-on.sh failed (continuing to webhook)"

# POST birthday webhook (same endpoint as existing server script)
curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H "Content-Type: text/plain" -d "birthday triggered" >/dev/null 2>&1 || log "webhook failed"
log "birthday morning complete"