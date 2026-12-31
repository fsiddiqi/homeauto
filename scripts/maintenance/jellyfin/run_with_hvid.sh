#!/usr/bin/env bash
# Manual local audit. No scheduled use or library writes.
set -euo pipefail
umask 077
if [[ $# -lt 1 || $# -gt 2 || ( $# -eq 2 && "$2" != --inspect-only ) ]]; then
    echo "Usage: $0 /path/to/trusted/hvid-checkout [--inspect-only]" >&2
    exit 2
fi
hvid=$(cd "$1" && pwd -P)
here=$(cd "$(dirname "$0")" && pwd -P)
[[ -f "$hvid/src/media_audit.py" ]] || { echo 'Missing hvid media audit' >&2; exit 2; }
root=${MEDIA_ROOT:-/media/Media}
work="$HOME/homeauto-reports/joined-$(date -u +%Y%m%dT%H%M%SZ)"
python3 "$here/jellyfin_audit.py" --media-root "$root" --request-only --output "$work"
python3 - "$work" "$root" <<'PY'
import json
from pathlib import Path
import sys
work, root = (Path(p).resolve() for p in sys.argv[1:])
with (work / "audit.yaml").open("x") as out:
    json.dump({"version": 1, "project_dir": str(work), "source_dir": str(root)}, out)
PY
shift
(
    cd "$hvid"
    python3 -B -m src.media_audit --config "$work/audit.yaml" \
        --request "$work/request.json" --output "$work/evidence.json" "$@"
)
python3 "$here/jellyfin_audit.py" --media-root "$root" --archive-report "$work/evidence.json" \
    --output "$work/joined"
