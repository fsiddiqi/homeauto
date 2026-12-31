"""Compare complete local reports without printing personal media details."""
import argparse
from collections import Counter
import json
from pathlib import Path


def load_report(folder, inspect_only):
    status = json.loads((folder / "run.json").read_text())
    if status.get("complete") is not True:
        raise ValueError("unfinished report")
    mode = status.get("evidence_mode") if status["mode"] == "import" else status["mode"]
    if mode != "full" and not (inspect_only and mode == "inspect"):
        raise ValueError("incompatible mode, check run.json")
    rows = json.loads((folder / "inventory.json").read_text())
    expected = json.loads((folder / "summary.json").read_text())["library"]["count"]
    index = {r["id"]: r for r in rows}
    if not index or len(rows) != len(index) or len(index) != expected:
        raise ValueError("empty, incomplete or duplicate inventory")
    return index


def compare(a, b, inspect_only=False):
    fields = ["path", "fingerprint", "probe", "eligible", "player", "transcode_logs"]
    if not inspect_only:
        fields += ["decode", "status", "reason"]
    diff = Counter()
    diff["missing"] = len(a.keys() - b.keys())
    diff["added"] = len(b.keys() - a.keys())
    for key in a.keys() & b.keys():
        for field in fields:
            diff[field] += a[key][field] != b[key][field]
        diff["identical_ids"] += sorted(a[key]["identical_ids"]) != sorted(b[key]["identical_ids"])
    return dict(diff)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("baseline", type=Path)
    parser.add_argument("other", type=Path)
    parser.add_argument("--inspect-only", action="store_true", help="ignore decode and decisions")
    args = parser.parse_args()
    left, right = (load_report(folder, args.inspect_only) for folder in [args.baseline, args.other])
    diff = compare(left, right, args.inspect_only)
    print(json.dumps(dict(baseline=len(left), other=len(right), differences=diff), indent=2))
    return int(any(diff.values()))


if __name__ == "__main__":
    raise SystemExit(main())
