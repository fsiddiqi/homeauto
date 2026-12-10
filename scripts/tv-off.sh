#!/usr/bin/env bash
# Office TV KEY_POWER off (toggle only if port 8002 reachable)
set -euo pipefail
TV_IP=192.168.68.82
if curl -s -m 2 http://:8002 > /dev/null; then
    curl -s -m 2 http://:8060/keypress/KEY_POWER || true
    log(TV KEY_POWER sent)
else
    log(TV port 8002 not reachable, skipping KEY_POWER)
fi
