#!/usr/bin/env bash
# Cron entrypoint: reads birthdays.yaml, runs TV script, POSTs HA webhook
TV_IP=192.168.68.82
TV_MAC=c0:48:e6:be:03:08

log() {
    echo "$(date '+%Y-%m-%d %H:%M:%S') [birthday] $*"
}

# Quick check: is TV already on? (port 8001 reachable = Samsung API responding)
# curl exit 52 = "Empty reply" = port open; treat as reachable
curl -s -m 2 "http://$TV_IP:8001" > /dev/null 2>/dev/null
code=$?
if [ "$code" = "00" ] || [ "$code" = "0" ] || [ "$code" = "52" ]; then
    log "TV already on; launching YouTube as part of birthday routine"
    sleep 3
    YOUTUBE_APP_ID=111299001912
    curl -s -m 5 "http://$TV_IP:8060/keypress/YouTube" || true
    sleep 12
    curl -s -m 2 "http://$TV_IP:8060/keypress/KEY_ENTER" || true
else
    # TV is off; try Wake-on-LAN
    if command -v etherwake > /dev/null; then
        etherwake -m "$TV_MAC" "$TV_IP" || true
    else
        python3 -c "
import socket; mac = 'c0:48:e6:be:03:08'.replace(':', '')
b = bytes.fromhex('FF' * 6 + ''.join([mac] * 16))
s = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
s.setsockopt(socket.SOL_SOCKET, socket.SO_BROADCAST, 1)
s.sendto(b, ('255.255.255.255', 9))
" 2>/dev/null || true
    fi

    # Wait for boot (up to 60s)
    booted=0
    while [ "$booted" -lt 60 ]; do
        curl -s -m 2 "http://$TV_IP:8001" > /dev/null 2>/dev/null
        code=$?
        if [ "$code" = "00" ] || [ "$code" = "0" ] || [ "$code" = "52" ]; then
            log "TV reachable after WOL"
            break
        fi
        sleep 1
        booted=$((booted + 1))
    done

    # Launch YouTube if TV is now reachable
    curl -s -m 2 "http://$TV_IP:8001" > /dev/null 2>/dev/null
    code=$?
    if [ "$code" = "00" ] || [ "$code" = "0" ] || [ "$code" = "52" ]; then
        sleep 3
        YOUTUBE_APP_ID=111299001912
        curl -s -m 5 "http://$TV_IP:8060/keypress/YouTube" || true
        sleep 12
        curl -s -m 2 "http://$TV_IP:8060/keypress/KEY_ENTER" || true
        log "TV YouTube launched after WOL"
    else
        log "TV wake failed"
    fi
fi

# POST birthday webhook
KEY=
curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H Content-Type: text/plain -d birthday triggered || log "webhook failed"
log "birthday morning complete"
