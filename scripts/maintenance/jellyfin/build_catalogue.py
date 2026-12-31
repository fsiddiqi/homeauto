"""Build a private frame catalogue from a completed library audit."""
import argparse
from pathlib import Path

from compare_reports import load_report
from jellyfin_audit import REPO, save


def build(rows):
    eligible = [r for r in rows if r["eligible"] and r["decode"] == "complete"
                and r["probe"] == "no_external_warning" and r["player"].get("finished")
                and r["status"] in {"verified playable", "duplicate or superseded"}]
    preferred = {}
    for row in eligible:
        digest = row["fingerprint"].get("sha256")
        if row["identical_ids"] and not digest:
            raise ValueError("missing full duplicate hash")
        key = ("hash", digest) if digest else ("id", row["id"])
        score = ("/Restored/MP4/" in row["path"], row["player"]["finished"])
        if key not in preferred or (score, row["id"]) > preferred[key][:2]:
            preferred[key] = (score, row["id"], row)
    return {"schema": "dining-frame-catalogue/v1", "entries": {
        row["id"]: {"path": row["path"], "runtime_ticks": row["runtime_ticks"],
                    **{k: row["fingerprint"][k] for k in ("size", "mtime_ns", "sample_sha256")}}
        for _, _, row in preferred.values()
    }}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("report", type=Path)
    parser.add_argument("output", type=Path, help="new directory under the private report")
    args = parser.parse_args()
    report, out = args.report.resolve(), args.output.resolve()
    if (out.parent != report or report.is_relative_to(REPO)
            or any((p / ".git").exists() for p in [report, *report.parents])):
        parser.error("choose a new child directory of a private audit report outside Git")
    catalogue = build(load_report(report, inspect_only=False).values())
    if not catalogue["entries"]:
        parser.error("no eligible videos have both a decode pass and a logged finish")
    out.mkdir(mode=0o700)
    save(out / "catalogue.json", catalogue)
    print(f"Wrote {len(catalogue['entries'])} preferred copies to {out / 'catalogue.json'}")


if __name__ == "__main__":
    main()
