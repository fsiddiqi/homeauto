#!/usr/bin/env bash
# Office TV wake + YouTube deep-link
set -euo pipefail
TV_IP=192.168.68.82
# 3 WOL attempts, wait up to 90s for port 8002 per attempt
for attempt in 1 2 3; do
    # Simplified: check if port 8002 reachable
    if curl -s -m 2 http://:8002 > /dev/null; then
        # Wait up to 20s for port 8001 after 8002
        waited=0
        while [  -lt 20 ]; do
            if curl -s -m 2 http://:8001 > /dev/null; then
                break
            fi
            sleep 1
            waited=1
        done
        # Launch YouTube deep-link
        YOUTUBE_APP_ID=111299001912
        curl -s -m 5 http://:8060/keypress/YouTube || true
        # Single KEY_ENTER after 12s wait
        sleep 12
        curl -s -m 2 http://:8060/keypress/KEY_ENTER || true
        log(TV wake + YouTube launched)
        exit 0
    fi
    sleep 20  # wait before resend WOL
done
log(TV wake failed after 3 attempts)
exit 1
