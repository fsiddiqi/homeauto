"""Local JSON exchange with hvid. Only the file checks cross the boundary."""
from collections import Counter
from pathlib import Path
import re


def request_for(items, targets, prints):
    files = {}
    for item in items:
        key = item["Id"]
        fp = prints[key]
        if fp.get("unavailable"):
            raise ValueError("unavailable source, resolve mapping before export")
        path = Path(item["Path"]).relative_to("/media")
        if ".." in path.parts or str(path) in files:
            raise ValueError("ambiguous or unsafe source path")
        files[str(path)] = dict(path=str(path), size=fp["size"], mtime_ns=fp["mtime_ns"],
                                decode=key in targets)
    return {"schema": "media-request/v1", "files": list(files.values())}


def import_evidence(items, request, report):
    if (report.get("schema") != "media-evidence/v1" or report.get("mode") not in {"inspect", "full"}
            or not isinstance(report.get("files"), list)):
        raise ValueError("unsupported archive report")
    expected = {f["path"]: f for f in request["files"]}
    ids = {str(Path(i["Path"]).relative_to("/media")): i["Id"] for i in items}
    fingerprints, probes, decodes = {}, {}, {}
    for row in report["files"]:
        name = row["path"]
        want = expected.pop(name, None)
        if want is None or any(type(row.get(k)) is not int or row[k] != want[k]
                               for k in ("size", "mtime_ns")):
            raise ValueError("duplicate, unknown or stale evidence")
        key = ids[name]
        probe, decode = row["probe"], row["decode"]
        if probe not in {"external_reference", "no_external_warning", "probe_error",
                         "probe_timeout", "not_tested"}:
            raise ValueError("unknown probe result")
        needs_probe = Path(name).suffix.lower() in {".mp4", ".m4v", ".mov"}
        if needs_probe == (probe == "not_tested"):
            raise ValueError("probe coverage mismatch")
        tested = report["mode"] == "full" and (want["decode"] or probe == "external_reference")
        if decode not in ({"complete", "timeout", "decode_error", "zero_frames"}
                          if tested else {"not_tested"}):
            raise ValueError("unexpected decode status")
        for field in ("sample_sha256", "sha256"):
            if field == "sample_sha256" or field in row:
                if not re.fullmatch("[a-f0-9]{64}", row.get(field, "")):
                    raise ValueError("invalid fingerprint")
        fingerprints[key] = {k: row[k] for k in ("size", "mtime_ns", "sample_sha256", "sha256")
                             if k in row}
        probes[key], decodes[key] = probe, decode
    if expected:
        raise ValueError("incomplete evidence")
    groups = Counter((fp["size"], fp["sample_sha256"]) for fp in fingerprints.values())
    for fp in fingerprints.values():
        full = fp["size"] > 0 and groups[fp["size"], fp["sample_sha256"]] > 1
        if full != ("sha256" in fp):
            raise ValueError("incomplete full-file hash evidence")
    return fingerprints, probes, decodes
