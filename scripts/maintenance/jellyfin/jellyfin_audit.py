"""Read-only audit. Output is private and must stay outside the repository."""
import argparse
from collections import Counter, defaultdict
from datetime import datetime, timezone
from concurrent.futures import ThreadPoolExecutor, as_completed
import hashlib
import json
import os
from pathlib import Path
import re
import runpy
import subprocess
import urllib.parse

from archive_bridge import import_evidence, request_for

REPO = Path(__file__).resolve().parents[3]
FRAME = runpy.run_path(str(REPO / "scripts/dining-frame-daily.py"))


def pages(fetch):
    rows = {}
    total = None
    while total is None or len(rows) < total:
        page = fetch(len(rows))
        if total is None:
            total = page["TotalRecordCount"]
        batch = page["Items"]
        if page["TotalRecordCount"] != total or (not batch and len(rows) < total):
            raise ValueError("incomplete or changing Jellyfin scan")
        for item in batch:
            key = item["Id"]
            if not key or key in rows:
                raise ValueError("duplicate or missing ID")
            rows[key] = item
    if len(rows) != total:
        raise ValueError("inconsistent count")
    return list(rows.values())


def snapshot(cfg):
    params = dict(Recursive="true", ParentId=cfg["parent_id"], Limit=100,
                  IncludeItemTypes="Video", SortBy="SortName", SortOrder="Ascending",
                  Fields="Path,MediaStreams,MediaSources,RunTimeTicks")
    if cfg.get("jellyfin_user_id"):
        params["userId"] = cfg["jellyfin_user_id"]
    key = FRAME["read_api_key"](cfg)
    if not key:
        raise ValueError("missing host credential")

    def fetch(start):
        url = cfg["jellyfin_url"].rstrip("/") + "/Items?" + urllib.parse.urlencode(
            dict(params, StartIndex=start))
        return FRAME["http_json"](url, {"X-Emby-Token": key}, timeout=60)
    return pages(fetch)


def local_path(root, path):
    p = (root / Path(path).relative_to("/media")).resolve()
    if not p.is_relative_to(root.resolve()) or not p.is_file():
        raise ValueError("unavailable media")
    return p


def decode(path):
    cmd = ["ffmpeg", "-nostdin", "-hide_banner", "-loglevel", "error", "-xerror",
           "-protocol_whitelist", "file", "-threads", "1", "-i", str(path),
           "-map", "0:V:0", "-map", "0:a:0?", "-threads", "1",
           "-enc_time_base:v", "-1", "-progress", "pipe:1", "-f", "null", "-"]
    try:
        result = subprocess.run(cmd, capture_output=True, timeout=1800)
    except subprocess.TimeoutExpired:
        return "timeout"
    if result.returncode or result.stderr.strip():
        return "decode_error"
    if not re.search(rb"(?m)^frame=[1-9]", result.stdout):
        return "zero_frames"
    return "complete"


def save(path, obj):
    tmp = path.with_suffix(".tmp")
    with tmp.open("x") as handle:
        os.fchmod(handle.fileno(), 0o600)
        json.dump(obj, handle, indent=2)
        handle.write("\n")
    tmp.replace(path)


def fingerprint(root, item, sample=True):
    try:
        path = local_path(root, item["Path"])
        stat = path.stat()
        if not sample:
            return dict(size=stat.st_size, mtime_ns=stat.st_mtime_ns)
        with path.open("rb") as source:
            head = source.read(65536)
            source.seek(max(0, stat.st_size - 65536))
            tail = source.read(65536)
        return dict(size=stat.st_size, mtime_ns=stat.st_mtime_ns,
                    sample_sha256=hashlib.sha256(head + tail).hexdigest())
    except (OSError, ValueError, KeyError, TypeError):
        return {"unavailable": True}


def duplicates(items, root, prints):
    groups = defaultdict(list)
    for item in items:
        fp = prints[item["Id"]]
        if "size" in fp and fp["size"]:
            groups[fp["size"], fp["sample_sha256"]].append(item)
    for group in groups.values():
        if len(group) < 2:
            continue
        for item in group:
            path = local_path(root, item["Path"])
            with path.open("rb") as file:
                prints[item["Id"]]["sha256"] = hashlib.file_digest(file, "sha256").hexdigest()


def probe(path):
    try:
        proc = subprocess.run(["ffprobe", "-v", "warning", "-protocol_whitelist", "file",
                               "-show_entries", "stream=codec_type,codec_name",
                               "-of", "json", str(path)], capture_output=True, timeout=45)
    except subprocess.TimeoutExpired:
        return "probe_timeout"
    if b"external track" in proc.stderr.lower():
        return "external_reference"
    if proc.returncode:
        return "probe_error"
    return "no_external_warning"


def probe_containers(items, root):
    results = {}
    for item in items:
        if FRAME["_ext"](item) in {"mov", "mp4", "m4v"}:
            try:
                results[item["Id"]] = probe(local_path(root, item["Path"]))
            except (ValueError, OSError, KeyError, TypeError):
                results[item["Id"]] = "unavailable"
    return results


def playback_history(lines):
    records = defaultdict(Counter)
    current = None
    for line in lines:
        if "run start" in line:
            current = None
        match = re.search(r"selected: .*id=([a-f0-9]+)\)", line)
        if match:
            current = match[1]
        elif current:
            if "video did not start" in line:
                outcome = "timeout" if "(timeout)" in line else "start_failure"
            elif "launch failed" in line:
                outcome = "launch_failure"
            elif "playback ended: " in line:
                outcome = line.split()[-1]
            else:
                continue
            records[current][outcome] += 1
            current = None
    return records


def transcode_history(folder):
    records = defaultdict(Counter)
    for path in folder.glob("FFmpeg.Transcode*.log"):
        match = re.search(r"_([a-f0-9]{32})_", path.name)
        if not match:
            continue
        log = path.read_text(errors="replace")
        counts = records[match[1]]
        counts["attempts"] += 1
        if "Skipped opening external track" in log and re.search(r"frame=\s*0\s", log):
            counts["zero_frame_external"] += 1
    return records


def decision(row):
    if row["fingerprint"].get("unavailable"):
        return "pending review", "source unavailable"
    if row["fingerprint"]["size"] == 0:
        return "broken or dependent", "zero-byte file"
    if row["probe"] == "external_reference":
        return "broken or dependent", "external track reference"
    if row["decode"] in {"decode_error", "zero_frames", "timeout"}:
        return "pending review", "inspect local decoder failure"
    if row["probe"] in {"probe_error", "probe_timeout", "unavailable"}:
        return "pending review", "probe failed"
    if row["identical_ids"]:
        return "duplicate or superseded", "full SHA-256 match, review preferred copy"
    if row["decode"] == "complete" and row["player"].get("finished"):
        return "verified playable", "local decode and prior player-reported finish"
    if row["decode"] == "complete":
        return "pending review", "local decode only, no recorded finish"
    return "pending review", "no full decode or insufficient evidence"


def inventory(items, eligible, prints, probes, decodes, history, transcodes):
    groups = defaultdict(list)
    for key, fp in prints.items():
        if fp.get("sha256"):
            groups[fp["sha256"]].append(key)
    rows = []
    for item in items:
        key = item["Id"]
        path = item.get("Path", "")
        streams = [{k: s.get(k) for k in ("Type", "Codec", "Width", "Height",
                                          "RealFrameRate", "AverageFrameRate")}
                   for s in item.get("MediaStreams", [])]
        peers = groups.get(prints[key].get("sha256"), [])
        row = dict(id=key, path=path, eligible=key in eligible,
                   fingerprint=prints[key], container=item.get("Container"),
                   runtime_ticks=item.get("RunTimeTicks"), streams=streams,
                   probe=probes.get(key, "not_tested"),
                   decode=decodes.get(key, "not_tested"),
                   player=history.get(key, {}), transcode_logs=transcodes.get(key, {}),
                   direct_play="unknown", identical_ids=[p for p in peers if p != key])
        row["status"], row["reason"] = decision(row)
        rows.append(row)
    return rows


def report(out, rows):
    actions = [{"id": r["id"], "status": r["status"], "reason": r["reason"],
                "proposal": {
                    "broken or dependent": "exclude from presentation, retain original",
                    "duplicate or superseded": "compare copies before choosing a preferred ID",
                    "verified playable": "review for catalogue",
                    "pending review": "hold for further validation"
                }[r["status"]]} for r in rows]
    candidates = [r for r in rows if r["eligible"]]
    summary = {}
    for name, group in [("library", rows), ("eligible", candidates)]:
        stats = {field: Counter(r[field] for r in group)
                 for field in ("status", "probe", "decode", "container")}
        stats.update(count=len(group),
                     with_finish=sum(bool(r["player"].get("finished")) for r in group),
                     with_transcode_log=sum(bool(r["transcode_logs"]) for r in group),
                     playback=sum((Counter(r["player"]) for r in group), Counter()),
                     identical_groups=len({r["fingerprint"]["sha256"] for r in group
                                           if r["identical_ids"]}))
        stats["zero_bytes"] = sum(r["fingerprint"].get("size") == 0 for r in group)
        stats["unavailable"] = sum(bool(r["fingerprint"].get("unavailable")) for r in group)
        stats["identical_items"] = sum(bool(r["identical_ids"]) for r in group)
        summary[name] = stats
    if len(rows) != len({r["id"] for r in rows}):
        raise ValueError("cannot publish duplicate IDs")
    save(out / "inventory.json", rows)
    save(out / "actions.json", actions)
    save(out / "summary.json", summary)
    return summary


def run(args, out):
    root = args.media_root.resolve()
    cfg = FRAME["load_config"](args.config)
    items = snapshot(cfg)
    print(f"Scanned {len(items)} distinct Jellyfin videos", flush=True)
    eligible = {i["Id"] for i in FRAME["eligible_items"](cfg, items)}
    if set(args.extra_id) - {i["Id"] for i in items}:
        raise ValueError("unknown extra ID")
    local_checks = not (args.quick or args.request_only or args.archive_report)
    prints = {i["Id"]: fingerprint(root, i, sample=local_checks or bool(args.archive_report)) for i in items}
    if not any("size" in fp for fp in prints.values()):
        raise ValueError("empty scan or no accessible sources, check media root")
    probes, decodes = {}, {}
    if args.request_only or args.archive_report:
        request = request_for(items, eligible.union(args.extra_id), prints)
        if args.request_only:
            save(out / "request.json", request)
            return {"requested": len(items)}
        evidence = json.loads(args.archive_report.read_text())
        imported, probes, decodes = import_evidence(items, request, evidence)
        if any(fp.get("sample_sha256") != imported[key]["sample_sha256"]
               for key, fp in prints.items()):
            raise ValueError("source sample mismatch, regenerate report")
        prints = imported
    if local_checks:
        print("Probing containers and hashing possible duplicates", flush=True)
        probes = probe_containers(items, root)
        duplicates(items, root, prints)
        targets = [i for i in items if not prints[i["Id"]].get("unavailable") and
                   (i["Id"] in eligible or probes.get(i["Id"]) == "external_reference"
                    or i["Id"] in args.extra_id)]

        def validate(item):
            return decode(local_path(root, item["Path"]))

        with ThreadPoolExecutor(max_workers=2) as pool:
            pending = {pool.submit(validate, i): i["Id"] for i in targets}
            for future in as_completed(pending):
                result = future.result()
                decodes[pending[future]] = result
                print(f"Decoded {len(decodes)}/{len(targets)}: {result}", flush=True)
    check_sources(items, root, prints)
    history = playback_history(args.frame_log.read_text().splitlines()) if args.frame_log.is_file() else {}
    rows = inventory(items, eligible, prints, probes, decodes, history,
                     transcode_history(args.server_logs))
    return report(out, rows)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, help="new private directory outside Git")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--request-only", action="store_true", help="write a private hvid request")
    mode.add_argument("--archive-report", type=Path, help="use a local hvid evidence report")
    mode.add_argument("--quick", action="store_true", help="metadata, stat and logs only")
    parser.add_argument("--extra-id", action="append", default=[],
                        help="additional Jellyfin ID to decode, repeat as needed")
    parser.add_argument("--media-root", type=Path, default=Path("/media/Media"),
                        help="host mount corresponding to container /media")
    parser.add_argument("--config", type=Path, default=REPO / "config/dining-frame.yaml")
    parser.add_argument("--frame-log", type=Path, default=Path.home() / "homeauto/dining-frame.log")
    parser.add_argument("--server-logs", type=Path, default=Path.home() / "jellyfin/config/log")
    args = parser.parse_args()
    if args.quick and args.extra_id:
        parser.error("--extra-id requires a full run")
    start = datetime.now(timezone.utc)
    out = (args.output or Path.home() / "homeauto-reports" /
           start.strftime("jellyfin-%Y%m%dT%H%M%SZ")).resolve()
    if out.exists() or any((p / ".git").exists() for p in out.parents):
        parser.error("choose a new private directory outside Git")
    if any(out.is_relative_to(folder.resolve()) for folder in
           (args.media_root, args.server_logs)):
        parser.error("output must be separate from library and server logs")
    out.mkdir(parents=True, mode=0o700)
    print(f"Private reports: {out}", flush=True)
    mode_name = ("quick" if args.quick else "request" if args.request_only
                 else "import" if args.archive_report else "full")
    status = dict(mode=mode_name, started=start.isoformat(),
                  complete=False, frame_log=args.frame_log.is_file(),
                  server_log_directory=args.server_logs.is_dir())
    save(out / "run.json", status)
    summary = run(args, out)
    if args.archive_report:
        status["evidence_mode"] = json.loads(args.archive_report.read_text())["mode"]
    status.update(complete=True, finished=datetime.now(timezone.utc).isoformat())
    save(out / "run.json", status)
    print(json.dumps(summary, indent=2))


def check_sources(items, root, prints):
    for item in items:
        fp = prints[item["Id"]]
        if fp.get("unavailable"):
            continue
        stat = local_path(root, item["Path"]).stat()
        if (stat.st_size, stat.st_mtime_ns) != (fp["size"], fp["mtime_ns"]):
            raise ValueError("source changed during scan, incomplete audit")


if __name__ == "__main__":
    main()
