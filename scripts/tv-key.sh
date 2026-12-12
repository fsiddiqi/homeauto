#!/usr/bin/env bash
# Send KEY_ENTER to Office TV (best-effort)
set -u
TV_IP="192.168.68.82"
TOKEN_FILE="/home/fs/homeauto/.tv_token"

if [ -r "$TOKEN_FILE" ] && python3 - "$TV_IP" "$TOKEN_FILE" <<'PY' >/dev/null 2>/dev/null
import base64, json, ssl, sys
ip, token_file = sys.argv[1], sys.argv[2]
token = open(token_file).read().strip()
import websocket
name = base64.b64encode(b"homeauto").decode()
url = f"wss://{ip}:8002/api/v2/channels/samsung.remote.control?name={name}&token={token}"
ws = websocket.create_connection(url, timeout=5, sslopt={"cert_reqs": ssl.CERT_NONE})
try:
    ws.settimeout(2); ws.recv()
except Exception:
    pass
ws.send(json.dumps({"method":"ms.remote.control","params":{"Cmd":"Click","DataOfCmd":"KEY_ENTER","Option":"false","TypeOfRemote":"SendRemoteKey"}}))
try:
    ws.settimeout(2); ws.recv()
except Exception:
    pass
ws.close()
PY
then
  echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-key] KEY_ENTER sent via WS 8002"
  exit 0
fi

curl -s -m 3 -o /dev/null "http://$TV_IP:8060/keypress/KEY_ENTER" >/dev/null 2>/dev/null
echo "$(date '+%Y-%m-%d %H:%M:%S') [tv-key] KEY_ENTER attempted via HTTP 8060 (best-effort)"
