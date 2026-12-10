#!/usr/bin/env bash
# Cron entrypoint: reads birthdays.yaml, runs TV script, POSTs HA webhook
set -euo pipefail
cd /home/fs/homeauto
# Run TV wake/YouTube launch
/usr/bin/bash /home/fs/homeauto/tv-on.sh >> /home/fs/homeauto/tv.log 2>&1
# POST birthday webhook
KEY=
curl -s -m 10 -X POST http://192.168.68.109:8123/webhook/birthday_morning -H Content-Type: text/plain -d birthday triggered || log(webhook failed)
log(birthday morning complete)
